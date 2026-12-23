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
* A *Condition* is a ``Condition`` resource with a SNOMED code.
* An *Impairment* is a ``Condition`` resource coded against ``RA-ConditionCode``.

Conditions/impairments may carry free-text ``note[]`` entries. Every resource
carries a ``contained`` ``Provenance`` recording who asserted it, on behalf of
which organisation, and when.

An unfiltered ``GET /PatientFlag`` (no ``code``) can return several flag types in
one bundle (e.g. NRAF and FGM). This converter only emits the NRAF flag's parts
and skips resources belonging to other flag types, so an FGM/CP-IS resource is
never misclassified as a reasonable adjustment.

This module is deliberately tolerant of partial data so the POC degrades
gracefully against evolving sandbox payloads.
"""

from __future__ import annotations

from collections.abc import Collection
from urllib.parse import parse_qs, urlsplit

from .codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    CONDITION_CODE_SYSTEM,
    FLAG_DETAIL_URL,
    FLAG_NOTES_URL,
    NRAF_CODE,
    PATIENT_FLAG_CATEGORY_SYSTEM,
    SNOMED_SYSTEMS,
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


class UnsupportedFlagTypeError(ValueError):
    """The Bundle is about another flag type, so it cannot say whether NRAF is present."""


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


def _category_code(resource: FHIRResource, system: str) -> FHIRResource | None:
    """Find a category coding on a resource matching the given system."""
    for category in resource.get("category", []) or []:
        coding = _first_coding(category, system)
        if coding:
            return coding
    return None


def _belongs_to_other_flag(resource: FHIRResource) -> bool:
    """True if the resource is tagged with a PatientFlagCategory other than NRAF.

    Used to skip FGM/CP-IS resources that appear alongside NRAF in an unfiltered
    ``GET /PatientFlag`` response.
    """
    coding = _category_code(resource, PATIENT_FLAG_CATEGORY_SYSTEM) or _first_coding(
        resource.get("code"), PATIENT_FLAG_CATEGORY_SYSTEM
    )
    return coding is not None and coding.get("code") != NRAF_CODE


def _flag_detail_refs(flag: FHIRResource) -> dict[str, str | None]:
    """Return {resource_id: type} from a Flag's flag-detail extensions."""
    refs: dict[str, str | None] = {}
    for ext in flag.get("extension", []) or []:
        if ext.get("url") != FLAG_DETAIL_URL:
            continue
        value_ref = ext.get("valueReference") or {}
        rid = _strip_reference(value_ref.get("reference", ""))
        if rid:
            refs[rid] = value_ref.get("type")
    return refs


def _covers_nraf(bundle: FHIRResource) -> bool:
    """True if a Bundle without an NRAF indicator shows that the patient has none.

    A search for another flag type (e.g. ``code=FGM``) says nothing about NRAF. The
    ``self`` link records what the search asked for. Without that link, resources
    for another flag type mean the Bundle cannot be trusted to cover NRAF.
    """
    for link in bundle.get("link", []) or []:
        if link.get("relation") == "self" and link.get("url"):
            codes = parse_qs(urlsplit(link["url"]).query).get("code")
            return codes is None or NRAF_CODE in codes
    return not any(
        _belongs_to_other_flag(entry.get("resource") or {})
        for entry in bundle.get("entry", []) or []
    )


def _find_indicator_flag(bundle: FHIRResource) -> FHIRResource | None:
    """The indicator is the NRAF-coded Flag (preferring one with flag-detail refs)."""
    candidate = None
    for entry in bundle.get("entry", []) or []:
        resource = entry.get("resource") or {}
        if resource.get("resourceType") != "Flag":
            continue
        code_coding = _first_coding(resource.get("code"), PATIENT_FLAG_CATEGORY_SYSTEM)
        if not (code_coding and code_coding.get("code") == NRAF_CODE):
            continue
        if _flag_detail_refs(resource):
            return resource
        candidate = candidate or resource
    return candidate


def _extension_notes(resource: FHIRResource) -> list[Note]:
    """Notes carried on a Flag via the Extension-FlagNotes annotation."""
    notes: list[Note] = []
    for ext in resource.get("extension", []) or []:
        if ext.get("url") != FLAG_NOTES_URL:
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
    category = _category_code(resource, ADJUSTMENT_CATEGORY_SYSTEM)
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


def _convert_impairment(resource: FHIRResource) -> SupportingResource:
    return {
        "id": resource.get("id"),
        "code": _code(resource, {CONDITION_CODE_SYSTEM}),
        "notes": _resource_notes(resource),
        "provenance": _extract_provenance(resource),
    }


def _subject_nhs_number(resource: FHIRResource) -> str | None:
    reference = (resource.get("subject") or {}).get("reference", "")
    return _strip_reference(reference) or None


def fhir_bundle_to_internal(bundle: FHIRResource) -> InternalRecord:
    """Convert an NRAF Patient Flags FHIR Bundle into the internal representation.

    Returns the patient's NHS number, a flag summary, and the typed lists of
    adjustments, impairments and underlying conditions. If no NRAF flag is
    present the result reports ``flag.present == False`` with empty lists, which
    is the meaningful "no reasonable adjustment recorded" signal for downstream
    systems.

    :raises ValueError: if the input is not a FHIR Bundle.
    :raises UnsupportedFlagTypeError: if the Bundle is about another flag type, so
        it cannot say whether the patient has an NRAF flag.
    """
    if not bundle or bundle.get("resourceType") != "Bundle":
        raise ValueError("Expected a FHIR Bundle resource")

    indicator = _find_indicator_flag(bundle)
    if indicator is None and not _covers_nraf(bundle):
        raise UnsupportedFlagTypeError(
            "The Bundle is about another flag type; this converter reads NRAF only"
        )

    nhs_number: str | None = _subject_nhs_number(indicator) if indicator else None

    adjustments: list[Adjustment] = []
    impairments: list[SupportingResource] = []
    conditions: list[SupportingResource] = []

    # Classify structurally (resource type + code system), which is stable across
    # both the live sandbox response and the OAS example. Resources belonging to a
    # different flag type (FGM/CP-IS) are skipped so they are never surfaced as
    # reasonable adjustments.
    for entry in bundle.get("entry", []) or []:
        resource = entry.get("resource") or {}
        if resource is indicator or _belongs_to_other_flag(resource):
            continue
        if nhs_number is None:
            nhs_number = _subject_nhs_number(resource)

        resource_type = resource.get("resourceType")
        if resource_type == "Flag":
            # Only a genuine adjustment Flag carries an RA-AdjustmentCategory.
            if _category_code(resource, ADJUSTMENT_CATEGORY_SYSTEM):
                adjustments.append(_convert_adjustment(resource))
        elif resource_type == "Condition":
            if _first_coding(resource.get("code"), CONDITION_CODE_SYSTEM):
                impairments.append(_convert_impairment(resource))
            else:
                conditions.append(_convert_condition(resource))

    if indicator is not None:
        code_coding = _first_coding(indicator.get("code"), PATIENT_FLAG_CATEGORY_SYSTEM)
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
