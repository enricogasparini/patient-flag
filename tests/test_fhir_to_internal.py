"""Tests for the FHIR Bundle -> internal JSON read converter (fhir_to_internal).

These run fully offline against the captured sandbox fixture, so they are
CI-safe with no network dependency.
"""

import copy
import json
from pathlib import Path
from urllib.parse import quote

import pytest

from patient_flag.codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    CONDITION_CODE_SYSTEM,
    FLAG_DETAIL_URL,
    FLAG_NOTES_URL,
    PATIENT_FLAG_CATEGORY_SYSTEM,
    SNOMED_SYSTEM,
)
from patient_flag.fhir_to_internal import (
    PatientMismatchError,
    UnsupportedFlagTypeError,
    fhir_bundle_to_internal,
)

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
    url = "https://x.test/PatientFlag?code=NRAF&patient=9449306753"
    empty = _searchset([], url, total=0)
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
            _fgm_flag(),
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


# --- a Bundle that cannot be read in full is refused --------------------------


def _indicator(**fields):
    entry = _flag(PATIENT_FLAG_CATEGORY_SYSTEM, "NRAF", categories=[_nraf_cat()], fid="nraf")
    entry["resource"].update(fields)
    return entry


def _other_system(system):
    return {"coding": [{"system": system + "/", "code": "001"}]}


def _with_coding(entry, system, code):
    entry["resource"]["code"]["coding"].append({"system": system, "code": code})
    return entry


def test_http_forms_of_the_nhs_addresses_are_read_like_the_https_forms(bundle):
    expected = fhir_bundle_to_internal(bundle)
    text = json.dumps(bundle).replace("https://fhir.nhs.uk", "http://fhir.nhs.uk")
    out = fhir_bundle_to_internal(json.loads(text), requested_code="NRAF")
    for name in ("adjustments", "impairments", "conditions"):
        assert len(out[name]) == len(expected[name]) == 1
        assert out[name][0]["code"]["code"] == expected[name][0]["code"]["code"]
    assert out["flag"] == expected["flag"]


def test_https_form_of_flag_detail_still_names_the_parts(bundle):
    text = json.dumps(bundle).replace("http://hl7.org/fhir/Str", "https://hl7.org/fhir/Str")
    bundle = json.loads(text)
    del bundle["entry"][0]
    bundle["total"] = 3
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


@pytest.mark.parametrize(
    "entry",
    [
        {},
        {"resource": {}},
        {"resource": {"resourceType": "Flag", "subject": {"reference": PATIENT_REF}}},
        {"resource": {"resourceType": "Condition", "subject": {"reference": PATIENT_REF}}},
        _flag(SNOMED_SYSTEM, "111", categories=[_nraf_cat()]),
        _flag(SNOMED_SYSTEM, "111", categories=[_adj_cat(None), _nraf_cat()]),
        _flag(SNOMED_SYSTEM, None, categories=[_adj_cat(), _nraf_cat()]),
        _flag(SNOMED_SYSTEM, "111", categories=[_other_system(ADJUSTMENT_CATEGORY_SYSTEM)]),
        _condition(SNOMED_SYSTEM, None),
        _condition(CONDITION_CODE_SYSTEM, ""),
        # Each of these could be an impairment, so it must not pass as a condition.
        _condition(CONDITION_CODE_SYSTEM + "/", "6"),
        _condition(CONDITION_CODE_SYSTEM.upper(), "6"),
        _condition("urn:RA-ConditionCode", "6"),
        _with_coding(_condition(SNOMED_SYSTEM, "1"), CONDITION_CODE_SYSTEM + "|1", "6"),
        {"resource": {"resourceType": "Observation", "category": [_nraf_cat()]}},
    ],
)
def test_unreadable_part_beside_an_indicator_is_refused(entry):
    # Leaving the part out would make the record look complete.
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset([_indicator(), entry]))


def test_unrelated_resource_beside_an_indicator_is_ignored():
    unrelated = {"resource": {"resourceType": "Organization", "id": "o"}}
    out = fhir_bundle_to_internal(_searchset([_indicator(), unrelated]))
    assert out["flag"]["present"] is True


def test_missing_entry_key_tolerated():
    bundle = _searchset([], "https://x.test/PatientFlag?patient=9449306753", total=0)
    del bundle["entry"]
    out = fhir_bundle_to_internal(bundle)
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


