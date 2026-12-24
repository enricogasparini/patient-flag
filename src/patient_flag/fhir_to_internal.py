"""Convert an NHS England Patient Flags Service (NRAF) FHIR R4 Bundle into the
internal representation.

The Reasonable Adjustment Flag is returned as a FHIR ``searchset`` Bundle made
up of several resource types:

* A top-level ``Flag`` (code ``NRAF``) acts as the *indicator*. It may carry
  ``flag-detail`` extensions enumerating its parts and an ``Extension-FlagNotes``
  annotation with free-text flag notes.
* An *Adjustment* is itself a ``Flag`` resource carrying an
  ``RA-AdjustmentCategory`` category plus a SNOMED code (and may carry its own
  ``Extension-FlagNotes``).
* An underlying *Condition* is a ``Condition`` resource, normally with a SNOMED code. The
  API does not check that code, so any other code system is accepted too.
* An *Impairment* is a ``Condition`` resource coded against ``RA-ConditionCode``.

Conditions/impairments may carry free-text ``note[]`` entries. Every resource
carries a ``contained`` ``Provenance`` recording who asserted it, on behalf of
which organisation, and when.

An unfiltered ``GET /PatientFlag`` (no ``code``) can return several flag types in
one bundle (e.g. NRAF and FGM). This converter only emits the NRAF flag's parts
and skips resources belonging to other flag types, so an FGM/CP-IS resource is
never misclassified as a reasonable adjustment.

A record that looks complete but is not can hide an adjustment that a patient needs.
So the converter refuses a Bundle that is incomplete, that it cannot read in full, or
that is about another patient. It tolerates missing optional elements only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable
from urllib.parse import parse_qs, urlsplit

from .codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    CONDITION_CODE_SYSTEM,
    FLAG_DETAIL_URL,
    FLAG_NOTES_URL,
    NRAF_CODE,
    PATIENT_FLAG_CATEGORY_SYSTEM,
    SNOMED_SYSTEMS,
    both_schemes,
    resembles_impairment_system,
    resembles_nraf,
)
from .models import (
    Adjustment,
    Coding,
    FHIRResource,
    FlagSummary,
    InternalRecord,
    Note,
    Provenance,
    SupportingResource,
)

# Any other form of these addresses is not recognised, so its resource is refused.
_CATEGORY_SYSTEMS = both_schemes(PATIENT_FLAG_CATEGORY_SYSTEM)
_ADJUSTMENT_SYSTEMS = both_schemes(ADJUSTMENT_CATEGORY_SYSTEM)
_IMPAIRMENT_SYSTEMS = both_schemes(CONDITION_CODE_SYSTEM)
_FLAG_DETAIL_URLS = both_schemes(FLAG_DETAIL_URL)
_FLAG_NOTES_URLS = both_schemes(FLAG_NOTES_URL)

# A bare NHS number, "Patient/<number>" or the full address of a patient. A version can follow.
_PATIENT_REFERENCE_RE = re.compile(
    r"(?:(?:https?://(?:(?!Patient/)[^/?#\s]+/)+)?Patient/)?"
    r"([0-9]{10})(?:/_history/[A-Za-z0-9.-]+)?/?"
)

_LOOSE_NUMBER_RE = re.compile(r"(?<![0-9A-Za-z])[0-9]{10}(?![0-9A-Za-z])")


class UnsupportedFlagTypeError(ValueError):
    """The Bundle is about another flag type, so it cannot say whether NRAF is present."""


class PatientMismatchError(ValueError):
    """The Bundle is about another patient, or about more than one."""


def _strip_reference(reference: str) -> str:
    """Reduce a FHIR reference to its bare resource id.

    Handles ``urn:uuid:<id>``, ``ResourceType/<id>`` and bare ``<id>`` forms.
    """
    if not reference:
        return ""
    ref = reference
    if ref.startswith("urn:uuid:"):
        ref = ref[len("urn:uuid:") :]
    # ResourceType/id -> id (last path segment)
    return ref.rsplit("/", 1)[-1]


def _patient_number(reference: str) -> str | None:
    """Return the NHS number in a reference to a patient, or None for any other text.

    The whole reference must have a known form, because a number at its end can
    belong to something else. A query string is ignored.
    """
    match = _PATIENT_REFERENCE_RE.fullmatch(reference.split("?", 1)[0])
    return match.group(1) if match else None


def _first_coding(
    codeable: FHIRResource | None,
    systems: str | Collection[str] | None = None,
) -> FHIRResource | None:
    """Return the first coding in a CodeableConcept, optionally matching a system.

    ``systems`` may be a single system URI or a collection of acceptable URIs
    (e.g. the http/https SNOMED variants).
    """
    if not codeable:
        return None
    accepted = {systems} if isinstance(systems, str) else systems
    for coding in codeable.get("coding", []) or []:
        if accepted is None or coding.get("system") in accepted:
            return coding
    return None


def _coding_to_internal(coding: FHIRResource | None) -> Coding | None:
    if not coding:
        return None
    return {
        "system": coding.get("system"),
        "code": coding.get("code"),
        "display": coding.get("display"),
    }


def _code(resource: FHIRResource, preferred: Collection[str]) -> Coding | None:
    """Convert a resource's ``code``, preferring a coding from ``preferred`` systems."""
    code = resource.get("code")
    return _coding_to_internal(_first_coding(code, preferred)) or _coding_to_internal(
        _first_coding(code)
    )


