"""Tests for the local HTTP test harness.

The upstream client is mocked so these run fully offline and assert on the
service's behaviour (validation, happy path, redacted error mapping).
"""

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
from fastapi.testclient import TestClient

from patient_flag import api

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"
client = TestClient(api.app)


def _http_error(status: int, body: dict) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return requests.HTTPError(response=response)


def test_healthz_reports_environment_label():
    resp = client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["environment"] == "sandbox"
    # Must NOT disclose the full upstream URL.
    assert "upstream" not in body


def test_get_patient_flag_happy_path(monkeypatch):
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: bundle)

    resp = client.get("/patient-flag/9449306753")

    assert resp.status_code == 200
    body = resp.json()
    assert body["nhsNumber"] == "9449306753"
    assert body["flag"]["present"] is True
    assert len(body["adjustments"]) == 1


def test_rejects_invalid_nhs_number():
    resp = client.get("/patient-flag/123")
    assert resp.status_code == 422


def test_rejects_nhs_number_with_bad_check_digit():
    # 10 digits but an invalid modulus-11 check digit.
    resp = client.get("/patient-flag/9449306754")
    assert resp.status_code == 422


def test_rejects_unknown_code():
    resp = client.get("/patient-flag/9449306753?code=BOGUS")
    assert resp.status_code == 422


def test_environment_label_mapping():
    from patient_flag.config import INT_BASE_URL, PROD_BASE_URL

    assert api._environment_label(INT_BASE_URL) == "integration"
    assert api._environment_label(PROD_BASE_URL) == "production"
    assert api._environment_label("https://example.test/foo") == "other"


def test_operation_outcome_mapped_to_redacted_502(monkeypatch):
    outcome = {"resourceType": "OperationOutcome", "issue": [{"severity": "error"}]}
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: outcome)

    resp = client.get("/patient-flag/9449306753")
    assert resp.status_code == 502
    # Upstream OperationOutcome must NOT be echoed to the caller.
    assert resp.json()["detail"] == "upstream patient-flags request failed"


def test_upstream_http_error_mapped_to_redacted_502(monkeypatch):
    def _boom(*a, **k):
        raise _http_error(500, {"resourceType": "OperationOutcome", "issue": []})

    monkeypatch.setattr(api._client, "get_patient_flags", _boom)

    resp = client.get("/patient-flag/9449306753")
    assert resp.status_code == 502
    assert resp.json()["detail"] == "upstream patient-flags request failed"


def test_upstream_network_error_mapped_to_redacted_504(monkeypatch):
    def _boom(*a, **k):
        # The exception str embeds the URL + NHS number; must not leak to caller.
        raise requests.ConnectionError("GET https://.../PatientFlag?patient=9449306753 failed")

    monkeypatch.setattr(api._client, "get_patient_flags", _boom)

    resp = client.get("/patient-flag/9449306753")
    assert resp.status_code == 504
    assert "9449306753" not in resp.json()["detail"]


def test_unexpected_client_error_mapped_to_redacted_502(monkeypatch, caplog):
    error = ValueError("bad redirect to https://x.test/PatientFlag?patient=9449306753")
    monkeypatch.setattr(api._client, "get_patient_flags", MagicMock(side_effect=error))

    resp = client.get("/patient-flag/9449306753")

    assert resp.status_code == 502
    assert "9449306753" not in resp.text
    assert "9449306753" not in caplog.text


def test_access_log_filter_redacts_nhs_number_in_msg():
    import logging

    f = api.NhsNumberRedactingFilter()
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        'GET /patient-flag/9449306753 HTTP/1.1" 200',
        None,
        None,
    )
    assert f.filter(record) is True
    assert "9449306753" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


def test_access_log_filter_redacts_nhs_number_in_tuple_args():
    # The real uvicorn access path passes the request line via record.args (a tuple).
    import logging

    f = api.NhsNumberRedactingFilter()
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s" %d',
        ("127.0.0.1", "GET /patient-flag/9449306753 HTTP/1.1", 200),
        None,
    )
    assert f.filter(record) is True
    assert "9449306753" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