def _searchset(entries, self_url=None, **fields):
    bundle = {"resourceType": "Bundle", "type": "searchset", "entry": entries, **fields}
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
    out = fhir_bundle_to_internal(_searchset([_fgm_flag()], url, total=1))
    assert out["flag"]["present"] is False


def test_nraf_search_with_no_match_reports_not_present():
    url = "https://x.test/PatientFlag?code=NRAF&patient=9449306753"
    assert fhir_bundle_to_internal(_searchset([], url, total=0))["flag"]["present"] is False


# --- the requested code, and malformed bundles --------------------------------


@pytest.mark.parametrize("requested", ["FGM", "CP-IS"])
@pytest.mark.parametrize(
    "bundle",
    [
        _searchset([]),
        _searchset([], "https://x.test/PatientFlag?patient=9449306753", total=0),
        _searchset([_fgm_flag()], "https://x.test/PatientFlag?patient=9449306753"),
        _searchset([], "https://x.test/PatientFlag?code=NRAF&patient=9449306753"),
    ],
)
def test_requested_code_other_than_nraf_is_refused_whatever_the_link_says(requested, bundle):
    with pytest.raises(UnsupportedFlagTypeError):
        fhir_bundle_to_internal(bundle, requested_code=requested)


def test_requested_nraf_converts():
    bundle = _searchset([], "https://x.test/PatientFlag?code=NRAF&patient=9449306753", total=0)
    out = fhir_bundle_to_internal(bundle, requested_code="NRAF", requested_nhs_number="9449306753")
    assert out["flag"]["present"] is False


@pytest.mark.parametrize(
    "arguments", [{"requested_code": "NRAF"}, {"requested_nhs_number": "9449306753"}, {}]
)
@pytest.mark.parametrize("missing", ["total", "link", "both"])
def test_reply_without_a_flag_must_show_what_it_answers(arguments, missing):
    bundle = _searchset([], "https://x.test/PatientFlag?code=NRAF&patient=9449306753", total=0)
    for key in ["total", "link"] if missing == "both" else [missing]:
        del bundle[key]
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, **arguments)


@pytest.mark.parametrize("total", [-1, "4", 4.0, True, [], {}])
@pytest.mark.parametrize("with_indicator", [False, True])
def test_total_that_is_not_a_count_is_refused(total, with_indicator):
    entries = [_indicator()] if with_indicator else []
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset(entries, total=total))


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
@pytest.mark.parametrize("with_indicator", [False, True])
def test_unreadable_link_is_refused(link, with_indicator):
    bundle = _searchset([_indicator()] if with_indicator else [])
    bundle["link"] = link
    with pytest.raises(ValueError) as exc:
        fhir_bundle_to_internal(bundle)
    assert "9449306753" not in str(exc.value)
    # A chained exception would repeat the link in a stack trace.
    assert exc.value.__context__ is None or exc.value.__suppress_context__


MALFORMED_BODIES = [
    "text",
    5,
    {"resourceType": "Bundle"},
    {"resourceType": "Bundle", "type": "searchset", "entry": {}},
    {"resourceType": "Bundle", "type": "searchset", "entry": "x"},
    {"resourceType": "Bundle", "type": "searchset", "entry": [None]},
    {"resourceType": "Bundle", "type": "searchset", "entry": [{}]},
    {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": "x"}]},
    {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [{"resource": {"resourceType": "Flag"}}],
    },
    {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [{"resource": {"resourceType": "Flag", "code": "x"}}],
    },
    {"resourceType": "Bundle", "type": "searchset", "total": 1, "entry": []},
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


# --- the whole reply, with an indicator in it ---------------------------------

_NRAF_SEARCH = "https://x.test/PatientFlag?code=NRAF&patient=9449306753"
OTHER_PATIENT = "9694201438"
OTHER_REF = PATIENT_REF.replace("9449306753", OTHER_PATIENT)


@pytest.mark.parametrize("arguments", [{}, {"requested_code": "NRAF"}])
@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.update(total=5),
        lambda b: b["link"].append({"relation": "next", "url": _NRAF_SEARCH + "&page=2"}),
        lambda b: b.update(entry=[e for e in b["entry"] if "extension" in e["resource"]], total=2),
        lambda b: b.update(entry=b["entry"][1:], total=3),
        lambda b: b["entry"].append({}),
    ],
    ids=["total", "next link", "no conditions", "one part missing", "empty entry"],
)
def test_incomplete_result_with_an_indicator_is_refused(bundle, change, arguments):
    change(bundle)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, **arguments)


