"""Local HTTP service for testing the Reasonable Adjustment Flag read POC.

Run it locally and exercise the whole chain (sandbox call -> FHIR Bundle ->
internal JSON) from a browser, curl or Postman::

    ra-flag-api                 # or: python -m patient_flag.api
    # then open http://127.0.0.1:8000/docs  (Swagger UI)

Endpoints:
    GET /healthz                    liveness probe
    GET /patient-flag/{nhs_number}  internal RA-flag JSON for a patient

It is a deliberately simple, stateless HTTP shape, so the local test harness
doubles as a reference for a production service. The authentication seam still
lives in ``client.py``; this layer is unchanged by that future work.

Error handling deliberately does NOT echo upstream detail (which may contain
patient-identifiable data) to the caller: failures map to generic messages plus a
status code, and detail is logged server-side only. Any production implementation
should preserve this rule.
"""

from __future__ import annotations

import logging
import re

import requests
from fastapi import FastAPI, HTTPException
from pydantic import TypeAdapter

from .client import PatientFlagsClient
from .codes import NRAF_CODE
from .config import INT_BASE_URL, PROD_BASE_URL, SANDBOX_BASE_URL, same_origin
from .fhir_to_internal import (
    PatientMismatchError,
    UnsupportedFlagTypeError,
    fhir_bundle_to_internal,
)
from .models import InternalRecord
from .nhs import is_valid_nhs_number

logger = logging.getLogger("patient_flag.api")

# Checks a converted record before FastAPI does, so that a bad upstream value is
# reported as an upstream failure (502) and not as a server error (500).
_record_adapter = TypeAdapter(InternalRecord)

# An IPv4 address, with or without a port.
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
_IPV4_RE = re.compile(rf"((?<![\d.])(?:{_OCTET}\.){{3}}{_OCTET}(?::\d{{1,5}})?(?![\d.]))")
# Text with no letters in it, where an escaped character such as %2F is not a letter.
_NO_LETTERS_RE = re.compile(r"(?:%[0-9A-Fa-f]{2}|[\W\d_])+")
# One escaped character or one digit. %30 to %39 are escaped digits.
_ESCAPE_OR_DIGIT_RE = re.compile(r"%[0-9A-Fa-f]{2}|\d")
# Whatever a caller sent as the NHS number, even if it is too short or has letters in it.
_PATH_NUMBER_RE = re.compile(r"(/patient-flag/)[^\s\"?#]+")


def _redact_long_number(match: re.Match[str]) -> str:
    """Redact from the first digit to the last if there are ten or more."""
    text = match.group()
    digits = [
        found
        for found in _ESCAPE_OR_DIGIT_RE.finditer(text)
        if len(found.group()) == 1 or re.fullmatch(r"%3\d", found.group())
    ]
    if len(digits) < 10:
        return text
    return f"{text[: digits[0].start()]}[REDACTED]{text[digits[-1].end() :]}"


def _redact(text: str) -> str:
    # Each pattern reads the text once, so a long request cannot hold up the service.
    pieces = _IPV4_RE.split(text)  # every second piece is an address, which stays
    pieces[::2] = [_NO_LETTERS_RE.sub(_redact_long_number, piece) for piece in pieces[::2]]
    return _PATH_NUMBER_RE.sub(r"\1[REDACTED]", "".join(pieces))


def _environment_label(base_url: str) -> str:
    if same_origin(base_url, SANDBOX_BASE_URL):
        return "sandbox"
    if same_origin(base_url, INT_BASE_URL):
        return "integration"
    if same_origin(base_url, PROD_BASE_URL):
        return "production"
    return "other"


