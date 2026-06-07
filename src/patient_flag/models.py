"""Typed shapes for the internal representation the converter produces/consumes.

These ``TypedDict``s document the contract between this service and the internal
systems that consume reasonable-adjustment data — the contract a production
implementation would share. They are intentionally permissive (``total=False``)
because, on the write path, everything except ``nhsNumber`` is optional.
"""

from __future__ import annotations

from typing import Any

# Use typing_extensions.TypedDict: pydantic/FastAPI (which introspects these as
# response models) requires it on Python < 3.12. typing_extensions ships with
# FastAPI's dependency tree and is declared explicitly in pyproject.
from typing_extensions import TypedDict

# A FHIR resource / Bundle / OperationOutcome as parsed JSON. Kept as a plain
# mapping alias: FHIR's full shape is too large to model usefully here, and the
# converters access it defensively.
FHIRResource = dict[str, Any]


class Coding(TypedDict, total=False):
    system: str | None
    code: str | None
    display: str | None


class Note(TypedDict, total=False):
    text: str | None
    author: str | None


class Provenance(TypedDict, total=False):
    recorded: str | None
    recordedBy: str | None
    organisation: str | None
    activity: str | None


class Adjustment(TypedDict, total=False):
    id: str | None
    status: str | None
    categoryCode: str | None
    categoryDisplay: str | None
    code: Coding | None
    notes: list[Note]
    provenance: Provenance | None


class SupportingResource(TypedDict, total=False):
    """An impairment or underlying condition (both are FHIR ``Condition``s)."""

    id: str | None
    code: Coding | None
    notes: list[Note]
    provenance: Provenance | None


class FlagSummary(TypedDict, total=False):
    present: bool
    flagId: str | None
    status: str | None
    category: str | None
    categoryDisplay: str | None
    lastUpdated: str | None
    notes: list[Note]
    provenance: Provenance | None


class InternalRecord(TypedDict, total=False):
    """The internal representation of a patient's reasonable-adjustment record."""

    nhsNumber: str | None
    flag: FlagSummary
    adjustments: list[Adjustment]
    impairments: list[SupportingResource]
    conditions: list[SupportingResource]
    # Optional record-level default provenance applied to parts on write.
    provenance: Provenance | None
