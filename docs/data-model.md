---
type: reference
audience: Developers using or extending the converter, to look up how each FHIR element maps to the internal JSON and back
---

# Reasonable Adjustment Flag: data model and converter mapping

This page covers the National Reasonable Adjustments Flag (NRAF) data model in the NHS England **Patient Flags Service - FHIR API** (FHIR R4, based on UK Core, the UK's shared FHIR profiles). It gives the exact mapping that this converter applies in both directions. Where the proof of concept (POC) does less than production needs, the text says so.

The facts come from the repository code, the [test fixtures](../tests/fixtures/) and the [OpenAPI specification](../reference/patient-flags-api-oas.json) (OAS). Points marked "seen live" come from calls to the open sandbox on 23 December 2026.

| Module | Holds |
|---|---|
| [`fhir_to_internal.py`](../src/patient_flag/fhir_to_internal.py) | FHIR Bundle to internal JSON (read) |
| [`internal_to_fhir.py`](../src/patient_flag/internal_to_fhir.py) | Internal JSON to a FHIR transaction Bundle (write) |
| [`codes.py`](../src/patient_flag/codes.py) | Shared constants: code systems, profiles and category codes |
| [`models.py`](../src/patient_flag/models.py) | The internal shapes |

## Contents

- [The flag as four parts](#the-flag-as-four-parts)
- [Structural identification](#structural-identification)
- [Code systems and England profiles](#code-systems-and-england-profiles)
- [Free text: extensions, FlagNotes and note\[\]](#free-text-extensions-flagnotes-and-note)
- [Contained Provenance](#contained-provenance)
- [Well-known SNOMED codes](#well-known-snomed-codes)
- [The internal JSON schema, field by field](#the-internal-json-schema-field-by-field)
- [Read: classification rules](#read-classification-rules)
- [Write: the create-payload shape](#write-the-create-payload-shape)
- [Round-trip guarantee and its limits](#round-trip-guarantee-and-its-limits)

## The flag as four parts

`GET /PatientFlag` returns a patient's reasonable-adjustment record as a FHIR `searchset` Bundle. The record is a small graph of `Flag` and `Condition` resources, which divide into these logical parts:

| Part | FHIR resource type | Cardinality | Purpose |
|---|---|---|---|
| **Indicator Flag** | `Flag` | Exactly one | The NRAF flag itself. It asserts that the patient requires reasonable adjustments. It has `flag-detail` cross-references to its parts and, optionally, free-text flag notes |
| **Adjustment Flag** | `Flag` | Zero or more | A specific adjustment to make, with an `RA-AdjustmentCategory` category, a SNOMED CT (clinical terms) code and an optional supporting comment |
| **Impairment Condition** | `Condition` | Zero or more | An impairment, coded against `RA-ConditionCode`. Optional, because a patient may choose "prefer not to say" |
| **Underlying Condition** | `Condition` | Zero or more | An underlying clinical condition, coded with SNOMED CT |

Resource type alone cannot tell the parts apart, because the indicator and the adjustment are both `Flag` resources, and the other two are both `Condition` resources. The converter also needs the code system and category.

## Structural identification

The converter identifies each part by resource type, code system and category, and never by position or id. This works for both the [live sandbox response](../tests/fixtures/nraf_bundle.json) and an [OAS example](../tests/fixtures/oas_nraf_example.json) from version 4.1.43, which order their entries differently.

| Part | Resource type | Distinguishing signal | Read helper |
|---|---|---|---|
| Indicator Flag | `Flag` | `code.coding[]` has a `PatientFlagCategory` coding with `code = NRAF` | `_is_indicator` |
| Adjustment Flag | `Flag` | `category[]` has an `RA-AdjustmentCategory` coding | `_category_code(resource, ADJUSTMENT_CATEGORY_SYSTEM)` |
| Impairment Condition | `Condition` | `code.coding[]` has an `RA-ConditionCode` coding | `_first_coding(resource.code, CONDITION_CODE_SYSTEM)` |
| Underlying Condition | `Condition` | No coding that is, or resembles, `RA-ConditionCode` | None. It is what remains |

The indicator and the adjustment both have `NRAF` in their **`category`**. Only the indicator also has `NRAF` in its **`code`**, and only an adjustment has an `RA-AdjustmentCategory` coding.

## Code systems and England profiles

`codes.py` defines every system URI once.

### Code systems

| Constant | URI | Used by |
|---|---|---|
| `SNOMED_SYSTEM` | `https://snomed.info/sct` | Adjustment and underlying-condition codes |
| `SNOMED_SYSTEM_CANONICAL` | `http://snomed.info/sct` | The canonical HL7 form, which the read converter also accepts |
| `PATIENT_FLAG_CATEGORY_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory` | Flag category and code: `NRAF`, `FGM`, `CP-IS` |
| `ADJUSTMENT_CATEGORY_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/RA-AdjustmentCategory` | Adjustment category, such as `001` Communication support or `003` Requires specific contact method |
| `CONDITION_CODE_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode` | Impairment code, such as `6` Memory or `7` Mental health |
| `DATA_OPERATION_SYSTEM` | `http://terminology.hl7.org/CodeSystem/v3-DataOperation` | Provenance `activity` (`CREATE` by default) |
| `CONDITION_CLINICAL_SYSTEM` | `http://terminology.hl7.org/CodeSystem/condition-clinical` | Condition `clinicalStatus` (`active`) |

The SNOMED URI has two forms in use:

- **NHS England's API uses the `https` form.** Every OAS response example has it, although the `POST /Flag` request example has the canonical `http` form.
- **The read converter accepts both**, through the `SNOMED_SYSTEMS` constant.
- **The write converter does not normalise.** It writes whatever `system` the internal record supplies (see `_coding`). Callers should prefer the `https` form, to match the live API.

### England profiles

Each written resource declares its England R4 profile in `meta.profile[]`. All the URIs start with `https://fhir.nhs.uk/England/StructureDefinition/`.

| Constant | Profile | Applied to |
|---|---|---|
| `PROFILE_PATIENT_FLAG` | `England-PatientFlag` | Indicator Flag |
| `PROFILE_ADJUSTMENT` | `England-Flag-PatientFlag-Adjustment` | Adjustment Flag |
| `PROFILE_CONDITION` | `England-Condition-Flag` | Impairment and underlying-condition `Condition` |
| None | `England-Provenance-Flag` | The contained Provenance. The converter matches the example shape but does not declare this profile, which is a POC simplification |

## Free text: extensions, FlagNotes and note[]

Free text attaches **differently for each resource type**, and the converter follows this in both directions.

| Resource | Parts | Element | Holds |
|---|---|---|---|
| `Flag` | Indicator and adjustment | The **`Extension-FlagNotes`** extension (`https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes`) | `valueAnnotation`, with `text` and `authorString` |
| `Condition` | Impairment and underlying condition | The standard FHIR **`note[]`** element | `text` and `authorString` in each entry |

The indicator Flag also has one **`flag-detail`** extension (`http://hl7.org/fhir/StructureDefinition/flag-detail`) for each part. Its `valueReference` has a `reference` that points at the part, and a `type` of `Adjustment`, `Condition` or `Impairment`.

- **On read**, `_flag_detail_refs` parses the references in the forms `urn:uuid:<id>`, `ResourceType/<id>` and bare `<id>`. The converter uses them to check that [no part is missing](#malformed-bundles), and still classifies the parts by structure.
- **On write**, the converter does not emit `flag-detail`. The server associates the resources within the transaction, which matches the OAS create example.

```json
// Adjustment free text: Extension-FlagNotes on a Flag
"extension": [
  {
    "url": "https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes",
    "valueAnnotation": { "text": "A note about the adjustment", "authorString": "authorString" }
  }
]
```

```json
// Condition free text: FHIR note[]
"note": [
  { "text": "This is a note about the Underlying Condition", "authorString": "authorString" }
]
```

## Contained Provenance

Every part in the API has a **contained** `Provenance` that records who asserted it, for which organisation, and when. It sits inside the resource, and its `target` of `[{ "reference": "#" }]` points at that resource.

```json
"contained": [
  {
    "resourceType": "Provenance",
    "target": [{ "reference": "#" }],
    "recorded": "2024-01-01T11:00:00+00:00",
    "activity": {
      "coding": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-DataOperation", "code": "CREATE", "display": "create" }]
    },
    "agent": [
      { "who": { "display": "Dr. Someone" }, "onBehalfOf": { "display": "Some GP Surgery" } }
    ]
  }
]
```

On read, `_extract_provenance` flattens the first contained `Provenance`. On write, `_contained_provenance` rebuilds it.

| Internal field | FHIR source on read | When the record omits it on write |
|---|---|---|
| `recorded` | `recorded` | Set to the current UTC time, because the API rejects a `Provenance` without it |
| `recordedBy` | `agent[0].who.display` | Left out. The converter **never invents an author** |
| `organisation` | `agent[0].onBehalfOf.display` | Left out |
| `activity` | `code` of the first `activity` coding | Set to `CREATE`. The converter keeps a supplied code, and writes it in upper case |

If the record supplies no provenance at all, the converter writes no `contained` element. See [how the sandbox treats that Bundle](#what-the-sandbox-needs-beyond-the-converter).

## Well-known SNOMED codes

| Concept | Meaning | Who applies it |
|---|---|---|
| **`1326341000000105`** | "Impairment with substantial and long-term adverse effect on the ability to carry out normal day-to-day activities (Equality Act 2010)" | The indicator Flag **asserts this automatically**. It is the legal meaning of "this patient requires reasonable adjustments", so a calling system does not need to supply it |
| **`1108111000000107`** | "Requires reasonable adjustment for health and care access (Equality Act 2010)" | The **fallback adjustment code**, for when no more specific SNOMED code exists. The OAS reference data lists it under adjustment category `011` "Bespoke Reasonable adjustments" |

This converter adds neither concept. Its indicator Flag asserts NRAF through the `PatientFlagCategory` code only, and it copies adjustment codes from the internal record unchanged. The server or the source system must apply both codes, and a production version must honour that.

## The internal JSON schema, field by field

The internal JSON is the contract with the systems that consume reasonable-adjustment data. [`models.py`](../src/patient_flag/models.py) defines it as `TypedDict` classes. All use `total=False`, because the write converter needs only `nhsNumber`, a `code` for each part and a `categoryCode` for each adjustment.

### `InternalRecord` (top level)

| Field | Type | Read | Write | Notes |
|---|---|---|---|---|
| `nhsNumber` | `str \| null` | From the indicator's subject reference. `null` when there is no NRAF indicator | **Required** | The bare NHS number, taken from the PDS (Personal Demographics Service) patient reference |
| `flag` | `FlagSummary` | Always present | Optional | The indicator summary |
| `adjustments` | `Adjustment[]` | Always present, possibly empty | Optional | Adjustments |
| `impairments` | `SupportingResource[]` | Always present, possibly empty | Optional | Impairments |
| `conditions` | `SupportingResource[]` | Always present, possibly empty | Optional | Underlying conditions |
| `provenance` | `Provenance \| null` | Not emitted | Optional | The record-level **default**, for any part without its own |

### `FlagSummary`

On write, the converter uses `status`, `notes` and `provenance` from this object, and refuses a record in which `present` is anything but `true`.

| Field | Type | Meaning |
|---|---|---|
| `present` | `bool` | `true` when the Bundle has an NRAF indicator. `false` means "no reasonable adjustment recorded", and says nothing about [other flag types](#why-the-converter-skips-fgm-and-cp-is-resources). An inactive flag also gives `true`, so read `status` too |
| `flagId` | `str \| null` | The `id` of the indicator Flag |
| `status` | `str \| null` | FHIR Flag `status`, such as `active`. Defaults to `active` on write |
| `category` | `str \| null` | The flag category code, `NRAF` |
| `categoryDisplay` | `str \| null` | The display text of the category |
| `lastUpdated` | `str \| null` | From `meta.lastUpdated` |
| `notes` | `Note[]` | The indicator's `Extension-FlagNotes` |
| `provenance` | `Provenance \| null` | The indicator's contained Provenance |

### `Adjustment`

| Field | Type | Meaning |
|---|---|---|
| `id` | `str \| null` | Resource id (read only) |
| `status` | `str \| null` | Flag status. Defaults to `active` on write |
| `categoryCode` | `str \| null` | `RA-AdjustmentCategory` code, such as `001` |
| `categoryDisplay` | `str \| null` | The display text of the category |
| `code` | `Coding \| null` | The SNOMED adjustment code |
| `notes` | `Note[]` | `Extension-FlagNotes` free text |
| `provenance` | `Provenance \| null` | Provenance for this resource. On write it overrides the record default |

### `SupportingResource` (impairment or underlying condition)

| Field | Type | Meaning |
|---|---|---|
| `id` | `str \| null` | Resource id (read only) |
| `code` | `Coding \| null` | `RA-ConditionCode` for an impairment, or SNOMED for an underlying condition |
| `notes` | `Note[]` | FHIR `note[]` free text |
| `provenance` | `Provenance \| null` | As for an adjustment |

### `Coding`, `Note`, `Provenance`

```text
Coding      = { system: str|null, code: str|null, display: str|null }
Note        = { text: str|null, author: str|null }     // author maps to FHIR authorString
Provenance  = { recorded: str|null, recordedBy: str|null, organisation: str|null, activity: str|null }
```

For a complete read output, see [`output.internal.json`](../examples/fhir_to_internal/output.internal.json) in the worked examples.

## Read: classification rules

`fhir_bundle_to_internal` classifies each Bundle entry by **resource type and code system**, in this order:

1. **Validate the input.** Anything other than a complete `Bundle` raises `ValueError`. A `requested_code` other than `NRAF` always raises `UnsupportedFlagTypeError`.
2. **Find the indicator** with `_is_indicator`, and take the NHS number from its `subject` reference. A Bundle [about another flag type](#why-the-converter-skips-fgm-and-cp-is-resources) raises `UnsupportedFlagTypeError`, which is a kind of `ValueError`.
3. **Check the patient.** If the `self` link, a resource or `requested_nhs_number` names a different patient, raise `PatientMismatchError`, which is also a kind of `ValueError`.
4. **Skip** the indicator itself, and any entry that belongs to another flag (see below). If the search was for `NRAF`, raise `ValueError` for such an entry instead.
5. **Classify each remaining entry** with the table below. If the lists then hold anything but there is no NRAF indicator, raise `ValueError`.
6. **Build the flag summary.** With no NRAF indicator, `present` is `false`, `notes` is empty and the other fields are `null`.

| Resource | Condition | Result |
|---|---|---|
| `Flag` | Has an `RA-AdjustmentCategory` category with a code | Added to `adjustments` |
| `Flag` | Has no such category | `ValueError` |
| `Condition` | Has an `RA-ConditionCode` code, even with a SNOMED code too | Added to `impairments` |
| `Condition` | Has a code from SNOMED, another system or no named system | Added to `conditions`. The API does not check the codes of underlying conditions |
| `Condition` | Has a code system that resembles `RA-ConditionCode` but is not the same, such as one in capitals | `ValueError` |
| Any of these | Has no `code` or no patient | `ValueError` |
| `OperationOutcome` | Has an issue more serious than `warning`, or no issue | `ValueError` |
| Any other type | Has the `NRAF` category | `ValueError` |
| Any other type | Has no `NRAF` category | Ignored |

The converter tolerates missing optional elements, but raises `ValueError` for a [malformed Bundle](#malformed-bundles). It keeps only the fields in the internal schema, so it drops `clinicalStatus` on a `Condition`. A condition that is no longer active looks the same as an active one.

### Why the converter skips FGM and CP-IS resources

**An unfiltered read shows only whether the RA Flag exists.** The API returns indicators without their parts, so `flag.present` can be `true` while the adjustments, impairments and conditions are all empty. That does not mean that none are on record. Request `code=NRAF` to get them. Leave out `requested_code` when you convert an unfiltered read, because `NRAF` tells the converter to expect every part.

An unfiltered `GET /PatientFlag` (without `code`) can return several flag types in one Bundle, such as NRAF alongside Female Genital Mutilation (FGM) or Child Protection - Information Sharing (CP-IS). This converter maps **only** reasonable-adjustment data.

`_belongs_to_other_flag` returns `true` when the `PatientFlagCategory` coding on a resource is **anything other than `NRAF`**. It looks in `code` first, and then in `category`. An FGM or CP-IS resource can never appear as a reasonable adjustment, and neither can a category that NHS England adds later.

**In a search for `NRAF`, the converter refuses a resource of another category instead of skipping it.** The API returns only NRAF resources for that search, so another category, such as `RAF`, points to a damaged resource. Skipping it could hide an adjustment. The search was for `NRAF` if `requested_code` or the `self` link says so.

| Bundle | Result |
|---|---|
| NRAF and other flags, from an unfiltered search | The NRAF indicator, plus any adjustments, impairments and conditions in the Bundle that belong to it. The converter drops everything else |
| No NRAF indicator, from an unfiltered search or one with `code=NRAF` | `flag.present` is `false`, `nhsNumber` is `null` and the lists are empty. This tells downstream systems that no reasonable adjustment is on record. The Bundle must have a `total`, and a `self` link that names the patient |
| NRAF parts but no NRAF indicator | `ValueError`. The Bundle is **inconsistent**: the patient has reasonable-adjustment data, so "not present" would be wrong |
| Any Bundle from a search with another `code`, such as `FGM` | `UnsupportedFlagTypeError`, even when the Bundle is empty. The search did not ask about NRAF, so "not present" could be wrong |
| No NRAF indicator, and no `self` link | `UnsupportedFlagTypeError` if the Bundle has resources for another flag, because nothing shows what the search covered. Otherwise `ValueError` |

`_convert_bundle` makes this decision. It reads the `code` parameter from the URL in the Bundle's `self` link, which records the search.

The Bundle alone cannot always show what the search covered. Pass the code that you requested as `fhir_bundle_to_internal(bundle, requested_code=...)`, as the HTTP service and a live `ra-flag` lookup do. A caller who leaves it out can still get `flag.present: false` from an `FGM` or `CP-IS` search, if the link omits the code. The CLI cannot know which code a saved file came from, so `--from-file` has the same limit.

### Malformed Bundles

A Bundle that the converter cannot read raises `ValueError`, and never reads as "not present". The error message leaves out the content of the Bundle. A structure of the wrong type counts as malformed, such as text where a list belongs. The HTTP service also rejects a wrong type in the converted record. These count too, whether or not there is an NRAF indicator:

- a Bundle that is not a `searchset`. The one exception is a `transaction` with an indicator, as the write converter builds, when you pass neither `requested_code` nor `requested_nhs_number`

- a `self` link that is not a `PatientFlag` search with a `patient` parameter
- a `total` larger than the number of entries, or a `next` link, because part of the result is missing
- a `total` that is negative or not a whole number
- no NRAF indicator, and no `total` or no `self` link, because nothing then shows that the patient has no flag
- a part that the indicator's `flag-detail` names but the Bundle leaves out, except in an unfiltered read
- an entry that is empty, or has no usable `resourceType`
- a resource of another flag category in a search for `NRAF`
- a flag category that is `NRAF` except for case or spaces, such as `nraf`, in any search
- a `Flag` that is not an adjustment and does not belong to another flag, because it could be a damaged part
- an adjustment, impairment or condition without a `code`
- a `Condition` whose code system resembles `RA-ConditionCode` but is not the same, because it could be an impairment
- an NRAF resource that does not name its patient
- a patient reference that is not a bare NHS number, `Patient/<number>` or the full address of a patient
- two NRAF indicators, because the service holds one flag of each type for a patient
- two adjustments, two impairments or two conditions with the same id and different content, because one of them may be out of date
- a search in which the server reports an error
- parts of an NRAF flag without an indicator, because the patient then has reasonable-adjustment data

**An indicator without `flag-detail` proves nothing about its parts.** The converter then has only `total` and the `next` link to show that a part is missing. If they do not show it, the record looks complete.

The converter drops a resource that repeats another exactly, with the same id and content, so it appears once and counts once towards `total`. Without an id, identical indicators still count as separate flags.

It reads the `http` and `https` forms of an NHS England or SNOMED address as the same. A patient reference can end with a version (`/_history/<version>`) or a slash, and the converter ignores its query string.

The converter compares NHS numbers as text. Give `requested_nhs_number` as the 10 digits that you sent, without spaces.

## Write: the create-payload shape

`internal_to_fhir_bundle` produces a FHIR R4 **`transaction`** Bundle that mirrors the OAS example "Reasonable adjustments flag bundle (1 of each resource)". Each entry has only a `resource`, without `fullUrl` or `request`.

```json
{
  "resourceType": "Bundle",
  "id": "...",
  "type": "transaction",
  "entry": [
    { "resource": { "...indicator Flag..." } },
    { "resource": { "...adjustment Flag(s)..." } },
    { "resource": { "...impairment Condition(s)..." } },
    { "resource": { "...underlying Condition(s)..." } }
  ]
}
```

| Element | Indicator Flag | Adjustment Flag (`_build_adjustment`) | Impairment and underlying Condition (`_build_condition`) |
|---|---|---|---|
| `meta.profile` | `England-PatientFlag` | `England-Flag-PatientFlag-Adjustment` | `England-Condition-Flag` |
| Status | `status`, default `active` | `status`, default `active` | `clinicalStatus`, always `active` |
| `category` | `NRAF` | `RA-AdjustmentCategory` coding, then `NRAF` | `NRAF` |
| `code` | `NRAF` | The supplied coding | The supplied coding |
| Free text | `Extension-FlagNotes`, from `flag.notes` | `Extension-FlagNotes` | `note[]` |
| `subject` | The patient reference | The patient reference | The patient reference |
| `contained` | Provenance, if supplied | Provenance, if supplied | Provenance, if supplied |

These rules apply to the whole Bundle:

- **A record with `flag.present: false` raises `ValueError`**, because the Bundle would create an active flag for that patient. Any value other than `true` or `false` also raises it. Leave `present` out, or set it to `true`.
- **A part without a `code` raises `ValueError`.** FHIR does not allow an empty list of codings.
- **An adjustment without a `categoryCode` raises `ValueError`.**
- **An `nhsNumber` that is missing or not valid raises `ValueError`.** It must be 10 digits as text, with a correct check digit and no spaces. The patient reference is `https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient/<nhsNumber>` (`PDS_PATIENT_BASE`).
- **The Bundle always has an `id`**, because the API rejects one without it. Pass `bundle_id` for a fixed value, or the converter generates a UUID.
- **The `code.system` that the caller supplies** is the only difference between an impairment (`RA-ConditionCode`) and an underlying condition (SNOMED). The converter does not check that an item is in the right list. A system that resembles `RA-ConditionCode` but is not the same raises `ValueError`, because the read converter would refuse it.
- **Each part uses its own `provenance`** if it has one, then the record-level default, then none.
- **Notes without `text`** do not appear in the Bundle.

This is a sample adjustment entry:

```json
{
  "resourceType": "Flag",
  "meta": { "profile": ["https://fhir.nhs.uk/England/StructureDefinition/England-Flag-PatientFlag-Adjustment"] },
  "status": "active",
  "category": [
    { "coding": [{ "system": "https://fhir.nhs.uk/England/CodeSystem/RA-AdjustmentCategory", "code": "001", "display": "Communication support" }] },
    { "coding": [{ "system": "https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory", "code": "NRAF", "display": "National Reasonable Adjustments Flag" }] }
  ],
  "code": { "coding": [{ "system": "https://snomed.info/sct", "code": "520491000000109", "display": "Preferred method of communication: written" }] },
  "subject": { "reference": "https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient/9449306753" },
  "extension": [
    { "url": "https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes", "valueAnnotation": { "text": "...", "authorString": "..." } }
  ],
  "contained": [ { "resourceType": "Provenance", "target": [{ "reference": "#" }], "activity": { "coding": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-DataOperation", "code": "CREATE", "display": "create" }] }, "agent": [ { "who": { "display": "..." }, "onBehalfOf": { "display": "..." } } ], "recorded": "..." } ]
}
```

### What the sandbox needs beyond the converter

The OAS does not mark provenance as required, and the converter accepts a record without it. The sandbox needs it, and gave these results (seen live):

| Record | Sandbox response |
|---|---|
| Provenance with both `recordedBy` and `organisation` | `201` |
| No provenance | `400`, `contained - error: Field required` |
| Provenance without `organisation` | `400`, `onBehalfOf - error: Field required` |
| Provenance without `recordedBy` | `400`, `who - error: Field required` |

The package never sends the Bundle. The [live tests](../tests/test_sandbox_live.py) post one to the sandbox in CI and expect `201`. Validate the Bundle against INT (the integration test environment) before you rely on it, because [a sandbox result has limits](api-reference.md#sandbox-what-it-can-and-cannot-prove).

## Round-trip guarantee and its limits

The converters are inverses for the **clinical content** listed here, with the losses under [Limits](#limits). If you convert a read output to a Bundle and read it again, these survive:

- `nhsNumber`, and the presence, status and category of the NRAF indicator
- the `categoryCode`, `categoryDisplay`, SNOMED `code` and notes of each adjustment
- the `RA-ConditionCode` and notes of each impairment
- the SNOMED `code` and notes of each underlying condition
- provenance `recorded`, `recordedBy`, `organisation` and `activity`

### Limits

These limits affect **clinical content**. Only the first one raises an error:

| Item | Why |
|---|---|
| An adjustment without a `categoryCode` | Both converters refuse it, because nothing then marks the `Flag` as an adjustment |
| `clinicalStatus` on a `Condition` | The read converter drops it, and the write converter always writes `active`. A resolved condition that you read and write back becomes active |
| Extra codings on a resource | The read converter keeps one coding, from the preferred system if there is one |

The guarantee does not extend to byte-for-byte FHIR. By design, these do not survive either:

| Item | Why |
|---|---|
| Resource ids (`flagId`, and the `id` of each part) | Read-only outputs. The server allocates ids on create |
| `flag-detail` cross-references | The server restores the associations within the transaction |
| `meta.lastUpdated` | The server manages it |
| Bundle type and entry order | Read takes a `searchset`, and write produces a `transaction`. Order has no meaning, because classification is structural |

The read converter also keeps only the first `Provenance` on a resource, and the first agent in it.

The converter also leaves these to the server or to a production version:

- It does not add the [well-known SNOMED codes](#well-known-snomed-codes), and does not declare `England-Provenance-Flag`.
- It does not model [merge on create](api-reference.md#post-patientflag), so callers must cater for a response body that differs from the request body.

The [worked examples](../examples/README.md) show runnable round trips.
