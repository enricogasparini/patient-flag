"""Tests for the FHIR Bundle -> internal JSON read converter (fhir_to_internal).

These run fully offline against the captured sandbox fixture, so they are
CI-safe with no network dependency.
"""

import json
from pathlib import Path

import pytest

from patient_flag.codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    CONDITION_CODE_SYSTEM,
    PATIENT_FLAG_CATEGORY_SYSTEM,
    SNOMED_SYSTEM,
)
from patient_flag.fhir_to_internal import UnsupportedFlagTypeError, fhir_bundle_to_internal

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"

PATIENT_REF = "https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient/9449306753"


def _flag(code_system, code, *, categories=None, fid=None, extension=None):
    resource = {
        "resourceType": "Flag",
        "code": {"coding": [{"system": code_system, "code": code}]},
        "category": categories or [],
        "subject": {"reference": PATIENT_REF},
    }
    if fid:
        resource["id"] = fid
    if extension is not None:
        resource["extension"] = extension
    return {"resource": resource}


def _condition(code_system, code, *, note=None):
    resource = {
        "resourceType": "Condition",
        "code": {"coding": [{"system": code_system, "code": code}]},
        "category": [{"coding": [{"system": PATIENT_FLAG_CATEGORY_SYSTEM, "code": "NRAF"}]}],
        "subject": {"reference": PATIENT_REF},
    }
    if note is not None:
        resource["note"] = note
    return {"resource": resource}


def _nraf_cat():
    return {"coding": [{"system": PATIENT_FLAG_CATEGORY_SYSTEM, "code": "NRAF"}]}


def _adj_cat(code="001"):
    return {"coding": [{"system": ADJUSTMENT_CATEGORY_SYSTEM, "code": code}]}


@pytest.fixture()
def bundle() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture()
def internal(bundle: dict) -> dict:
    return fhir_bundle_to_internal(bundle)


def test_nhs_number_extracted(internal: dict):
    assert internal["nhsNumber"] == "9449306753"


def test_flag_present_and_summarised(internal: dict):
    flag = internal["flag"]
    assert flag["present"] is True
    assert flag["flagId"] == "40ae1d57-746f-4188-a681-17b3bb6b69dd"
    assert flag["status"] == "active"
    assert flag["category"] == "NRAF"
    assert flag["categoryDisplay"] == "National Reasonable Adjustments Flag"
    assert flag["lastUpdated"] == "2025-01-01T01:10:10+00:00"


def test_flag_notes_preserved_including_unicode(internal: dict):
    notes = internal["flag"]["notes"]
    assert notes == [{"text": "A unicode Ǝ string ñ", "author": "authorString"}]


def test_adjustment_converted(internal: dict):
    assert len(internal["adjustments"]) == 1
    adj = internal["adjustments"][0]
    assert adj["id"] == "0630ada4-7e35-49b5-af7b-926a3a937820"
    assert adj["status"] == "active"
    assert adj["categoryCode"] == "001"
    assert adj["categoryDisplay"] == "Communication support"
    assert adj["code"] == {
        "system": "https://snomed.info/sct",
        "code": "520491000000109",
        "display": "Preferred method of communication: written",
    }


def test_impairment_classified_as_ra_condition_code(internal: dict):
    # An impairment is a Condition resource coded against RA-ConditionCode;
    # it is classified structurally, not via the indicator's flag-detail refs.
    assert len(internal["impairments"]) == 1
    imp = internal["impairments"][0]
    assert imp["id"] == "a6546ed0-3c1c-4e86-8ee4-8c55d2d2fce7"
    assert imp["code"]["code"] == "6"
    assert imp["code"]["display"] == "Memory"


def test_underlying_condition_classified_as_snomed(internal: dict):
    assert len(internal["conditions"]) == 1
    cond = internal["conditions"][0]
    assert cond["id"] == "3cb5ed19-619f-4b42-bd09-daa69adc459b"
    assert cond["code"]["code"] == "2395124124"


def test_provenance_preserved(internal: dict):
    prov = internal["adjustments"][0]["provenance"]
    assert prov["recorded"] == "2018-07-24T10:05:33+00:00"
    assert prov["recordedBy"] == "Some user"
    assert prov["organisation"] == "Some Org"
    assert prov["activity"] == "CREATE"


