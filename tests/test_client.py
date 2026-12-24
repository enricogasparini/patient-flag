"""Tests for the read-only client.

The HTTP call is mocked so the test runs offline and asserts on the request
shape (path, params, required NHS headers) rather than hitting the sandbox.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from patient_flag.client import PatientFlagsClient
from patient_flag.config import INT_BASE_URL, SANDBOX_BASE_URL, UserContext

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"


def _mock_session_returning(payload: dict) -> MagicMock:
    response = MagicMock(status_code=200)
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    session = MagicMock()
    session.get.return_value = response
    return session


def test_get_patient_flags_builds_correct_request():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    session = _mock_session_returning(payload)
    client = PatientFlagsClient(session=session)

    result = client.get_patient_flags("9449306753", code="NRAF")

    assert result == payload
    args, kwargs = session.get.call_args
    assert args[0] == f"{SANDBOX_BASE_URL}/PatientFlag"
    assert kwargs["params"] == {"patient": "9449306753", "code": "NRAF"}

    headers = kwargs["headers"]
    assert headers["Accept"] == "application/fhir+json"
    assert "X-Request-ID" in headers
    # All NHS context headers the sandbox enforces must be present.
    for required in (
        "x-user-id",
        "x-user-name",
        "x-user-role",
        "x-role-id",
        "x-role-name",
        "x-org-code",
        "x-org-name",
        "nhsd-end-user-organisation-ods",
    ):
        assert headers[required], f"missing required header {required}"


def test_code_param_optional():
    session = _mock_session_returning({"resourceType": "Bundle", "entry": []})
    client = PatientFlagsClient(session=session)

    client.get_patient_flags("9449306753")

    _, kwargs = session.get.call_args
    assert kwargs["params"] == {"patient": "9449306753"}


def test_refuses_placeholder_identity_for_non_sandbox():
    # Guard: must not send placeholder identity headers to INT/Production.
    with pytest.raises(ValueError):
        PatientFlagsClient(base_url=INT_BASE_URL)


def test_refuses_explicit_placeholder_context_for_non_sandbox():
    # Even an explicitly-passed placeholder context (the default) is rejected.
    with pytest.raises(ValueError):
        PatientFlagsClient(base_url=INT_BASE_URL, user_context=UserContext())


@pytest.mark.parametrize(
    "base_url",
    [
        "https://sandbox.api.service.nhs.uk.x.test/patient-flags-api/FHIR/R4",
        "https://sandbox.api.service.nhs.uk@x.test/patient-flags-api/FHIR/R4",
        "https://x.test\\@sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4",
        "http://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4",
        "https://sandbox.api.service.nhs.uk:8443/patient-flags-api/FHIR/R4",
        "",
    ],
)
def test_refuses_placeholder_identity_unless_the_host_is_exactly_the_sandbox(base_url):
    with pytest.raises(ValueError, match="real UserContext"):
        PatientFlagsClient(base_url=base_url)


def test_sandbox_host_is_not_case_sensitive():
    PatientFlagsClient(base_url=SANDBOX_BASE_URL.replace("sandbox.api", "Sandbox.API"))


def test_a_redirect_never_reaches_the_other_host():
    """The NHS number and the identity headers must not follow a redirect."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/other")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = PatientFlagsClient(
            base_url=f"http://127.0.0.1:{server.server_port}",
            user_context=UserContext(is_placeholder=False),
        )
        with pytest.raises(requests.HTTPError) as exc:
            client.get_patient_flags("9449306753", code="NRAF")
    finally:
        server.shutdown()
        server.server_close()
    assert seen == ["/PatientFlag?patient=9449306753&code=NRAF"]
    assert exc.value.response.status_code == 302
    assert "9449306753" not in str(exc.value)


def test_real_context_allowed_for_non_sandbox():
    ctx = UserContext(is_placeholder=False)
    client = PatientFlagsClient(base_url=INT_BASE_URL, user_context=ctx)
    assert client.base_url == INT_BASE_URL
