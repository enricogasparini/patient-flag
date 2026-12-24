"""NHS England Patient Flags (NRAF) code systems, profiles and constants.

Single source of truth shared by the read and write converters, so the two
directions cannot drift and there is no read<->write import coupling.
"""

from __future__ import annotations

# SNOMED CT. The canonical HL7 FHIR system URI is the http form; NHS England's
# Patient Flags API emits and accepts the https form. We match both on read.
SNOMED_SYSTEM = "https://snomed.info/sct"
SNOMED_SYSTEM_CANONICAL = "http://snomed.info/sct"
SNOMED_SYSTEMS = frozenset({SNOMED_SYSTEM, SNOMED_SYSTEM_CANONICAL})

# NHS England code systems.
PATIENT_FLAG_CATEGORY_SYSTEM = "https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory"
ADJUSTMENT_CATEGORY_SYSTEM = "https://fhir.nhs.uk/England/CodeSystem/RA-AdjustmentCategory"
CONDITION_CODE_SYSTEM = "https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode"


def resembles_impairment_system(system: object) -> bool:
    """True if a system is some form of ``RA-ConditionCode``, exact or not."""
    return "ra-conditioncode" in str(system).lower()


def both_schemes(uri: str) -> frozenset[str]:
    """Return the http and https forms of an address, which mean the same thing on read."""
    rest = uri.split("://", 1)[1]
    return frozenset({f"http://{rest}", f"https://{rest}"})


# Standard HL7 systems.
DATA_OPERATION_SYSTEM = "http://terminology.hl7.org/CodeSystem/v3-DataOperation"
CONDITION_CLINICAL_SYSTEM = "http://terminology.hl7.org/CodeSystem/condition-clinical"

# Extensions.
FLAG_DETAIL_URL = "http://hl7.org/fhir/StructureDefinition/flag-detail"
FLAG_NOTES_URL = "https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes"

# England StructureDefinition profiles each written resource declares.
PROFILE_PATIENT_FLAG = "https://fhir.nhs.uk/England/StructureDefinition/England-PatientFlag"
PROFILE_ADJUSTMENT = (
    "https://fhir.nhs.uk/England/StructureDefinition/England-Flag-PatientFlag-Adjustment"
)
PROFILE_CONDITION = "https://fhir.nhs.uk/England/StructureDefinition/England-Condition-Flag"

# Patient Demographics Service patient reference base.
PDS_PATIENT_BASE = "https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient/"

# Patient Flag category code. NRAF = Reasonable Adjustment, the only category this
# converter reads or writes.
NRAF_CODE = "NRAF"


def resembles_nraf(code: object) -> bool:
    """True if a flag category code is ``NRAF`` apart from case and spaces."""
    return "".join(str(code).split()).upper() == NRAF_CODE