def test_empty_bundle_reports_no_flag():
    empty = {"resourceType": "Bundle", "type": "searchset", "total": 0, "entry": []}
    internal = fhir_bundle_to_internal(empty)
    assert internal["flag"]["present"] is False
    assert internal["adjustments"] == []
    assert internal["impairments"] == []
    assert internal["conditions"] == []


def test_rejects_non_bundle():
    with pytest.raises(ValueError):
        fhir_bundle_to_internal({"resourceType": "OperationOutcome"})


# --- multi-flag / classification robustness ---------------------------------


def test_fgm_indicator_not_misclassified_as_adjustment():
    # An unfiltered GET can return NRAF + FGM in one bundle. The FGM indicator
    # must NOT appear as a reasonable-adjustment adjustment.
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "FGM", categories=[_nraf_cat()], fid="fgm"),
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            _flag(SNOMED_SYSTEM, "520491000000109", categories=[_adj_cat(), _nraf_cat()], fid="a"),
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    adj_codes = [(a.get("code") or {}).get("code") for a in out["adjustments"]]
    assert adj_codes == ["520491000000109"]
    assert "FGM" not in adj_codes
    assert out["flag"]["category"] == "NRAF"


def test_fgm_condition_not_leaked_into_nraf():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            # A condition tagged to the FGM flag must be skipped.
            {
                "resource": {
                    "resourceType": "Condition",
                    "code": {"coding": [{"system": SNOMED_SYSTEM, "code": "999"}]},
                    "category": [
                        {"coding": [{"system": PATIENT_FLAG_CATEGORY_SYSTEM, "code": "FGM"}]}
                    ],
                    "subject": {"reference": PATIENT_REF},
                }
            },
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["conditions"] == []
    assert out["impairments"] == []


def test_multiple_parts_classified():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            _flag(SNOMED_SYSTEM, "111", categories=[_adj_cat("001"), _nraf_cat()]),
            _flag(SNOMED_SYSTEM, "222", categories=[_adj_cat("002"), _nraf_cat()]),
            _condition(CONDITION_CODE_SYSTEM, "6"),
            _condition(CONDITION_CODE_SYSTEM, "7"),
            _condition(SNOMED_SYSTEM, "333"),
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert {a["code"]["code"] for a in out["adjustments"]} == {"111", "222"}
    assert {i["code"]["code"] for i in out["impairments"]} == {"6", "7"}
    assert {c["code"]["code"] for c in out["conditions"]} == {"333"}


def test_condition_note_captured():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            _condition(
                SNOMED_SYSTEM,
                "333",
                note=[{"text": "context note", "authorString": "Dr X"}],
            ),
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["conditions"][0]["notes"] == [{"text": "context note", "author": "Dr X"}]


def test_snomed_http_variant_matched():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            _flag("http://snomed.info/sct", "111", categories=[_adj_cat(), _nraf_cat()]),
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["adjustments"][0]["code"]["code"] == "111"


# --- indicator selection edge cases -----------------------------------------


def test_indicator_without_flag_detail_still_found():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [_flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="i")],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["flag"]["present"] is True
    assert out["flag"]["flagId"] == "i"


def test_indicator_with_flag_detail_preferred_over_plain():
    detail = [
        {
            "url": "http://hl7.org/fhir/StructureDefinition/flag-detail",
            "valueReference": {"reference": "urn:uuid:x", "type": "Adjustment"},
        }
    ]
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="plain"),
            _flag(
                PATIENT_FLAG_CATEGORY_SYSTEM,
                "NRAF",
                categories=[_nraf_cat()],
                fid="withdetail",
                extension=detail,
            ),
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["flag"]["flagId"] == "withdetail"


# --- defensive tolerance of malformed input ---------------------------------


def test_malformed_entries_tolerated():
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            {},  # no resource
            {"resource": {}},  # empty resource
            {"resource": {"resourceType": "Flag"}},  # flag with no code/category
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            {"resource": {"resourceType": "Condition"}},  # condition with no code
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert out["flag"]["present"] is True
    # The code-less Condition is classified as an underlying condition with null code.
    assert out["conditions"] and out["conditions"][0]["code"] is None


