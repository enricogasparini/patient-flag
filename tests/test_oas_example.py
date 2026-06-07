"""Validate the read converter against the official OAS NRAF response example.

This is a second, independent payload (the canonical example shipped in the
Patient Flags API OpenAPI spec, ``reference/patient-flags-api-oas.json``),
distinct from the live-sandbox capture. It guards against over-fitting the
converter to a single response shape.
"""

import json
from pathlib import Path

import pytest

from patient_flag.fhir_to_internal import fhir_bundle_to_internal

FIXTURE = Path(__file__).parent / "fixtures" / "oas_nraf_example.json"


@pytest.fixture()
def internal() -> dict:
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return fhir_bundle_to_internal(bundle)


def test_flag_present(internal: dict):
    assert internal["flag"]["present"] is True
    assert internal["flag"]["category"] == "NRAF"


def test_one_of_each_part_classified(internal: dict):
    # The OAS example contains one adjustment, one impairment and one underlying
    # condition. They are classified structurally (resource type + code system),
    # independent of the indicator's flag-detail references.
    assert len(internal["adjustments"]) == 1
    assert len(internal["impairments"]) == 1
    assert len(internal["conditions"]) == 1


def test_adjustment_has_snomed_code(internal: dict):
    adj = internal["adjustments"][0]
    assert adj["categoryCode"] == "003"
    assert adj["code"]["system"] == "https://snomed.info/sct"
    assert adj["code"]["code"] == "719561001"


def test_impairment_uses_ra_condition_code(internal: dict):
    imp = internal["impairments"][0]
    assert imp["code"]["code"] == "7"
    assert "RA-ConditionCode" in imp["code"]["system"]


def test_per_resource_notes_captured(internal: dict):
    # The OAS example carries free-text notes on the adjustment (Extension-FlagNotes)
    # and on the impairment/condition (note[]). These must not be dropped.
    assert internal["adjustments"][0]["notes"][0]["text"] == "A note about the adjustment"
    impairment_notes = internal["impairments"][0]["notes"]
    assert impairment_notes and "Impairment" in impairment_notes[0]["text"]
    condition_notes = internal["conditions"][0]["notes"]
    assert condition_notes and "Underlying Condition" in condition_notes[0]["text"]