def test_named_part_can_match_by_full_url(bundle):
    entry = bundle["entry"][0]
    entry["fullUrl"] = "urn:uuid:" + entry["resource"].pop("id")
    assert len(fhir_bundle_to_internal(bundle, requested_code="NRAF")["conditions"]) == 1


def test_flag_detail_without_a_reference_is_refused(bundle):
    detail = {"url": "http://hl7.org/fhir/StructureDefinition/flag-detail"}
    for entry in bundle["entry"]:
        if entry["resource"].get("extension"):
            entry["resource"]["extension"].append(detail)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


def test_unfiltered_read_may_name_parts_that_it_leaves_out(bundle):
    # Without a code, the service returns indicators only.
    bundle["entry"] = [e for e in bundle["entry"] if e["resource"].get("extension")]
    bundle["total"] = 1
    bundle["link"][0]["url"] = _UNFILTERED
    out = fhir_bundle_to_internal(bundle, requested_nhs_number="9449306753")
    assert out["flag"]["present"] is True
    assert out["adjustments"] == out["impairments"] == out["conditions"] == []
    # A caller who asked for NRAF should have had the parts.
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, requested_code="NRAF")


def test_indicator_in_a_search_for_another_flag_type_is_refused():
    url = "https://x.test/PatientFlag?code=FGM&patient=9449306753"
    with pytest.raises(UnsupportedFlagTypeError):
        fhir_bundle_to_internal(_searchset([_indicator()], url))


# --- whose record it is -------------------------------------------------------


def test_requested_patient_converts(bundle):
    out = fhir_bundle_to_internal(bundle, requested_nhs_number="9449306753")
    assert out["nhsNumber"] == "9449306753"


def test_reply_about_another_patient_is_refused(bundle):
    with pytest.raises(PatientMismatchError) as exc:
        fhir_bundle_to_internal(bundle, requested_nhs_number=OTHER_PATIENT)
    assert "9449306753" not in str(exc.value)
    assert OTHER_PATIENT not in str(exc.value)


@pytest.mark.parametrize("entries", [[], [_indicator()]])
def test_self_link_about_another_patient_is_refused(entries):
    url = f"https://x.test/PatientFlag?code=NRAF&patient={OTHER_PATIENT}"
    with pytest.raises(PatientMismatchError):
        fhir_bundle_to_internal(
            _searchset(entries, url, total=1 if entries else 0), requested_nhs_number="9449306753"
        )


@pytest.mark.parametrize("position", range(4))
def test_part_about_another_patient_is_refused_even_without_the_argument(bundle, position):
    bundle["entry"][position]["resource"]["subject"]["reference"] = OTHER_REF
    with pytest.raises(PatientMismatchError):
        fhir_bundle_to_internal(bundle)


@pytest.mark.parametrize("reference", [OTHER_REF, f"#patient-{OTHER_PATIENT}"])
def test_other_flag_about_another_patient_is_refused(reference):
    fgm = _fgm_flag()
    fgm["resource"]["subject"]["reference"] = reference
    with pytest.raises(PatientMismatchError):
        fhir_bundle_to_internal(_searchset([_indicator(), fgm], _UNFILTERED))


PATIENT_BASE = "https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient"


@pytest.mark.parametrize(
    "reference",
    [
        "9449306753",
        "Patient/9449306753",
        f"{PATIENT_BASE}/9449306753",
        f"{PATIENT_BASE}/9449306753/",
        f"{PATIENT_BASE}/9449306753/_history/2",
        f"{PATIENT_BASE}/9449306753?x={OTHER_PATIENT}",
    ],
)
def test_every_form_of_the_right_reference_is_accepted(reference):
    url = f"https://x.test/PatientFlag?code=NRAF&patient={quote(reference)}"
    entries = [_indicator(subject={"reference": reference})]
    out = fhir_bundle_to_internal(_searchset(entries, url), requested_nhs_number="9449306753")
    assert out["nhsNumber"] == "9449306753"


