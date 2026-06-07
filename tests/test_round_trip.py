"""Round-trip tests: internal -> FHIR -> internal preserves clinical content.

Resource ids are not asserted (the write path emits none, per the create
example). The invariant is that the clinical content — NHS number, adjustments,
impairments, conditions, codes, categories, notes (incl. author and unicode) and
provenance — survives the round trip unchanged.
"""

from patient_flag.fhir_to_internal import fhir_bundle_to_internal
from patient_flag.internal_to_fhir import internal_to_fhir_bundle

INTERNAL = {
    "nhsNumber": "9449306753",
    "flag": {"notes": [{"text": "prefers written comms — café ☕ ñ", "author": "Dr Smith"}]},
    "adjustments": [
        {
            "categoryCode": "001",
            "categoryDisplay": "Communication support",
            "code": {
                "system": "https://snomed.info/sct",
                "code": "520491000000109",
                "display": "Preferred method of communication: written",
            },
            "notes": [{"text": "large print", "author": "Nurse Jones"}],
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
    "provenance": {
        "recordedBy": "Dr Smith",
        "organisation": "Test Practice",
        "recorded": "2026-06-06T09:30:00+00:00",
    },
}


def _round_trip(internal: dict) -> dict:
    return fhir_bundle_to_internal(internal_to_fhir_bundle(internal))


def test_nhs_number_survives():
    assert _round_trip(INTERNAL)["nhsNumber"] == "9449306753"


def test_counts_survive():
    out = _round_trip(INTERNAL)
    assert len(out["adjustments"]) == 1
    assert len(out["impairments"]) == 1
    assert len(out["conditions"]) == 1


def test_adjustment_code_and_category_survive():
    adj = _round_trip(INTERNAL)["adjustments"][0]
    assert adj["categoryCode"] == "001"
    assert adj["categoryDisplay"] == "Communication support"
    assert adj["code"]["code"] == "520491000000109"
    assert adj["code"]["display"] == "Preferred method of communication: written"
    assert adj["code"]["system"] == "https://snomed.info/sct"


def test_adjustment_note_survives_with_author():
    adj = _round_trip(INTERNAL)["adjustments"][0]
    assert adj["notes"][0]["text"] == "large print"
    assert adj["notes"][0]["author"] == "Nurse Jones"


def test_impairment_code_survives():
    assert _round_trip(INTERNAL)["impairments"][0]["code"]["code"] == "6"


def test_underlying_condition_code_survives():
    assert _round_trip(INTERNAL)["conditions"][0]["code"]["code"] == "2395124124"


def test_flag_notes_survive_including_unicode_and_author():
    flag = _round_trip(INTERNAL)["flag"]
    assert flag["present"] is True
    assert flag["notes"][0]["text"] == "prefers written comms — café ☕ ñ"
    assert flag["notes"][0]["author"] == "Dr Smith"


def test_provenance_survives():
    prov = _round_trip(INTERNAL)["adjustments"][0]["provenance"]
    assert prov["recordedBy"] == "Dr Smith"
    assert prov["organisation"] == "Test Practice"
    assert prov["recorded"] == "2026-06-06T09:30:00+00:00"


def test_minimal_record_round_trips():
    out = _round_trip({"nhsNumber": "9449306753"})
    assert out["flag"]["present"] is True
    assert out["adjustments"] == []


def test_non_default_status_survives():
    record = {
        "nhsNumber": "9449306753",
        "flag": {"status": "inactive"},
        # An adjustment needs a categoryCode (RA-AdjustmentCategory) to be a valid,
        # round-trippable adjustment.
        "adjustments": [{"status": "inactive", "categoryCode": "001", "code": {"code": "111"}}],
    }
    out = _round_trip(record)
    assert out["flag"]["status"] == "inactive"
    assert out["adjustments"][0]["status"] == "inactive"
