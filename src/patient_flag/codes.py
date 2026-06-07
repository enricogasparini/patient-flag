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

# Patient Flag category codes. NRAF = Reasonable Adjustment (the only category
# this converter maps); the others are recognised so non-NRAF indicators in an
# unfiltered ``GET /PatientFlag`` response are not misclassified.
NRAF_CODE = "NRAF"
FGM_CODE = "FGM"
CPIS_CODE = "CP-IS"
KNOWN_FLAG_CODES = frozenset({NRAF_CODE, FGM_CODE, CPIS_CODE})