class NhsNumberRedactingFilter(logging.Filter):
    """Redact NHS numbers, valid or mistyped, from log records (e.g. uvicorn access logs)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {
                k: _redact(v) if isinstance(v, str) else v for k, v in record.args.items()
            }
        if isinstance(record.msg, str):
            record.msg = _redact(record.msg)
        return True


app = FastAPI(
    title="Reasonable Adjustment Flag — read POC",
    description=(
        "Local test harness for reading a patient's Reasonable Adjustment "
        "Flag from the NHS England Patient Flags Service (FHIR R4) sandbox and "
        "returning the internal representation."
    ),
    version="0.1.0",
)

# A single shared client is fine; it is stateless and thread-safe for reads.
_client = PatientFlagsClient()

# Attach the NHS-number redaction filter at import time, so it applies however the
# ASGI app is served (uvicorn, gunicorn, etc.), not only via run() below.
logging.getLogger("uvicorn.access").addFilter(NhsNumberRedactingFilter())


@app.get("/healthz", tags=["ops"])
def healthz() -> dict:
    """Liveness probe; reports the upstream environment label (not the full URL)."""
    return {"status": "ok", "environment": _environment_label(_client.base_url)}


@app.get("/patient-flag/{nhs_number}", tags=["patient-flag"])
def get_patient_flag(nhs_number: str, code: str = NRAF_CODE) -> InternalRecord:
    """Return the internal Reasonable Adjustment Flag record for a patient.

    :param nhs_number: 10-digit NHS number (sandbox test patient, e.g. 9449306753).
    :param code: flag category code; only NRAF (Reasonable Adjustment) is supported.
    """
    if not is_valid_nhs_number(nhs_number):
        raise HTTPException(
            status_code=422, detail="nhs_number must be a valid 10-digit NHS number"
        )
    if code != NRAF_CODE:  # the converter reads NRAF only
        raise HTTPException(
            status_code=422,
            detail=f"code must be {NRAF_CODE}; this service cannot read other flag types",
        )

    try:
        bundle = _client.get_patient_flags(nhs_number, code=code)
    except requests.HTTPError as exc:  # upstream returned a non-2xx, or a redirect
        status = exc.response.status_code if exc.response is not None else "unknown"
        # Log status only; never the body (it can contain patient-identifiable data).
        logger.warning("Upstream patient-flags request failed with status %s", status)
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from exc
    except requests.exceptions.InvalidJSONError:  # an answer, but not JSON
        # "from None" keeps the original, which holds the body, out of tracebacks.
        logger.warning("Upstream returned a body that is not JSON")
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from None
    except requests.RequestException as exc:  # network/timeout
        # Log the exception type only; the str(exc) embeds the URL + NHS number.
        logger.warning("Upstream patient-flags request error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=504, detail="upstream patient-flags request timed out or was unreachable"
        ) from exc
    except Exception as exc:  # e.g. a plain ValueError for a bad redirect address
        # "from None" keeps the original, which can hold the NHS number, out of tracebacks.
        logger.warning("Upstream patient-flags request error: %s", type(exc).__name__)
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from None

    if isinstance(bundle, dict) and bundle.get("resourceType") == "OperationOutcome":
        logger.warning("Upstream returned an OperationOutcome for a patient-flags read")
        raise HTTPException(status_code=502, detail="upstream patient-flags request failed")

    try:
        record = fhir_bundle_to_internal(
            bundle, requested_code=code, requested_nhs_number=nhs_number
        )
        _record_adapter.dump_json(_record_adapter.validate_python(record))
        return record
    except UnsupportedFlagTypeError as exc:
        logger.warning("Upstream returned a Bundle for another flag type")
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from exc
    except PatientMismatchError as exc:
        logger.warning("Upstream returned a Bundle about another patient")
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from exc
    except ValueError as exc:  # malformed Bundle; the message can hold its content
        logger.warning("Upstream returned a malformed response body")
        raise HTTPException(
            status_code=502, detail="upstream patient-flags request failed"
        ) from exc


def run() -> None:
    """Entry point for the ``ra-flag-api`` console script.

    The NHS-number access-log redaction filter is attached at import time (above),
    so it applies regardless of how the ASGI app is served.
    """
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()