def test_missing_entry_key_tolerated():
    out = fhir_bundle_to_internal({"resourceType": "Bundle", "type": "searchset"})
    assert out["flag"]["present"] is False


def test_condition_with_both_ra_and_snomed_codes_is_impairment():
    # A Condition coded against RA-ConditionCode is an impairment even if it also
    # carries a SNOMED coding; the impairment code resolves to the RA-ConditionCode.
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf"),
            {
                "resource": {
                    "resourceType": "Condition",
                    "code": {
                        "coding": [
                            {"system": SNOMED_SYSTEM, "code": "999"},
                            {"system": CONDITION_CODE_SYSTEM, "code": "6", "display": "Memory"},
                        ]
                    },
                    "category": [_nraf_cat()],
                    "subject": {"reference": PATIENT_REF},
                }
            },
        ],
    }
    out = fhir_bundle_to_internal(bundle)
    assert len(out["impairments"]) == 1
    assert out["conditions"] == []
    assert out["impairments"][0]["code"]["code"] == "6"


# --- bundles that cannot say whether an NRAF flag exists ---------------------


def _searchset(entries, self_url=None):
    bundle = {"resourceType": "Bundle", "type": "searchset", "entry": entries}
    if self_url:
        bundle["link"] = [{"relation": "self", "url": self_url}]
    return bundle


def _fgm_flag():
    fgm = {"coding": [{"system": PATIENT_FLAG_CATEGORY_SYSTEM, "code": "FGM"}]}
    return _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "FGM", categories=[fgm], fid="fgm")


@pytest.mark.parametrize("code", ["FGM", "CP-IS"])
@pytest.mark.parametrize("with_entry", [True, False])
def test_search_for_another_flag_type_is_refused(code, with_entry):
    # The search never asked about NRAF, so "not present" would be a false negative.
    entries = [_fgm_flag()] if with_entry else []
    url = f"https://x.test/PatientFlag?code={code}&patient=9449306753"
    with pytest.raises(UnsupportedFlagTypeError) as exc:
        fhir_bundle_to_internal(_searchset(entries, url))
    assert "9449306753" not in str(exc.value)


def test_other_flag_type_without_self_link_is_refused():
    # Nothing says which flag types the search covered.
    with pytest.raises(UnsupportedFlagTypeError):
        fhir_bundle_to_internal(_searchset([_fgm_flag()]))


def test_unfiltered_search_with_only_another_flag_reports_not_present():
    # An unfiltered search covers every flag type, so NRAF really is absent.
    url = "https://x.test/PatientFlag?patient=9449306753"
    out = fhir_bundle_to_internal(_searchset([_fgm_flag()], url))
    assert out["flag"]["present"] is False


def test_nraf_search_with_no_match_reports_not_present():
    url = "https://x.test/PatientFlag?code=NRAF&patient=9449306753"
    assert fhir_bundle_to_internal(_searchset([], url))["flag"]["present"] is False


# --- the requested code, and malformed bundles --------------------------------


@pytest.mark.parametrize("requested", ["FGM", "CP-IS"])
@pytest.mark.parametrize(
    "bundle",
    [
        _searchset([]),
        _searchset([], "https://x.test/PatientFlag?patient=9449306753"),
        _searchset([_fgm_flag()], "https://x.test/PatientFlag?patient=9449306753"),
        _searchset([], "https://x.test/PatientFlag?code=NRAF&patient=9449306753"),
    ],
)
def test_requested_code_other_than_nraf_is_refused_whatever_the_link_says(requested, bundle):
    with pytest.raises(UnsupportedFlagTypeError):
        fhir_bundle_to_internal(bundle, requested_code=requested)


def test_requested_nraf_converts():
    out = fhir_bundle_to_internal(_searchset([]), requested_code="NRAF")
    assert out["flag"]["present"] is False