@pytest.mark.parametrize(
    "sent",
    [
        "944%20930%206753",
        "944-930-6753",
        "944%C2%A0930%C2%A06753",
        "94493067530",
        "944930675",
        "944930675a",
        "944/930/6753",
        "NHS9449306753",
        "944_930_6753",
        "944.930.6753",
        "944%09930%096753",
        "944%2F930%2E6753",
    ],
)
def test_access_log_redacts_a_number_however_the_caller_typed_it(sent):
    import logging

    # The arguments that uvicorn passes: client, method, path, HTTP version, status.
    args = ("127.0.0.1:50000", "GET", f"/patient-flag/{sent}?code=NRAF", "1.1", 400)
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None
    )
    api.NhsNumberRedactingFilter().filter(record)
    expected = '127.0.0.1:50000 - "GET /patient-flag/[REDACTED]?code=NRAF HTTP/1.1" 400'
    assert record.getMessage() == expected


@pytest.mark.parametrize(
    "number",
    [
        "944 930 6753",
        "944-930-6753",
        "944+930+6753",
        "944_930_6753",
        "944.930.6753",
        "944/930/6753",
        "944%09930%096753",
        "944\t930\t6753",
        "944%2F930%2F6753",
        "944%E2%80%93930%E2%80%936753",
        "%39%34%34%39%33%30%36%37%35%33",
        "944,930,6753",
        "944:930;6753",
        "944=930~6753",
        "(944)[930]{6753",
        "944.930.675.3",
        "944\u2013930\u20136753",
        "944 - . 930 %20%2C 6753",
    ],
)
def test_access_log_redacts_a_spaced_number_outside_the_path(number):
    import logging

    message = f'"GET /other?patient={number} HTTP/1.1" 404'
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, message, None, None)
    api.NhsNumberRedactingFilter().filter(record)
    assert "[REDACTED]" in record.getMessage()
    assert not re.search(r"944|930|675", record.getMessage())
    assert record.getMessage().endswith(' HTTP/1.1" 404')


def test_a_character_that_only_looks_like_a_digit_is_a_client_error():
    assert client.get("/patient-flag/944930675²").status_code == 422


@pytest.mark.parametrize("code", ["FGM", "CP-IS"])
def test_refuses_flag_types_the_converter_cannot_read(monkeypatch, code):
    # The converter only reads NRAF, so answering for another flag type would always
    # say "not present", even for a patient who has that flag.
    upstream = MagicMock()
    monkeypatch.setattr(api._client, "get_patient_flags", upstream)

    resp = client.get("/patient-flag/9449306753", params={"code": code})

    assert resp.status_code == 422
    assert "NRAF" in resp.json()["detail"]
    upstream.assert_not_called()


def test_upstream_bundle_for_another_flag_type_mapped_to_502(monkeypatch):
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "link": [{"relation": "self", "url": "https://x.test/PatientFlag?code=FGM"}],
        "entry": [],
    }
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: bundle)

    resp = client.get("/patient-flag/9449306753")
    assert resp.status_code == 502
    assert resp.json()["detail"] == "upstream patient-flags request failed"


def _nraf_bundle_with(**indicator_fields) -> dict:
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    indicator = next(
        e["resource"]
        for e in bundle["entry"]
        if e["resource"]["resourceType"] == "Flag"
        and e["resource"]["code"]["coding"][0]["code"] == "NRAF"
    )
    indicator.update(indicator_fields)
    return bundle


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        ["x"],
        "text",
        {"resourceType": "Patient"},
        {"resourceType": "Bundle"},
        {"resourceType": "Bundle", "type": "searchset"},
        {"resourceType": "Bundle", "type": "searchset", "total": 0, "entry": []},
        {"resourceType": "Bundle", "type": "searchset", "entry": [None]},
        {"resourceType": "Bundle", "type": "searchset", "link": [None]},
        {
            "resourceType": "Bundle",
            "type": "searchset",
            "link": [{"relation": "self", "url": "http://[x"}],
        },
        _nraf_bundle_with(id=123),
        _nraf_bundle_with(id="\ud800"),
    ],
)
def test_malformed_upstream_body_mapped_to_502(monkeypatch, body):
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: body)
    safe_client = TestClient(api.app, raise_server_exceptions=False)

    resp = safe_client.get("/patient-flag/9449306753")

    assert resp.status_code == 502
    assert resp.json()["detail"] == "upstream patient-flags request failed"


