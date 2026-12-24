"""Live tests against the open-access NHS Patient Flags sandbox.

These make real network calls and are therefore marked ``sandbox`` and
**deselected by default** (see the ``-m 'not sandbox'`` default in pyproject).
Run them explicitly::

    pytest -m sandbox --no-cov

CI runs them in a dedicated job so that ongoing validity against the live NHS
sandbox is verified, while the main offline suite stays deterministic.

The sandbox is open access (no credentials) and stateless. It returns canned
scenarios and randomises resource ids per call, so these tests assert on
structure and acceptance, never on specific ids.
"""

import json
import uuid

import pytest
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from patient_flag.client import PatientFlagsClient
from patient_flag.config import SANDBOX_BASE_URL, UserContext
from patient_flag.fhir_to_internal import fhir_bundle_to_internal
from patient_flag.internal_to_fhir import internal_to_fhir_bundle

pytestmark = pytest.mark.sandbox

# A canonical sandbox test patient that returns a populated NRAF record.
TEST_NHS_NUMBER = "9449306753"
# A sandbox test patient with no flags, from the "No flags found" example.
NO_FLAG_NHS_NUMBER = "9705628505"
TIMEOUT = 30


def _retry_session() -> requests.Session:
    """A session that retries transient sandbox failures so CI is not flaky."""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET", "POST"}),
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def _post_headers() -> dict:
    headers = {
        "Content-Type": "application/fhir+json",
        "Accept": "application/fhir+json",
        "X-Request-ID": str(uuid.uuid4()),
    }
    headers.update(UserContext().headers())
    return headers


def test_sandbox_read_returns_nraf_record():
    """GET /PatientFlag returns a FHIR Bundle that converts to a present flag."""
    client = PatientFlagsClient(session=_retry_session())
    bundle = client.get_patient_flags(TEST_NHS_NUMBER, code="NRAF")

    assert bundle.get("resourceType") == "Bundle"
    internal = fhir_bundle_to_internal(
        bundle, requested_code="NRAF", requested_nhs_number=TEST_NHS_NUMBER
    )
    assert internal["nhsNumber"] == TEST_NHS_NUMBER
    assert internal["flag"]["present"] is True
    assert internal["flag"]["category"] == "NRAF"


@pytest.mark.parametrize("code", ["NRAF", None])
def test_sandbox_read_of_a_patient_without_a_flag_reports_not_present(code):
    """The live reply has the total and the self link that "not present" needs."""
    client = PatientFlagsClient(session=_retry_session())
    bundle = client.get_patient_flags(NO_FLAG_NHS_NUMBER, code=code)

    internal = fhir_bundle_to_internal(
        bundle, requested_code=code, requested_nhs_number=NO_FLAG_NHS_NUMBER
    )
    assert internal["flag"]["present"] is False


def test_sandbox_accepts_generated_write_payload():
    """The converter's create Bundle is accepted by the sandbox (HTTP 201).

    This is the live conformance check: the sandbox validates the request body
    structurally against the API and returns 201 when it is acceptable. It does
    not persist (the sandbox is stateless), but a 201 confirms the payload shape
    is valid end to end against the live service.
    """
    internal = {
        "nhsNumber": TEST_NHS_NUMBER,
        "flag": {"notes": [{"text": "prefers written communication", "author": "Dr Test"}]},
        "adjustments": [
            {
                "categoryCode": "001",
                "categoryDisplay": "Communication support",
                "code": {
                    "system": "https://snomed.info/sct",
                    "code": "520491000000109",
                    "display": "Preferred method of communication: written",
                },
                "notes": [{"text": "large print", "author": "Dr Test"}],
            }
        ],
        "impairments": [
            {
                "code": {
                    "system": "https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode",
                    "code": "6",
                    "display": "Memory",
                }
            }
        ],
        "conditions": [
            {"code": {"system": "https://snomed.info/sct", "code": "2395124124", "display": "cond"}}
        ],
        "provenance": {"recordedBy": "Dr Test", "organisation": "Test Practice"},
    }
    bundle = internal_to_fhir_bundle(internal)

    response = _retry_session().post(
        f"{SANDBOX_BASE_URL}/PatientFlag",
        headers=_post_headers(),
        data=json.dumps(bundle),
        timeout=TIMEOUT,
    )

    assert response.status_code == 201, (
        f"sandbox rejected the generated create payload: "
        f"HTTP {response.status_code} {response.text[:500]}"
    )


def test_sandbox_rejects_bundle_without_id():
    """Regression guard: a Bundle without an id is rejected (why we always emit one)."""
    bundle = internal_to_fhir_bundle({"nhsNumber": TEST_NHS_NUMBER})
    bundle.pop("id", None)

    response = _retry_session().post(
        f"{SANDBOX_BASE_URL}/PatientFlag",
        headers=_post_headers(),
        data=json.dumps(bundle),
        timeout=TIMEOUT,
    )

    assert response.status_code in (400, 422), (
        f"expected a client/business error for a Bundle without an id, got "
        f"HTTP {response.status_code} {response.text[:300]}"
    )