def _extract_provenance(resource: FHIRResource) -> Provenance | None:
    """Pull the contained Provenance into an internal record."""
    for contained in resource.get("contained", []) or []:
        if contained.get("resourceType") != "Provenance":
            continue
        agent = (contained.get("agent") or [{}])[0]
        activity_coding = _first_coding(contained.get("activity"))
        return {
            "recorded": contained.get("recorded"),
            "recordedBy": (agent.get("who") or {}).get("display"),
            "organisation": (agent.get("onBehalfOf") or {}).get("display"),
            "activity": activity_coding.get("code") if activity_coding else None,
        }
    return None


def _category_code(resource: FHIRResource, systems: Collection[str]) -> FHIRResource | None:
    """Find a category coding on a resource from the given systems."""
    for category in resource.get("category", []) or []:
        coding = _first_coding(category, systems)
        if coding:
            return coding
    return None


def _flag_types(codeables: Collection[FHIRResource | None]) -> set[str]:
    """Return the PatientFlagCategory codes, such as NRAF, in some CodeableConcepts."""
    return {
        coding["code"]
        for codeable in codeables
        for coding in (codeable or {}).get("coding") or []
        if coding.get("system") in _CATEGORY_SYSTEMS and coding.get("code")
    }


def _is_indicator(resource: FHIRResource) -> bool:
    return resource["resourceType"] == "Flag" and NRAF_CODE in _flag_types([resource.get("code")])


def _belongs_to_other_flag(resource: FHIRResource) -> bool:
    """True if the resource is tagged with a PatientFlagCategory other than NRAF.

    Used to skip FGM/CP-IS resources that appear alongside NRAF in an unfiltered
    ``GET /PatientFlag`` response. The ``code`` of an indicator decides, and then
    the ``category``.

    :raises ValueError: if the code only resembles NRAF, because the resource could
        belong to that flag.
    """
    types = _flag_types([resource.get("code")]) or _flag_types(resource.get("category") or [])
    if not types or NRAF_CODE in types:
        return False
    if any(resembles_nraf(code) for code in types):
        raise ValueError("Bundle has a resource with a damaged flag category")
    return True


def _flag_detail_refs(flag: FHIRResource) -> dict[str, str | None]:
    """Return {resource_id: type} from a Flag's flag-detail extensions.

    :raises ValueError: if an extension does not name its part.
    """
    refs: dict[str, str | None] = {}
    for ext in flag.get("extension", []) or []:
        if ext.get("url") not in _FLAG_DETAIL_URLS:
            continue
        value_ref = ext.get("valueReference") or {}
        rid = _strip_reference(value_ref.get("reference", ""))
        if not rid:
            raise ValueError("flag-detail does not name a part")
        refs[rid] = value_ref.get("type")
    return refs


def _query(link: FHIRResource) -> dict[str, list[str]]:
    """Return the query parameters of a link, with lower-case names."""
    query = parse_qs(urlsplit(link["url"]).query, keep_blank_values=True)
    return {k.lower(): v for k, v in query.items()}


def _self_link_covers_nraf(link: FHIRResource) -> bool:
    """True if a ``self`` link shows an NRAF search or an unfiltered one.

    :raises ValueError: if the link does not show what the search asked for.
    """
    query = _query(link)
    if set(query.get("code", [NRAF_CODE])) != {NRAF_CODE}:
        return False
    if not urlsplit(link["url"]).path.endswith("/PatientFlag") or "patient" not in query:
        raise ValueError("self link is not a PatientFlag search")
    return True