def test_passes_requested_code_to_converter(monkeypatch):
    convert = MagicMock(return_value={"flag": {"present": True}})
    bundle = {"resourceType": "Bundle"}
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: bundle)
    monkeypatch.setattr(api, "fhir_bundle_to_internal", convert)
    client.get("/patient-flag/9449306753")
    assert convert.call_args.kwargs == {
        "requested_code": "NRAF",
        "requested_nhs_number": "9449306753",
    }


def test_access_log_keeps_the_client_address():
    import logging

    args = ("192.168.100.200:50000", "GET", "/healthz", "1.1", 200)
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None
    )
    api.NhsNumberRedactingFilter().filter(record)
    assert record.getMessage() == '192.168.100.200:50000 - "GET /healthz HTTP/1.1" 200'


@pytest.mark.parametrize("unit", ["%20", "%3", "%", ".", "1x", "1%20", "1.", " "])
def test_access_log_filter_takes_time_in_line_with_the_length(unit):
    import time

    def seconds(size):
        text = "GET /x/1" + unit * (size // len(unit)) + "x HTTP/1.1"
        started = time.perf_counter()
        api._redact(text)
        return time.perf_counter() - started

    # A pattern that goes back over the text needs minutes for this much.
    assert seconds(1_000_000) < 5


def test_access_log_redacts_a_number_next_to_an_address():
    text = api._redact('10.0.0.1:50000 - "GET /x?a=10.0.0.1 9449306753&b=[REDACTED]"')
    assert text == '10.0.0.1:50000 - "GET /x?a=10.0.0.1 [REDACTED]&b=[REDACTED]"'


def _empty_reply_about(nhs_number: str) -> dict:
    url = f"https://x.test/PatientFlag?code=NRAF&patient={nhs_number}"
    link = [{"relation": "self", "url": url}]
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": 0,
        "link": link,
        "entry": [],
    }


@pytest.mark.parametrize(
    "bundle",
    [json.loads(FIXTURE.read_text(encoding="utf-8")), _empty_reply_about("9449306753")],
    ids=["full record", "no flag"],
)
def test_reply_about_another_patient_mapped_to_502(monkeypatch, caplog, bundle):
    monkeypatch.setattr(api._client, "get_patient_flags", lambda *a, **k: bundle)

    resp = client.get("/patient-flag/9694201438")

    assert resp.status_code == 502
    assert resp.json()["detail"] == "upstream patient-flags request failed"
    assert "another patient" in caplog.text
    assert "9449306753" not in caplog.text


class _Upstream:
    """A session that gives one canned response."""

    def __init__(self, status: int, body: bytes, headers: dict | None = None) -> None:
        self.response = requests.Response()
        self.response.status_code = status
        self.response._content = body
        self.response.headers.update(headers or {})

    def get(self, *args, **kwargs) -> requests.Response:
        return self.response


@pytest.mark.parametrize(
    ("status", "body", "headers"),
    [
        (200, b"<html>Service unavailable for 9449306753</html>", None),
        (200, b"", None),
        (200, b"\xff\xfe\xff", None),
        (302, b"", {"Location": "https://other.test/PatientFlag?patient=9449306753"}),
        (302, FIXTURE.read_bytes(), {"Location": "https://other.test/"}),
    ],
)
def test_reply_that_is_no_json_result_mapped_to_502(monkeypatch, caplog, status, body, headers):
    monkeypatch.setattr(api._client, "session", _Upstream(status, body, headers))

    resp = client.get("/patient-flag/9449306753")

    assert resp.status_code == 502
    assert resp.json()["detail"] == "upstream patient-flags request failed"
    assert "9449306753" not in caplog.text


def test_environment_label_needs_the_exact_host():
    for host in ("sandbox.api.service.nhs.uk.x.test", "sandbox.api.service.nhs.uk@x.test"):
        assert api._environment_label(f"https://{host}/patient-flags-api/FHIR/R4") == "other"
