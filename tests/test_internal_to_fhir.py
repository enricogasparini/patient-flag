"""Tests for the write path: internal JSON -> FHIR transaction Bundle.

The Bundle shape mirrors the official "Add RA Record" create example: a
``transaction`` Bundle whose entries carry only the ``resource`` (no per-entry
``fullUrl``/``request`` scaffolding, no resource ids, no ``flag-detail``).
"""

import pytest

from patient_flag.codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    FLAG_DETAIL_URL,
    FLAG_NOTES_URL,
    PATIENT_FLAG_CATEGORY_SYSTEM,
)
from patient_flag.fhir_to_internal import fhir_bundle_to_internal
from patient_flag.internal_to_fhir import internal_to_fhir_bundle

INTERNAL = {
    "nhsNumber": "9449306753",
    "flag": {"notes": [{"text": "prefers written comms", "author": "Dr Smith"}]},
    "adjustments": [
        {
            "categoryCode": "001",
            "categoryDisplay": "Communication support",
            "code": {
                "system": "https://snomed.info/sct",
                "code": "520491000000109",
                "display": "Preferred method of communication: written",
            },
            "notes": [{"text": "large print, 16pt", "author": "Dr Smith"}],
        }
    ],
    "impairments": [
        {
            "code": {
                "system": "https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode",
                "code": "6",
                "display": "Memory",
            },
            "notes": [{"text": "written reminders help", "author": "Dr Smith"}],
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


@pytest.fixture()
def bundle() -> dict:
    return internal_to_fhir_bundle(INTERNAL, bundle_id="b1")


def _resources(bundle: dict) -> list[dict]:
    return [e["resource"] for e in bundle["entry"]]


def _by_type(bundle: dict, resource_type: str) -> list[dict]:
    return [r for r in _resources(bundle) if r["resourceType"] == resource_type]


def _adjustment(bundle: dict) -> dict:
    return next(
        r
        for r in _by_type(bundle, "Flag")
        if any(
            c.get("system") == ADJUSTMENT_CATEGORY_SYSTEM
            for cat in r.get("category", [])
            for c in cat.get("coding", [])
        )
    )


def test_is_transaction_bundle(bundle: dict):
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "transaction"
    assert bundle["id"] == "b1"


def test_bundle_id_generated_when_not_supplied():
    # The Patient Flags API requires a Bundle id on create (a missing id is
    # rejected with HTTP 400), so one is always emitted; a UUID when not supplied.
    bundle = internal_to_fhir_bundle(INTERNAL)
    assert len(bundle["id"]) == 36 and bundle["id"].count("-") == 4


def test_entry_count(bundle: dict):
    # indicator + 1 adjustment + 1 impairment + 1 condition
    assert len(bundle["entry"]) == 4


def test_entries_have_no_request_or_fullurl_scaffolding(bundle: dict):
    # Matches the OAS create example: entries carry only `resource`.
    for entry in bundle["entry"]:
        assert set(entry.keys()) == {"resource"}


def test_resources_have_no_ids(bundle: dict):
    for resource in _resources(bundle):
        assert "id" not in resource


def test_indicator_is_first_and_nraf(bundle: dict):
    indicator = bundle["entry"][0]["resource"]
    assert indicator["resourceType"] == "Flag"
    code = indicator["code"]["coding"][0]
    assert code["system"] == PATIENT_FLAG_CATEGORY_SYSTEM
    assert code["code"] == "NRAF"


def test_indicator_has_no_flag_detail_extensions(bundle: dict):
    indicator = bundle["entry"][0]["resource"]
    urls = {e["url"] for e in indicator.get("extension", [])}
    assert FLAG_DETAIL_URL not in urls
    assert FLAG_NOTES_URL in urls  # flag notes still carried


def test_flag_notes_extension_present(bundle: dict):
    indicator = bundle["entry"][0]["resource"]
    notes = [e for e in indicator["extension"] if e["url"] == FLAG_NOTES_URL]
    assert notes[0]["valueAnnotation"]["text"] == "prefers written comms"
    assert notes[0]["valueAnnotation"]["authorString"] == "Dr Smith"


def test_adjustment_has_both_categories_and_snomed(bundle: dict):
    adj = _adjustment(bundle)
    systems = {c["system"] for cat in adj["category"] for c in cat["coding"]}
    assert ADJUSTMENT_CATEGORY_SYSTEM in systems
    assert PATIENT_FLAG_CATEGORY_SYSTEM in systems
    assert adj["code"]["coding"][0]["code"] == "520491000000109"


def test_adjustment_notes_emitted_as_flag_notes_extension(bundle: dict):
    adj = _adjustment(bundle)
    notes = [e for e in adj.get("extension", []) if e["url"] == FLAG_NOTES_URL]
    assert notes[0]["valueAnnotation"]["text"] == "large print, 16pt"


def test_condition_notes_emitted_as_note_element(bundle: dict):
    # The impairment carries a note[]; the underlying condition (no notes) does not.
    conditions = _by_type(bundle, "Condition")
    with_notes = [c for c in conditions if c.get("note")]
    assert len(with_notes) == 1
    assert with_notes[0]["note"][0]["text"] == "written reminders help"
    assert with_notes[0]["note"][0]["authorString"] == "Dr Smith"


def test_resources_declare_england_profiles(bundle: dict):
    for resource in _resources(bundle):
        assert resource["meta"]["profile"], "every resource declares a profile"


def test_provenance_present_when_supplied(bundle: dict):
    for resource in _resources(bundle):
        prov = [c for c in resource.get("contained", []) if c["resourceType"] == "Provenance"]
        assert prov, "every resource carries contained provenance when supplied"
        assert prov[0]["agent"][0]["who"]["display"] == "Dr Smith"


def test_no_fabricated_provenance_when_absent():
    bundle = internal_to_fhir_bundle(
        {"nhsNumber": "9449306753", "adjustments": [{"categoryCode": "001", "code": {"code": "x"}}]}
    )
    for resource in _resources(bundle):
        # No provenance supplied -> no contained Provenance, no invented author.
        assert "contained" not in resource


def test_recorded_is_stamped_when_provenance_has_none():
    # FHIR Provenance.recorded is mandatory (and the API rejects its absence with
    # HTTP 400), so it is stamped with the current instant when not supplied.
    bundle = internal_to_fhir_bundle(
        {"nhsNumber": "9449306753", "provenance": {"recordedBy": "Dr X"}}
    )
    prov = bundle["entry"][0]["resource"]["contained"][0]
    assert prov["recorded"]  # non-empty ISO-8601 timestamp
    assert "T" in prov["recorded"]


def test_activity_code_honoured_when_supplied():
    bundle = internal_to_fhir_bundle(
        {"nhsNumber": "9449306753", "provenance": {"recordedBy": "Dr X", "activity": "UPDATE"}}
    )
    activity = bundle["entry"][0]["resource"]["contained"][0]["activity"]["coding"][0]
    assert activity["code"] == "UPDATE"


def test_status_carried_onto_indicator_and_adjustment():
    bundle = internal_to_fhir_bundle(
        {
            "nhsNumber": "9449306753",
            "flag": {"status": "inactive"},
            "adjustments": [{"status": "inactive", "categoryCode": "001", "code": {"code": "x"}}],
        }
    )
    assert bundle["entry"][0]["resource"]["status"] == "inactive"  # indicator
    assert bundle["entry"][1]["resource"]["status"] == "inactive"  # adjustment


def test_subject_reference_uses_nhs_number(bundle: dict):
    for resource in _resources(bundle):
        assert resource["subject"]["reference"].endswith("9449306753")


def test_missing_nhs_number_raises():
    with pytest.raises(ValueError):
        internal_to_fhir_bundle({"adjustments": []})


def test_record_without_the_flag_is_never_written_as_an_active_flag():
    # A read that found no flag gives such a record.
    record = {"nhsNumber": "9449306753", "flag": {"present": False, "status": None}}
    with pytest.raises(ValueError, match="present"):
        internal_to_fhir_bundle(record)


@pytest.mark.parametrize("present", [0, 1, None, "false", "true", ""])
def test_present_must_be_a_boolean(present):
    record = {"nhsNumber": "9449306753", "flag": {"present": present}}
    with pytest.raises(ValueError, match="present"):
        internal_to_fhir_bundle(record)


def test_record_that_a_read_gave_can_be_written():
    record = {"nhsNumber": "9449306753", "flag": {"present": True, "status": "inactive"}}
    bundle = internal_to_fhir_bundle(record)
    assert bundle["entry"][0]["resource"]["status"] == "inactive"


@pytest.mark.parametrize(
    "number",
    [
        "9449306754",
        "944 930 6753",
        "abc",
        "9449306753/../../Patient/9694201438",
        "9449306753\n",
        9449306753,
    ],
)
def test_nhs_number_must_be_valid(number):
    with pytest.raises(ValueError, match="nhsNumber") as exc:
        internal_to_fhir_bundle({"nhsNumber": number})
    assert str(number) not in str(exc.value)


@pytest.mark.parametrize("system", ["http://hl7.org/fhir/sid/icd-10", None])
def test_condition_with_any_other_system_reads_back(system):
    code = {"system": system, "code": "G30", "display": "x"}
    bundle = internal_to_fhir_bundle({"nhsNumber": "9449306753", "conditions": [{"code": code}]})
    assert [c["code"] for c in fhir_bundle_to_internal(bundle)["conditions"]] == [code]


@pytest.mark.parametrize("part", ["impairments", "conditions"])
def test_system_that_resembles_the_impairment_system_is_refused(part):
    # The read converter refuses it, because it could be an impairment.
    system = "https://fhir.nhs.uk/England/CodeSystem/ra-conditioncode"
    record = {"nhsNumber": "9449306753", part: [{"code": {"system": system, "code": "6"}}]}
    with pytest.raises(ValueError, match="RA-ConditionCode"):
        internal_to_fhir_bundle(record)


@pytest.mark.parametrize("category", [None, ""])
def test_adjustment_without_a_category_is_refused(category):
    adjustment = {"categoryCode": category, "code": {"code": "1"}}
    with pytest.raises(ValueError, match="categoryCode"):
        internal_to_fhir_bundle({"nhsNumber": "9449306753", "adjustments": [adjustment]})


@pytest.mark.parametrize("part", ["adjustments", "impairments", "conditions"])
@pytest.mark.parametrize(
    "code", [None, {}, {"code": None}, {"code": ""}, {"display": "text only"}], ids=str
)
def test_part_without_a_code_is_refused(part, code):
    record = {"nhsNumber": "9449306753", part: [{"categoryCode": "001", "code": code}]}
    with pytest.raises(ValueError, match="code"):
        internal_to_fhir_bundle(record)


def test_empty_record_produces_indicator_only():
    bundle = internal_to_fhir_bundle({"nhsNumber": "9449306753"})
    assert len(bundle["entry"]) == 1
    assert bundle["entry"][0]["resource"]["code"]["coding"][0]["code"] == "NRAF"