def _read_entries(bundle: FHIRResource) -> list[FHIRResource]:
    """Return the entries of a Bundle that holds the whole result.

    :raises ValueError: if part of the result is missing, or an entry is unreadable.
    """
    entries = bundle.get("entry")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError("Bundle entry is not a list")
    total = bundle.get("total")
    if total is not None and (type(total) is not int or total < 0):
        raise ValueError("Bundle total is not a count")
    if any(link.get("relation") == "next" for link in _links(bundle)):
        raise ValueError("Bundle is one page of a longer result")
    for entry in entries:
        resource_type = entry["resource"]["resourceType"]
        if not isinstance(resource_type, str) or not resource_type:
            raise ValueError("Bundle has an unreadable resource")
        if resource_type == "OperationOutcome":
            _check_outcome(entry["resource"])
    # A repeated entry, or a message from the server, cannot stand in for a missing part.
    results = _without_repeats(
        entry["resource"]
        for entry in entries
        if entry["resource"]["resourceType"] != "OperationOutcome"
    )
    if (total or 0) > len(results):
        raise ValueError("Bundle has fewer entries than its total")
    return entries


def _links(bundle: FHIRResource) -> list[FHIRResource]:
    links = bundle.get("link")
    if links is not None and not isinstance(links, list):
        raise ValueError("Bundle link is not a list")
    return links or []


def _check_outcome(outcome: FHIRResource) -> None:
    """Refuse a search result in which the server reports a problem with the search."""
    severities = {issue["severity"] for issue in outcome.get("issue") or []}
    if not severities or not severities <= {"information", "warning"}:
        raise ValueError("The search reported an error")


def _check_patient(
    resources: list[FHIRResource], self_links: list[FHIRResource], requested: str | None
) -> None:
    """Check that everything in a Bundle is about one patient, the one requested.

    :raises PatientMismatchError: if anything is about someone else.
    :raises ValueError: if part of an NRAF flag does not say whom it is about.
    """
    found: set[str | None] = {requested} if requested is not None else set()
    for link in self_links:
        found |= {_patient_number(value) for value in _query(link)["patient"]}
    for resource in resources:
        reference = (resource.get("subject") or {}).get("reference") or ""
        if _is_part(resource) or _is_indicator(resource):
            if not reference:
                raise ValueError("Part of the flag does not name its patient")
            found.add(_patient_number(reference))
        else:
            # Another flag, or a resource that the converter ignores. Its reference can
            # have another form, so every number of the right length in it counts.
            number = _patient_number(reference)
            found.update([number] if number else _LOOSE_NUMBER_RE.findall(reference))
    if None in found:
        raise ValueError("Bundle has a patient reference in an unknown form")
    if len(found) > 1:
        raise PatientMismatchError("The Bundle is about another patient")


def _is_part(resource: FHIRResource) -> bool:
    """True for an adjustment, impairment or condition of the NRAF flag.

    :raises ValueError: if the resource could be part of the flag, or a damaged
        indicator, but the converter cannot tell what it is.
    """
    if _is_indicator(resource) or _belongs_to_other_flag(resource):
        return False
    resource_type = resource["resourceType"]
    if resource_type == "Condition":
        return True
    category = _category_code(resource, _ADJUSTMENT_SYSTEMS)
    if resource_type == "Flag" and category and category.get("code"):
        return True
    if resource_type == "Flag" or _category_code(resource, _CATEGORY_SYSTEMS):
        raise ValueError("Bundle has a resource that cannot be classified")
    return False


def _without_repeats(resources: Iterable[FHIRResource]) -> list[FHIRResource]:
    """Drop each resource that repeats an earlier one exactly, with the same id and content.

    Without an id, two indicators could be two flags, so both of them stay.
    """
    unique: dict[object, FHIRResource] = {}
    for position, resource in enumerate(resources):
        repeatable = resource.get("id") or not _is_indicator(resource)
        unique.setdefault(
            json.dumps(resource, sort_keys=True) if repeatable else position, resource
        )
    return list(unique.values())


def _check_named_parts(indicators: list[FHIRResource], entries: list[FHIRResource]) -> None:
    """Check that the Bundle holds every part that an indicator names."""
    named = {rid for indicator in indicators for rid in _flag_detail_refs(indicator)}
    held = {
        _strip_reference(name)
        for entry in entries
        if _is_part(entry["resource"])
        for name in (entry["resource"].get("id"), entry.get("fullUrl"))
        if name
    }
    if not named <= held:
        raise ValueError("Bundle leaves out a part that the indicator names")


