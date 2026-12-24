"""Build an NHS England Patient Flags (NRAF) FHIR R4 transaction Bundle from the
internal representation.

This is the write half of the converter: internal JSON -> FHIR. It is the inverse
of :func:`patient_flag.fhir_to_internal.fhir_bundle_to_internal`, and the two are
designed to round-trip: converting the Bundle produced here reproduces the
clinical content of the input.

The Bundle shape mirrors the official "Add RA Record" create example in the
Patient Flags OpenAPI spec: a ``transaction`` Bundle whose entries carry only the
``resource`` (no per-entry ``fullUrl``/``request`` scaffolding and no
``flag-detail`` cross-references — the server associates the resources within the
transaction). Adjustment free-text rides on an ``Extension-FlagNotes`` annotation;
condition/impairment free-text rides on the FHIR ``note[]`` element.

Scope note: the open-access sandbox is stateless and does not persist writes, so
this proves the create payload *shape* only. Submitting it for real requires the
authenticated INT/Production environments and the onboarding governance described
in docs/governance-and-onboarding.md; validate the generated Bundle against INT
before relying on it. This module is deliberately not wired to POST anything.

Internal input shape (all but ``nhsNumber`` optional; a part needs its ``code``,
and an adjustment its ``categoryCode``)::

    {
      "nhsNumber": "9449306753",
      "flag": {"notes": [{"text": "...", "author": "..."}]},
      "adjustments": [
        {"categoryCode": "001", "categoryDisplay": "Communication support",
         "code": {"system": "https://snomed.info/sct", "code": "520491000000109",
                  "display": "Preferred method of communication: written"},
         "notes": [{"text": "...", "author": "..."}]}
      ],
      "impairments": [
        {"code": {"system": ".../RA-ConditionCode", "code": "6", "display": "Memory"},
         "notes": [{"text": "...", "author": "..."}]}
      ],
      "conditions": [
        {"code": {"system": "https://snomed.info/sct", "code": "2395124124",
                  "display": "Some snomed condition"}}
      ],
      "provenance": {"recordedBy": "...", "organisation": "...", "recorded": "..."}
    }
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from .codes import (
    ADJUSTMENT_CATEGORY_SYSTEM,
    CONDITION_CLINICAL_SYSTEM,
    CONDITION_CODE_SYSTEM,
    DATA_OPERATION_SYSTEM,
    FLAG_NOTES_URL,
    NRAF_CODE,
    PATIENT_FLAG_CATEGORY_SYSTEM,
    PDS_PATIENT_BASE,
    PROFILE_ADJUSTMENT,
    PROFILE_CONDITION,
    PROFILE_PATIENT_FLAG,
    both_schemes,
    resembles_impairment_system,
)
from .models import FHIRResource, FlagSummary, InternalRecord, Note, Provenance
from .nhs import is_valid_nhs_number

_IMPAIRMENT_SYSTEMS = both_schemes(CONDITION_CODE_SYSTEM)


def _nraf_category() -> FHIRResource:
    return {
        "coding": [
            {
                "system": PATIENT_FLAG_CATEGORY_SYSTEM,
                "code": NRAF_CODE,
                "display": "National Reasonable Adjustments Flag",
            }
        ]
    }


def _contained_provenance(provenance: Provenance | None) -> list[FHIRResource]:
    """Build a contained Provenance, or [] when no provenance is supplied.

    Never fabricates an author: an absent recorder is left absent rather than
    invented, so downstream cannot mistake it for a real attribution.
    """
    if not provenance:
        return []
    agent: FHIRResource = {}
    if provenance.get("recordedBy"):
        agent["who"] = {"display": provenance["recordedBy"]}
    if provenance.get("organisation"):
        agent["onBehalfOf"] = {"display": provenance["organisation"]}
    # Honour a supplied activity code (so it survives the round trip); default to
    # CREATE, which is the only operation this create-payload builder targets.
    activity = (provenance.get("activity") or "CREATE").upper()
    prov: FHIRResource = {
        "resourceType": "Provenance",
        "target": [{"reference": "#"}],
        "activity": {
            "coding": [
                {"system": DATA_OPERATION_SYSTEM, "code": activity, "display": activity.lower()}
            ]
        },
    }
    if agent:
        prov["agent"] = [agent]
    # FHIR Provenance.recorded is mandatory and the Patient Flags API rejects a
    # contained Provenance without it (HTTP 400). When the caller does not supply
    # one, stamp the current instant: the assertion is being recorded now.
    prov["recorded"] = provenance.get("recorded") or datetime.now(timezone.utc).isoformat()
    return [prov]


def _coding(code: Mapping[str, Any] | None) -> FHIRResource:
    """Build the ``code`` of a part. A part without one says nothing, so it is refused."""
    if not code or not code.get("code"):
        raise ValueError("every adjustment, impairment and condition must have a 'code'")
    out = {k: v for k, v in code.items() if k in ("system", "code", "display") and v is not None}
    return {"coding": [out]}


def _note_elements(notes: list[Note] | None) -> list[FHIRResource]:
    """FHIR ``note[]`` elements (for Condition resources)."""
    elements: list[FHIRResource] = []
    for note in notes or []:
        text = note.get("text")
        if not text:
            continue
        annotation: FHIRResource = {"text": text}
        if note.get("author"):
            annotation["authorString"] = note["author"]
        elements.append(annotation)
    return elements


def _flag_notes_extensions(notes: list[Note] | None) -> list[FHIRResource]:
    """Extension-FlagNotes annotations (for Flag resources)."""
    extensions: list[FHIRResource] = []
    for note in notes or []:
        text = note.get("text")
        if not text:
            continue
        annotation: FHIRResource = {"text": text}
        if note.get("author"):
            annotation["authorString"] = note["author"]
        extensions.append({"url": FLAG_NOTES_URL, "valueAnnotation": annotation})
    return extensions


def _with_contained(resource: FHIRResource, provenance: Provenance | None) -> FHIRResource:
    contained = _contained_provenance(provenance)
    if contained:
        resource["contained"] = contained
    return resource


def _build_adjustment(
    adj: Mapping[str, Any], nhs_number: str, default_prov: Provenance | None
) -> FHIRResource:
    if not adj.get("categoryCode"):
        # Without it, nothing marks the Flag as an adjustment.
        raise ValueError("every adjustment must have a 'categoryCode'")
    cat: FHIRResource = {"system": ADJUSTMENT_CATEGORY_SYSTEM, "code": adj["categoryCode"]}
    if adj.get("categoryDisplay"):
        cat["display"] = adj["categoryDisplay"]
    resource: FHIRResource = {
        "resourceType": "Flag",
        "meta": {"profile": [PROFILE_ADJUSTMENT]},
        "status": adj.get("status") or "active",
        "category": [{"coding": [cat]}, _nraf_category()],
        "code": _coding(adj.get("code")),
        "subject": {"reference": f"{PDS_PATIENT_BASE}{nhs_number}"},
    }
    extensions = _flag_notes_extensions(adj.get("notes"))
    if extensions:
        resource["extension"] = extensions
    return _with_contained(resource, adj.get("provenance") or default_prov)


def _build_condition(
    item: Mapping[str, Any], nhs_number: str, default_prov: Provenance | None
) -> FHIRResource:
    code = _coding(item.get("code"))
    system = code["coding"][0].get("system")
    if resembles_impairment_system(system) and system not in _IMPAIRMENT_SYSTEMS:
        raise ValueError(f"a code system must be exactly {CONDITION_CODE_SYSTEM} for an impairment")
    resource: FHIRResource = {
        "resourceType": "Condition",
        "meta": {"profile": [PROFILE_CONDITION]},
        "clinicalStatus": {"coding": [{"system": CONDITION_CLINICAL_SYSTEM, "code": "active"}]},
        "category": [_nraf_category()],
        "code": code,
        "subject": {"reference": f"{PDS_PATIENT_BASE}{nhs_number}"},
    }
    notes = _note_elements(item.get("notes"))
    if notes:
        resource["note"] = notes
    return _with_contained(resource, item.get("provenance") or default_prov)


def internal_to_fhir_bundle(
    internal: InternalRecord, *, bundle_id: str | None = None
) -> FHIRResource:
    """Convert internal RA-flag JSON into a FHIR R4 transaction Bundle.

    :param internal: the internal input (see module docstring for the shape).
    :param bundle_id: fixed Bundle id (used for reproducible examples/tests);
        a UUID is generated when not supplied. The Patient Flags API requires a
        Bundle ``id`` on create (a missing id is rejected with HTTP 400
        ``INVALID_REQUEST_BODY``), so one is always emitted.
    :returns: a FHIR ``transaction`` Bundle.
    :raises ValueError: if the record has no valid NHS number, says anything but
        ``True`` for ``present``, or has a part without a code or an adjustment
        without a category.
    """
    nhs_number = internal.get("nhsNumber")
    if not isinstance(nhs_number, str) or not is_valid_nhs_number(nhs_number):
        raise ValueError("internal input must include a valid 10-digit 'nhsNumber'")

    default_prov = internal.get("provenance")
    flag: FlagSummary = internal.get("flag") or {}
    present = flag.get("present", True)
    if not isinstance(present, bool):
        raise ValueError("'present' must be true or false")
    if not present:
        # The Bundle always holds an NRAF Flag, so it would create one for this patient.
        raise ValueError(
            "the record says that the flag is not 'present', so there is none to write"
        )

    indicator: FHIRResource = {
        "resourceType": "Flag",
        "meta": {"profile": [PROFILE_PATIENT_FLAG]},
        "status": flag.get("status") or "active",
        "category": [_nraf_category()],
        "code": {
            "coding": [
                {
                    "system": PATIENT_FLAG_CATEGORY_SYSTEM,
                    "code": NRAF_CODE,
                    "display": "National Reasonable Adjustments Flag",
                }
            ]
        },
        "subject": {"reference": f"{PDS_PATIENT_BASE}{nhs_number}"},
    }
    flag_extensions = _flag_notes_extensions(flag.get("notes"))
    if flag_extensions:
        indicator["extension"] = flag_extensions
    indicator = _with_contained(indicator, flag.get("provenance") or default_prov)

    resources: list[FHIRResource] = [indicator]
    for adj in internal.get("adjustments", []):
        resources.append(_build_adjustment(adj, nhs_number, default_prov))
    for item in internal.get("impairments", []):
        resources.append(_build_condition(item, nhs_number, default_prov))
    for item in internal.get("conditions", []):
        resources.append(_build_condition(item, nhs_number, default_prov))

    bundle: FHIRResource = {
        "resourceType": "Bundle",
        # The Patient Flags API requires a Bundle id on create; always emit one.
        "id": bundle_id or str(uuid.uuid4()),
        "type": "transaction",
        "entry": [{"resource": r} for r in resources],
    }
    return bundle
