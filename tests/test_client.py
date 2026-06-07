"""Tests for the read-only client.

The HTTP call is mocked so the test runs offline and asserts on the request
shape (path, params, required NHS headers) rather than hitting the sandbox.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from patient_flag.client import PatientFlagsClient
from patient_flag.config import INT_BASE_URL, SANDBOX_BASE_URL, UserContext

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"


def _mock_session_returning(payload: dict) -> MagicMock:
    response = MagicMock()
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


def test_real_context_allowed_for_non_sandbox():
    ctx = UserContext(is_placeholder=False)
    client = PatientFlagsClient(base_url=INT_BASE_URL, user_context=ctx)
    assert client.base_url == INT_BASE_URL