def _extension_notes(resource: FHIRResource) -> list[Note]:
    """Notes carried on a Flag via the Extension-FlagNotes annotation."""
    notes: list[Note] = []
    for ext in resource.get("extension", []) or []:
        if ext.get("url") not in _FLAG_NOTES_URLS:
            continue
        annotation = ext.get("valueAnnotation") or {}
        notes.append({"text": annotation.get("text"), "author": annotation.get("authorString")})
    return notes


def _resource_notes(resource: FHIRResource) -> list[Note]:
    """Free-text notes carried on a Condition via the FHIR ``note[]`` element."""
    notes: list[Note] = []
    for note in resource.get("note", []) or []:
        notes.append({"text": note.get("text"), "author": note.get("authorString")})
    return notes


def _convert_adjustment(resource: FHIRResource) -> Adjustment:
    category = _category_code(resource, _ADJUSTMENT_SYSTEMS)
    return {
        "id": resource.get("id"),
        "status": resource.get("status"),
        "categoryCode": category.get("code") if category else None,
        "categoryDisplay": category.get("display") if category else None,
        "code": _code(resource, SNOMED_SYSTEMS),
        "notes": _extension_notes(resource),
        "provenance": _extract_provenance(resource),
    }


def _convert_condition(resource: FHIRResource) -> SupportingResource:
    return {
        "id": resource.get("id"),
        "code": _code(resource, SNOMED_SYSTEMS),
        "notes": _resource_notes(resource),
        "provenance": _extract_provenance(resource),
    }


def _is_impairment(resource: FHIRResource) -> bool:
    """True for an impairment, False for an underlying condition.

    :raises ValueError: if a code system only resembles the one for impairments.
    """
    code = resource.get("code")
    if _first_coding(code, _IMPAIRMENT_SYSTEMS):
        return True
    codings = (code or {}).get("coding") or []
    if any(resembles_impairment_system(coding.get("system")) for coding in codings):
        raise ValueError("Bundle has a Condition of an unknown kind")
    return False


def _convert_impairment(resource: FHIRResource) -> SupportingResource:
    return {
        "id": resource.get("id"),
        "code": _code(resource, _IMPAIRMENT_SYSTEMS),
        "notes": _resource_notes(resource),
        "provenance": _extract_provenance(resource),
    }


def _subject_nhs_number(resource: FHIRResource) -> str | None:
    reference = (resource.get("subject") or {}).get("reference", "")
    return _patient_number(reference)


def fhir_bundle_to_internal(
    bundle: FHIRResource,
    *,
    requested_code: str | None = None,
    requested_nhs_number: str | None = None,
) -> InternalRecord:
    """Convert an NRAF Patient Flags FHIR Bundle into the internal representation.

    Returns the patient's NHS number, a flag summary, and the typed lists of
    adjustments, impairments and underlying conditions. If no NRAF flag is
    present the result reports ``flag.present == False`` with empty lists, which
    is the meaningful "no reasonable adjustment recorded" signal for downstream
    systems.

    :param requested_code: the ``code`` the search asked for, if known. Pass it when
        you can: a Bundle alone does not always show what the search covered.
    :param requested_nhs_number: the patient that the search asked for, if known. Pass
        it when you can: without it, only a Bundle that disagrees with itself about
        the patient is refused.
    :raises ValueError: if the input is not a FHIR Bundle, is malformed or is incomplete.
    :raises PatientMismatchError: if any of the Bundle is about another patient.
    :raises UnsupportedFlagTypeError: if the Bundle is about another flag type, so
        it cannot say whether the patient has an NRAF flag.
    """
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise ValueError("Expected a FHIR Bundle resource")
    if requested_code is not None and requested_code != NRAF_CODE:
        raise UnsupportedFlagTypeError(
            "The search was for another flag type; this converter reads NRAF only"
        )
    try:
        return _convert_bundle(bundle, requested_code, requested_nhs_number)
    except (UnsupportedFlagTypeError, PatientMismatchError):
        raise
    except (AttributeError, LookupError, TypeError, ValueError):
        # Untrusted JSON of the wrong shape. Drop the original exception: its text
        # can repeat Bundle content, such as an NHS number in a link.
        raise ValueError("The FHIR Bundle is malformed") from None