@pytest.mark.parametrize(
    "reference",
    [
        f"{PATIENT_BASE}/{OTHER_PATIENT}?x=/9449306753",
        f"{PATIENT_BASE}/{OTHER_PATIENT}#/9449306753",
        f"{PATIENT_BASE}/{OTHER_PATIENT}/9449306753",
        f"{PATIENT_BASE}/{OTHER_PATIENT}/Patient/9449306753",
        f"{PATIENT_BASE}/{OTHER_PATIENT}/_history/9449306753",
        "Group/9449306753",
        "Patient/449306753",
        "Patient/99449306753",
        "urn:uuid:9449306753",
        "#9449306753",
    ],
)
@pytest.mark.parametrize("where", ["subject", "self link"])
def test_reference_that_only_ends_in_the_right_number_is_refused(reference, where):
    link = quote(reference) if where == "self link" else "9449306753"
    subject = {"reference": reference if where == "subject" else PATIENT_REF}
    url = f"https://x.test/PatientFlag?code=NRAF&patient={link}"
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(
            _searchset([_indicator(subject=subject)], url), requested_nhs_number="9449306753"
        )


@pytest.mark.parametrize("subject", [None, {}, {"reference": ""}])
@pytest.mark.parametrize("position", range(4))
def test_part_without_a_patient_is_refused(bundle, position, subject):
    bundle["entry"][position]["resource"]["subject"] = subject
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


# --- more than one indicator --------------------------------------------------


def _note(text):
    annotation = {"text": text}
    return [{"url": FLAG_NOTES_URL, "valueAnnotation": annotation}]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"status": "inactive"}, {"status": "active"}),
        ({"status": "active"}, {}),
        ({"extension": _note("a")}, {"extension": _note("b")}),
        ({"id": "a"}, {"id": "b"}),
        ({"meta": {"lastUpdated": "1999-01-01"}}, {"meta": {"lastUpdated": "2025-01-01"}}),
        ({"id": None}, {"id": None}),
    ],
)
def test_two_indicators_are_refused(first, second):
    # The service holds one flag of each type for a patient.
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset([_indicator(**first), _indicator(**second)]))


def test_the_same_indicator_twice_converts():
    entries = [_indicator(status="active"), _indicator(status="active")]
    assert fhir_bundle_to_internal(_searchset(entries))["flag"]["status"] == "active"


@pytest.mark.parametrize("system", ["http://hl7.org/fhir/sid/icd-10", None])
def test_condition_without_a_snomed_code_is_listed(system):
    # The service does not check the codes of underlying conditions.
    out = fhir_bundle_to_internal(_searchset([_indicator(), _condition(system, "G30")]))
    assert out["impairments"] == []
    assert [c["code"]["system"] for c in out["conditions"]] == [system]
    assert out["conditions"][0]["code"]["code"] == "G30"


@pytest.mark.parametrize("position", [0, 1, 3])
@pytest.mark.parametrize("change", [{"meta": {"versionId": "2"}}, {"note": [{"text": "old"}]}])
def test_one_resource_with_two_contents_is_refused(bundle, position, change):
    # One of the two is out of date, and the reply does not show which.
    other = copy.deepcopy(bundle["entry"][position])
    other["resource"].update(change)
    bundle["entry"].append(other)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


@pytest.mark.parametrize("position", [0, 1, 3])
def test_the_same_part_twice_appears_once(bundle, position):
    once = fhir_bundle_to_internal(bundle)
    bundle["entry"].append(copy.deepcopy(bundle["entry"][position]))
    assert fhir_bundle_to_internal(bundle) == once


@pytest.mark.parametrize("extra", ["repeat", "warning"])
def test_total_is_not_met_by_an_entry_that_adds_nothing(bundle, extra):
    # The indicator names no parts here, so only the total shows that one is missing.
    indicator = next(
        e
        for e in bundle["entry"]
        if any(x["url"] == FLAG_DETAIL_URL for x in e["resource"].get("extension", []))
    )
    del indicator["resource"]["extension"]
    parts = [e for e in bundle["entry"] if e is not indicator]
    bundle["entry"] = [indicator, *parts[:2]]
    issue = {"severity": "warning", "code": "processing"}
    outcome = {"resource": {"resourceType": "OperationOutcome", "issue": [issue]}}
    bundle["entry"].append(copy.deepcopy(bundle["entry"][1]) if extra == "repeat" else outcome)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