@pytest.mark.parametrize(
    "link",
    [
        [None],
        ["x"],
        {"relation": "self", "url": "https://x.test/PatientFlag?patient=1"},
        {},
        [{"relation": "self"}],
        [{"relation": "self", "url": ""}],
        [{"relation": "self", "url": 5}],
        [{"relation": "self", "url": "garbage"}],
        [{"relation": "self", "url": "https://x.test/PatientFlag"}],
        [{"relation": "self", "url": "https://x.test/PatientFlag?code=&patient=1"}],
        [{"relation": "self", "url": "https://x.test/PatientFlag?Code=FGM&patient=1"}],
        [{"relation": "self", "url": "https://x.test/PatientFlag?code=NRAF&code=FGM&patient=1"}],
        [{"relation": "self", "url": "http://[9449306753/PatientFlag?patient=1"}],
    ],
)
def test_unreadable_link_never_reads_as_not_present(link):
    bundle = {"resourceType": "Bundle", "type": "searchset", "link": link, "entry": []}
    with pytest.raises(ValueError) as exc:
        fhir_bundle_to_internal(bundle)
    assert "9449306753" not in str(exc.value)
    # A chained exception would repeat the link in a stack trace.
    assert exc.value.__context__ is None or exc.value.__suppress_context__


MALFORMED_BODIES = [
    "text",
    5,
    {"resourceType": "Bundle", "entry": {}},
    {"resourceType": "Bundle", "entry": "x"},
    {"resourceType": "Bundle", "entry": [None]},
    {"resourceType": "Bundle", "entry": [{}]},
    {"resourceType": "Bundle", "entry": [{"resource": "x"}]},
    {"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Flag"}}]},
    {"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Flag", "code": "x"}}]},
    {"resourceType": "Bundle", "total": 1, "entry": []},
]


@pytest.mark.parametrize("body", MALFORMED_BODIES)
def test_malformed_body_never_reads_as_not_present(body):
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(body)


def test_malformed_part_beside_an_indicator_raises_value_error():
    indicator = _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="i")
    indicator["resource"]["contained"] = [{"resourceType": "Provenance", "agent": {"who": 1}}]
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset([indicator]))


@pytest.mark.parametrize(
    "damage",
    [
        {"code": {"coding": []}},
        {"code": {"coding": [{"system": PATIENT_FLAG_CATEGORY_SYSTEM}]}},
        {"code": {"coding": [{"system": "x", "code": "NRAF"}]}},
        {"resourceType": True},
        {"resourceType": "x"},
    ],
)
def test_damaged_indicator_never_reads_as_not_present(bundle, damage):
    indicator = next(
        e["resource"]
        for e in bundle["entry"]
        if e["resource"]["id"] == "40ae1d57-746f-4188-a681-17b3bb6b69dd"
    )
    indicator.update(damage)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


@pytest.mark.parametrize("query", ["patient=9449306753", "code=NRAF&patient=9449306753"])
@pytest.mark.parametrize(
    "part",
    [
        _flag(SNOMED_SYSTEM, "111", categories=[_adj_cat(), _nraf_cat()]),
        _condition(CONDITION_CODE_SYSTEM, "001"),
        _condition(SNOMED_SYSTEM, "222"),
    ],
    ids=["adjustment", "impairment", "condition"],
)
def test_part_without_an_indicator_is_refused(part, query):
    # The patient has reasonable-adjustment data, so "not present" would be wrong.
    with pytest.raises(ValueError) as exc:
        fhir_bundle_to_internal(_searchset([part], f"https://x.test/PatientFlag?{query}"))
    assert not isinstance(exc.value, UnsupportedFlagTypeError)
    assert "9449306753" not in str(exc.value)


_UNFILTERED = "https://x.test/PatientFlag?patient=9449306753"


@pytest.mark.parametrize(
    "extra",
    [
        {"total": 2},
        {
            "link": [
                {"relation": "self", "url": _UNFILTERED},
                {"relation": "next", "url": _UNFILTERED + "&page=2"},
            ]
        },
    ],
)
def test_partial_result_without_an_indicator_is_refused(extra):
    # The NRAF flag could be in the part that is missing.
    bundle = {**_searchset([_fgm_flag()], _UNFILTERED), **extra}
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, requested_code="NRAF")


def test_complete_result_with_a_total_reports_not_present():
    bundle = {**_searchset([_fgm_flag()], _UNFILTERED), "total": 1}
    assert fhir_bundle_to_internal(bundle)["flag"]["present"] is False