def _convert_bundle(
    bundle: FHIRResource, requested_code: str | None, requested_nhs_number: str | None
) -> InternalRecord:
    entries = _read_entries(bundle)
    resources = _without_repeats(entry["resource"] for entry in entries)
    self_links = [link for link in _links(bundle) if link.get("relation") == "self"]
    if not all(_self_link_covers_nraf(link) for link in self_links):
        raise UnsupportedFlagTypeError(
            "The Bundle is about another flag type; this converter reads NRAF only"
        )

    indicators = [resource for resource in resources if _is_indicator(resource)]
    if len(indicators) > 1:
        # The service holds one flag of each type for a patient.
        raise ValueError("Bundle has more than one NRAF indicator")
    indicator = next(iter(indicators), None)
    is_search = requested_code is not None or requested_nhs_number is not None
    if bundle.get("type") != "searchset" and (
        # The Bundle that the write converter builds can be read back.
        is_search or indicator is None or bundle.get("type") != "transaction"
    ):
        raise ValueError("Bundle is not a search result")
    if indicator is None and not self_links and any(map(_belongs_to_other_flag, resources)):
        raise UnsupportedFlagTypeError(
            "The Bundle does not show whether the search covered NRAF; it has other flag types"
        )

    if indicator is None and (bundle.get("total") is None or not self_links):
        # "Not present" is a statement about a patient, so the reply must support it.
        raise ValueError("Bundle does not show whose flag the search looked for")

    _check_patient(resources, self_links, requested_nhs_number)
    nhs_number = _subject_nhs_number(indicator) if indicator else None

    # A search for NRAF returns nothing else, so another category is a damaged one.
    nraf_only = requested_code is not None or any("code" in _query(link) for link in self_links)
    if nraf_only and any(map(_belongs_to_other_flag, resources)):
        raise ValueError("A search for NRAF returned a resource of another flag type")

    # Without a code, the service returns indicators only, so parts can be missing.
    unfiltered = requested_code is None and any("code" not in _query(link) for link in self_links)
    if not unfiltered:
        _check_named_parts(indicators, entries)

    adjustments: list[Adjustment] = []
    impairments: list[SupportingResource] = []
    conditions: list[SupportingResource] = []

    # Classify structurally (resource type + code system), which is stable across
    # both the live sandbox response and the OAS example. Resources belonging to a
    # different flag type (FGM/CP-IS) are skipped so they are never surfaced as
    # reasonable adjustments.
    for resource in filter(_is_part, resources):
        if resource["resourceType"] == "Flag":
            adjustments.append(_convert_adjustment(resource))
        elif _is_impairment(resource):
            impairments.append(_convert_impairment(resource))
        else:
            conditions.append(_convert_condition(resource))

    if any(
        not (part["code"] or {}).get("code") for part in [*adjustments, *impairments, *conditions]
    ):
        raise ValueError("Bundle has a part without a code")

    # Exact repeats are gone by now. The example in version 4.1.43 of the specification gives
    # one placeholder id to parts of different kinds, so the check covers one kind at a time.
    for parts in (adjustments, impairments, conditions):
        ids = [part["id"] for part in parts if part["id"]]
        if len(ids) != len(set(ids)):
            raise ValueError("Bundle has two versions of one part")

    if indicator is None and (adjustments or impairments or conditions):
        # The patient has flag data, so "not present" would be wrong.
        raise ValueError("Bundle has parts of an NRAF flag but no indicator")

    if indicator is not None:
        code_coding = _first_coding(indicator.get("code"), _CATEGORY_SYSTEMS)
        flag: FlagSummary = {
            "present": True,
            "flagId": indicator.get("id"),
            "status": indicator.get("status"),
            "category": code_coding.get("code") if code_coding else None,
            "categoryDisplay": code_coding.get("display") if code_coding else None,
            "lastUpdated": (indicator.get("meta") or {}).get("lastUpdated"),
            "notes": _extension_notes(indicator),
            "provenance": _extract_provenance(indicator),
        }
    else:
        flag = {
            "present": False,
            "flagId": None,
            "status": None,
            "category": None,
            "categoryDisplay": None,
            "lastUpdated": None,
            "notes": [],
            "provenance": None,
        }

    return {
        "nhsNumber": nhs_number,
        "flag": flag,
        "adjustments": adjustments,
        "impairments": impairments,
        "conditions": conditions,
    }
