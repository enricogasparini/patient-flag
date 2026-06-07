"""Regenerate the worked examples in this folder from the live code.

Run from the repo root::

    python examples/generate_examples.py

This guarantees the example outputs can never drift from the converter's actual
behaviour — they are produced by the same functions the application uses.

Two directions are demonstrated:

* ``fhir_to_internal/``  FHIR Bundle in  -> internal JSON out  (the read path)
* ``internal_to_fhir/``  internal JSON in    -> FHIR Bundle out (the write path)
"""

from __future__ import annotations

import json
from pathlib import Path

from patient_flag.fhir_to_internal import fhir_bundle_to_internal
from patient_flag.internal_to_fhir import internal_to_fhir_bundle

HERE = Path(__file__).parent


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(HERE.parent)}")


def _codes(items: list[dict]) -> list[tuple]:
    """A comparable fingerprint of a list of internal parts (code + category)."""
    return sorted(
        (
            (it.get("code") or {}).get("code"),
            it.get("categoryCode"),
            tuple((n.get("text"), n.get("author")) for n in it.get("notes", [])),
        )
        for it in items
    )


def main() -> None:
    # Direction 1: FHIR in -> internal JSON out
    fhir_in = _read(HERE / "fhir_to_internal" / "input.fhir.json")
    _write(HERE / "fhir_to_internal" / "output.internal.json", fhir_bundle_to_internal(fhir_in))

    # Direction 2: internal JSON in -> FHIR out
    internal_in = _read(HERE / "internal_to_fhir" / "input.internal.json")
    fhir_out = internal_to_fhir_bundle(internal_in, bundle_id="example-bundle")
    _write(HERE / "internal_to_fhir" / "output.fhir.json", fhir_out)

    # Sanity: the write output round-trips back to the same clinical content
    # (codes, categories and notes — not just counts).
    reconverted = fhir_bundle_to_internal(fhir_out)
    assert reconverted["nhsNumber"] == internal_in["nhsNumber"]
    assert _codes(reconverted["adjustments"]) == _codes(internal_in["adjustments"])
    assert _codes(reconverted["impairments"]) == _codes(internal_in["impairments"])
    assert _codes(reconverted["conditions"]) == _codes(internal_in["conditions"])
    assert reconverted["flag"]["notes"] == internal_in.get("flag", {}).get("notes", [])
    print("round-trip check passed: internal -> FHIR -> internal preserves clinical content")


if __name__ == "__main__":
    main()
