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
from .fhir_to_internal import UnsupportedFlagTypeError, fhir_bundle_to_internal


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reasonable Adjustment Flag read POC")
    parser.add_argument(
        "nhs_number",
        nargs="?",
        help="10-digit NHS number to look up in the sandbox",
    )
    parser.add_argument(
        "--from-file",
        metavar="PATH",
        help="Convert a saved FHIR Bundle JSON file instead of calling the API",
    )
    parser.add_argument(
        "--code",
        default=NRAF_CODE,
        help="Flag category code; only NRAF (Reasonable Adjustment, the default) is supported",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Print the raw FHIR Bundle as well as the converted output",
    )
    args = parser.parse_args(argv)

    if args.code != NRAF_CODE:
        parser.error(f"--code must be {NRAF_CODE}; this converter cannot read other flag types")

    if args.from_file:
        with open(args.from_file, encoding="utf-8") as handle:
            bundle = json.load(handle)
    elif args.nhs_number:
        client = PatientFlagsClient()
        # Never print the exception: its text embeds the URL and the NHS number.
        try:
            bundle = client.get_patient_flags(args.nhs_number, code=args.code)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            return _fail(f"the service returned HTTP status {status}")
        except requests.Timeout:
            return _fail("the request timed out")
        except requests.ConnectionError:
            return _fail("could not reach the service")
        except requests.RequestException as exc:
            return _fail(f"the request failed ({type(exc).__name__})")
    else:
        parser.error("provide an NHS number or --from-file")  # raises SystemExit

    if bundle.get("resourceType") == "OperationOutcome":
        print("API returned an OperationOutcome (error):", file=sys.stderr)
        print(json.dumps(bundle, indent=2, ensure_ascii=False), file=sys.stderr)
        return 1

    try:
        internal = fhir_bundle_to_internal(bundle)
    except UnsupportedFlagTypeError:
        return _fail("the Bundle is about another flag type; this converter reads NRAF only")

    if args.raw:
        print("=== Raw FHIR Bundle ===")
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
        print("=== Internal JSON ===")

    print(json.dumps(internal, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
