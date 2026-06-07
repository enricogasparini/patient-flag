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

from .client import PatientFlagsClient
from .config import NRAF_CODE
from .fhir_to_internal import fhir_bundle_to_internal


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
        help="Flag category code (default: NRAF = Reasonable Adjustment)",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Print the raw FHIR Bundle as well as the converted output",
    )
    args = parser.parse_args(argv)

    if args.from_file:
        with open(args.from_file, encoding="utf-8") as handle:
            bundle = json.load(handle)
    elif args.nhs_number:
        client = PatientFlagsClient()
        bundle = client.get_patient_flags(args.nhs_number, code=args.code)
    else:
        parser.error("provide an NHS number or --from-file")  # raises SystemExit

    if bundle.get("resourceType") == "OperationOutcome":
        print("API returned an OperationOutcome (error):", file=sys.stderr)
        print(json.dumps(bundle, indent=2, ensure_ascii=False), file=sys.stderr)
        return 1

    if args.raw:
        print("=== Raw FHIR Bundle ===")
        print(json.dumps(bundle, indent=2, ensure_ascii=False))
        print("=== Internal JSON ===")

    internal = fhir_bundle_to_internal(bundle)
    print(json.dumps(internal, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
