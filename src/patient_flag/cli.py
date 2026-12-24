"""CLI demo: NHS number in -> internal reasonable-adjustment JSON out.

Examples
--------
Live sandbox call::

    python -m patient_flag.cli 9449306753

Offline (convert a saved Bundle, no network)::

    python -m patient_flag.cli --from-file tests/fixtures/nraf_bundle.json
"""

from __future__ import annotations

import argparse
import json
import sys

import requests

from .client import PatientFlagsClient
from .config import NRAF_CODE
from .fhir_to_internal import (
    PatientMismatchError,
    UnsupportedFlagTypeError,
    fhir_bundle_to_internal,
)


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def _to_json(data: object) -> str:
    text = json.dumps(data, indent=2, ensure_ascii=False)
    text.encode("utf-8")  # raises ValueError for text that cannot be printed
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reasonable Adjustment Flag read POC")
    parser.add_argument(
        "nhs_number",
        nargs="?",
        help="10-digit NHS number to look up in the sandbox. With --from-file, the number "
        "that the file must be about",
    )
    parser.add_argument(
        "--from-file",
        metavar="PATH",
        help="Convert a saved FHIR Bundle JSON file instead of calling the API",
    )
    parser.add_argument(
        "--code",
        help="Flag category code; only NRAF (Reasonable Adjustment, the default) is supported. "
        "With --from-file, the code that the saved search asked for",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Print the raw FHIR Bundle as well as the converted output",
    )
    args = parser.parse_args(argv)

    if args.code not in (None, NRAF_CODE):
        parser.error(f"--code must be {NRAF_CODE}; this converter cannot read other flag types")

    requested_code = args.code
    if args.from_file:
        try:
            with open(args.from_file, encoding="utf-8") as handle:
                bundle = json.load(handle)
        except OSError as exc:
            return _fail(f"cannot read the file ({type(exc).__name__})")
        except ValueError:
            return _fail("the file is not valid JSON")
    elif args.nhs_number:
        requested_code = NRAF_CODE
        client = PatientFlagsClient()
        # Never print the exception: its text embeds the URL and the NHS number.
        try:
            bundle = client.get_patient_flags(args.nhs_number, code=NRAF_CODE)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            return _fail(f"the service returned HTTP status {status}")
        except requests.Timeout:
            return _fail("the request timed out")
        except requests.ConnectionError:
            return _fail("could not reach the service")
        except Exception as exc:  # requests can also raise plain ValueErrors
            return _fail(f"the request failed ({type(exc).__name__})")
    else:
        parser.error("provide an NHS number or --from-file")  # raises SystemExit

    if isinstance(bundle, dict) and bundle.get("resourceType") == "OperationOutcome":
        # Never print the body: it can contain patient-identifiable data.
        return _fail("got an OperationOutcome (an error) instead of a Bundle")

    try:
        internal = _to_json(
            fhir_bundle_to_internal(
                bundle, requested_code=requested_code, requested_nhs_number=args.nhs_number
            )
        )
        raw = _to_json(bundle)
    except UnsupportedFlagTypeError:
        return _fail("the Bundle is about another flag type; this converter reads NRAF only")
    except PatientMismatchError:
        return _fail("the Bundle is about another patient")
    except ValueError:
        return _fail("the input is not a readable FHIR Bundle")

    if args.raw:
        print("=== Raw FHIR Bundle ===")
        print(raw)
        print("=== Internal JSON ===")

    print(internal)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