# --- only a search result can say "not present" -------------------------------


@pytest.mark.parametrize("bundle_type", [None, "history", "transaction-response", "transaction"])
def test_bundle_that_is_not_a_search_result_never_reads_as_not_present(bundle_type):
    with pytest.raises(ValueError):
        fhir_bundle_to_internal({"resourceType": "Bundle", "type": bundle_type, "entry": []})


@pytest.mark.parametrize(
    "arguments", [{"requested_code": "NRAF"}, {"requested_nhs_number": "9449306753"}]
)
@pytest.mark.parametrize("bundle_type", [None, "collection", "transaction"])
def test_reply_to_a_search_must_be_a_searchset(bundle, bundle_type, arguments):
    bundle["type"] = bundle_type
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, **arguments)


def _outcome(*severities):
    issues = [{"severity": s, "code": "timeout"} for s in severities]
    outcome = {"resourceType": "OperationOutcome", "issue": issues}
    return {"search": {"mode": "outcome"}, "resource": outcome}


@pytest.mark.parametrize("severities", [["error"], ["fatal"], ["information", "error"], []])
@pytest.mark.parametrize("entries", [[], [_indicator()]])
def test_search_that_reports_an_error_is_refused(entries, severities):
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset([*entries, _outcome(*severities)]))


def test_search_that_reports_only_information_converts():
    bundle = _searchset([_indicator(), _outcome("information", "warning")])
    assert fhir_bundle_to_internal(bundle)["flag"]["present"] is True


# --- a flag category that is not exactly NRAF ---------------------------------


def _set_flag_category(bundle, part, code):
    """Give one part another flag category, and stop the indicator from naming its parts."""
    system = {"adjustment": ADJUSTMENT_CATEGORY_SYSTEM, "impairment": CONDITION_CODE_SYSTEM}[part]
    changed = 0
    for entry in bundle["entry"]:
        resource = entry["resource"]
        if resource["code"]["coding"][0]["system"] == PATIENT_FLAG_CATEGORY_SYSTEM:
            resource["extension"] = []
        elif system in json.dumps(resource):
            for coding in [c for category in resource["category"] for c in category["coding"]]:
                if coding["system"] == PATIENT_FLAG_CATEGORY_SYSTEM:
                    coding["code"] = code
                    changed += 1
    assert changed == 1


@pytest.mark.parametrize("part", ["adjustment", "impairment"])
@pytest.mark.parametrize("code", ["nraf", "NRAF ", "N RAF", "RAF", "FGM", "NEW"])
def test_part_of_another_flag_in_a_search_for_nraf_is_refused(bundle, part, code):
    # The service returns nothing else for that search, so dropping the part would hide it.
    _set_flag_category(bundle, part, code)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, requested_code="NRAF")
    # The self link says that the search was for NRAF, so the caller need not.
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle)


def test_parts_without_flag_detail_convert_in_a_search_for_nraf(bundle):
    _set_flag_category(bundle, "adjustment", "NRAF")
    out = fhir_bundle_to_internal(bundle, requested_code="NRAF")
    assert [len(out[k]) for k in ("adjustments", "impairments", "conditions")] == [1, 1, 1]


@pytest.mark.parametrize("code", ["nraf", " NRAF", "RAF"])
def test_damaged_indicator_in_a_search_for_nraf_never_reads_as_not_present(code):
    damaged = _flag(PATIENT_FLAG_CATEGORY_SYSTEM, code, fid="nraf")
    bundle = _searchset([damaged], _NRAF_SEARCH, total=1)
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(bundle, requested_code="NRAF")


@pytest.mark.parametrize("code", ["nraf", "Nraf", "NRAF "])
def test_category_that_resembles_nraf_is_refused_in_an_unfiltered_read(code):
    damaged = _flag(PATIENT_FLAG_CATEGORY_SYSTEM, code, fid="nraf")
    with pytest.raises(ValueError):
        fhir_bundle_to_internal(_searchset([damaged], _UNFILTERED, total=1))
