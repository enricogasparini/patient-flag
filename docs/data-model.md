# Reasonable Adjustment Flag — data model and converter mapping

This document explains the National Reasonable Adjustments Flag (NRAF) data model
as carried by the NHS England **Patient Flags Service - FHIR API** (FHIR R4,
UK Core based), and the exact mapping this converter applies in both directions:
FHIR Bundle to internal JSON ([`fhir_to_internal.py`](../src/patient_flag/fhir_to_internal.py))
and internal JSON to a FHIR transaction Bundle
([`internal_to_fhir.py`](../src/patient_flag/internal_to_fhir.py)). The shared
constants live in [`codes.py`](../src/patient_flag/codes.py) and the internal
shapes in [`models.py`](../src/patient_flag/models.py).

It is the companion to the repository [README](../README.md). Where the
proof-of-concept (POC) simplifies relative to a production integration, this is
flagged explicitly.

> Scope and provenance of facts. The structural mapping here is grounded in the
> repository code, the fixtures under [`tests/fixtures/`](../tests/fixtures/), and
> the OpenAPI specification at
> [`reference/patient-flags-api-oas.json`](../reference/patient-flags-api-oas.json).
> The legacy STU3 "Reasonable Adjustment Flag - FHIR API" is retired and
> superseded; this document describes only the R4 Patient Flags Service.

---

## Contents

- [The flag as four parts](#the-flag-as-four-parts)
- [Structural identification](#structural-identification)
- [Code systems and England profiles](#code-systems-and-england-profiles)
- [Free text: extensions, FlagNotes and note\[\]](#free-text-extensions-flagnotes-and-note)
- [Contained Provenance](#contained-provenance)
- [The two well-known SNOMED codes](#the-two-well-known-snomed-codes)
- [The internal JSON schema, field by field](#the-internal-json-schema-field-by-field)
- [Read: classification rules](#read-classification-rules)
- [Write: the create-payload shape](#write-the-create-payload-shape)
- [Round-trip guarantee and its limits](#round-trip-guarantee-and-its-limits)

---

## The flag as four parts

A single patient's reasonable-adjustment record is returned by `GET /PatientFlag`
as a FHIR `searchset` Bundle. It is not one resource but a small graph of
resources of two FHIR types (`Flag` and `Condition`), distinguished by their code
systems and categories. There are four logical parts:

| Part | FHIR resource type | Cardinality | Purpose |
|---|---|---|---|
| **Indicator Flag** | `Flag` | exactly one | The NRAF flag itself: asserts that the patient requires reasonable adjustments. Carries `flag-detail` cross-references to its parts and (optionally) free-text flag notes. |
| **Adjustment Flag** | `Flag` | zero or more | A specific adjustment to make, categorised against `RA-AdjustmentCategory` and coded with SNOMED CT, with optional supporting comment. |
| **Impairment Condition** | `Condition` | zero or more | An impairment, coded against `RA-ConditionCode`. Optional — a patient may choose "prefer not to say". |
| **Underlying Condition** | `Condition` | zero or more | An underlying clinical condition, coded with SNOMED CT. |

The OAS describes the same structure: "Reasonable Adjustment Flag consists of the
flag itself ... Supporting resources are optionally included to provide details of
adjustments, impairments and underlying conditions."

Note the asymmetry that drives all the classification logic below: **two of the
four parts are `Flag` resources** (indicator and adjustment) and **two are
`Condition` resources** (impairment and underlying condition). Resource type alone
cannot tell them apart; the code system and category are required.

---

## Structural identification

Each part is identified structurally — resource type plus code system plus
category — never by position or id. This is stable across both the live sandbox
response ([`nraf_bundle.json`](../tests/fixtures/nraf_bundle.json)) and the OAS
example ([`oas_nraf_example.json`](../tests/fixtures/oas_nraf_example.json)), which
order their entries differently.

| Part | Resource type | Distinguishing signal |
|---|---|---|
| Indicator Flag | `Flag` | `code.coding[]` contains a `PatientFlagCategory` coding with `code = NRAF`; preferentially the one carrying `flag-detail` extensions |
| Adjustment Flag | `Flag` | `category[]` contains an `RA-AdjustmentCategory` coding |
| Impairment Condition | `Condition` | `code.coding[]` contains an `RA-ConditionCode` coding |
| Underlying Condition | `Condition` | `Condition` with no `RA-ConditionCode` coding (the residual case) |

The indicator Flag and the adjustment Flag both also carry the `NRAF`
`PatientFlagCategory` in their `category[]`; the difference is that the indicator
puts `NRAF` in its **`code`** while an adjustment puts `NRAF` in its **`category`**
and uses an `RA-AdjustmentCategory` coding to mark itself as an adjustment.

The relevant read-side helpers:

- `_find_indicator_flag` — selects the NRAF-coded `Flag`, preferring one whose
  `flag-detail` extensions enumerate its parts.
- `_category_code(resource, ADJUSTMENT_CATEGORY_SYSTEM)` — true only for a genuine
  adjustment.
- `_first_coding(resource.code, CONDITION_CODE_SYSTEM)` — true only for an
  impairment.

---

## Code systems and England profiles

All system URIs are defined once in [`codes.py`](../src/patient_flag/codes.py).

### Code systems

| Constant | URI | Used by |
|---|---|---|
| `SNOMED_SYSTEM` | `https://snomed.info/sct` | Adjustment SNOMED codes; underlying-condition codes |
| `SNOMED_SYSTEM_CANONICAL` | `http://snomed.info/sct` | The canonical HL7 form — accepted on read |
| `PATIENT_FLAG_CATEGORY_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory` | Flag category/code: `NRAF`, `FGM`, `CP-IS` |
| `ADJUSTMENT_CATEGORY_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/RA-AdjustmentCategory` | Adjustment category, e.g. `001` Communication support |
| `CONDITION_CODE_SYSTEM` | `https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode` | Impairment code, e.g. `6` Memory, `7` Mental health |
| `DATA_OPERATION_SYSTEM` | `http://terminology.hl7.org/CodeSystem/v3-DataOperation` | Provenance `activity` (`CREATE`) |
| `CONDITION_CLINICAL_SYSTEM` | `http://terminology.hl7.org/CodeSystem/condition-clinical` | Condition `clinicalStatus` (`active`) |

**SNOMED http vs https.** NHS England's Patient Flags API emits and accepts the
**https** form (`https://snomed.info/sct`); the canonical HL7 FHIR URI is the
**http** form. The read converter matches **both** via the `SNOMED_SYSTEMS`
frozenset, so a coding under either URI is recognised. The write converter emits
whatever `system` the internal record supplies verbatim (see `_coding`); it does
not normalise. Callers should prefer the https form to match the live API.

### England profiles

Each written resource declares the relevant England R4 profile in
`meta.profile[]`:

| Constant | Profile URI | Applied to |
|---|---|---|
| `PROFILE_PATIENT_FLAG` | `.../England-PatientFlag` | Indicator Flag |
| `PROFILE_ADJUSTMENT` | `.../England-Flag-PatientFlag-Adjustment` | Adjustment Flag |
| `PROFILE_CONDITION` | `.../England-Condition-Flag` | Impairment and underlying-condition Condition |

(All under `https://fhir.nhs.uk/England/StructureDefinition/`.) The fourth England
profile, `England-Provenance-Flag`, governs the contained Provenance; the converter
builds a Provenance that matches the example shape but does not currently stamp the
`England-Provenance-Flag` profile on it — a POC simplification.

---

## Free text: extensions, FlagNotes and note[]

Free text attaches **differently depending on the resource type**, and the
converter mirrors this in both directions.

- **`Flag` resources** (indicator and adjustment) carry free text in the
  **`Extension-FlagNotes`** annotation extension
  (`https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes`), whose
  `valueAnnotation` holds `text` and `authorString`.
- **`Condition` resources** (impairment and underlying condition) carry free text
  in the standard FHIR **`note[]`** element (each entry has `text` and
  `authorString`).

The indicator Flag also carries the **`flag-detail`** extension
(`http://hl7.org/fhir/StructureDefinition/flag-detail`) once per part, each with a
`valueReference` whose `reference` points at a part and whose `type` is one of
`Adjustment`, `Condition` or `Impairment`. On read, `_flag_detail_refs` parses
these references (handling `urn:uuid:<id>`, `ResourceType/<id>` and bare `<id>`
forms) and they are used only to **identify** the indicator; the actual parts are
still classified structurally from the bundle entries. On write the converter does
**not** emit `flag-detail` cross-references — the server associates the resources
within the transaction (a deliberate simplification matching the OAS create
example).

```json
// Adjustment free text — Extension-FlagNotes on a Flag
"extension": [
  {
    "url": "https://fhir.nhs.uk/England/StructureDefinition/Extension-FlagNotes",
    "valueAnnotation": { "text": "A note about the adjustment", "authorString": "authorString" }
  }
]
```

```json
// Condition free text — FHIR note[]
"note": [
  { "text": "This is a note about the Underlying Condition", "authorString": "authorString" }
]
```

---

## Contained Provenance

Every part carries a **contained** `Provenance` recording who asserted it, on
behalf of which organisation, and when. It is `contained` (an in-line resource)
with `target: [{ "reference": "#" }]` pointing at the containing resource.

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

On read, `_extract_provenance` flattens the first contained `Provenance` into the
internal `provenance` object: `recorded`, `recordedBy` (from `agent[0].who.display`),
`organisation` (from `agent[0].onBehalfOf.display`) and `activity` (the activity
coding's `code`). On write, `_contained_provenance` rebuilds it but **never
fabricates an author**: an absent `recordedBy`/`organisation` is left absent rather
than invented, and the `activity` is always written as `CREATE` for a create
transaction.

---

## The two well-known SNOMED codes

Two SNOMED CT concepts have special meaning in this model.

- **`1326341000000105`** — "Impairment with substantial and long-term adverse
  effect on the ability to carry out normal day-to-day activities (Equality Act
  2010)". This is **auto-asserted by the indicator Flag**: its presence is the
  legal meaning of "this patient requires reasonable adjustments". A calling system
  does not need to supply it; raising the NRAF indicator carries this assertion.

- **`1108111000000107`** — "Requires reasonable adjustment for health and care
  access (Equality Act 2010)". This is the **fallback adjustment code** used where
  no more specific SNOMED code exists for the adjustment required. It appears in
  the OAS reference data under adjustment category `011` "Bespoke Reasonable
  adjustments".

> POC note. This converter does **not** hard-code or auto-inject either concept.
> The indicator Flag it builds asserts NRAF via the `PatientFlagCategory` code; it
> does not add a `1326341000000105` coding. Adjustment codes (including the
> `1108111000000107` fallback) are passed through verbatim from the internal
> record. Auto-assertion of `1326341000000105` and fallback selection of
> `1108111000000107` are server-side / source-system responsibilities that a
> production implementation must honour.

---

## The internal JSON schema, field by field

The internal representation is the contract between this service and the systems
that consume reasonable-adjustment data. It is defined as `TypedDict`s in
[`models.py`](../src/patient_flag/models.py), all `total=False` because — on the
write path — everything except `nhsNumber` is optional.

### `InternalRecord` (top level)

| Field | Type | Read | Write | Notes |
|---|---|---|---|---|
| `nhsNumber` | `str \| null` | from the bundle subject reference | **required** | The bare NHS number, stripped from the PDS Patient reference |
| `flag` | `FlagSummary` | always present | optional | The indicator summary |
| `adjustments` | `Adjustment[]` | always present (possibly empty) | optional | |
| `impairments` | `SupportingResource[]` | always present (possibly empty) | optional | |
| `conditions` | `SupportingResource[]` | always present (possibly empty) | optional | Underlying conditions |
| `provenance` | `Provenance \| null` | not emitted on read | optional | Record-level **default** provenance applied to any part lacking its own (write only) |

### `FlagSummary`

| Field | Type | Meaning |
|---|---|---|
| `present` | `bool` | `true` when an NRAF indicator was found; `false` is the meaningful "no reasonable adjustment recorded" signal |
| `flagId` | `str \| null` | The indicator Flag's `id` |
| `status` | `str \| null` | FHIR Flag `status`, e.g. `active` |
| `category` | `str \| null` | The flag category code, e.g. `NRAF` |
| `categoryDisplay` | `str \| null` | Its display |
| `lastUpdated` | `str \| null` | From `meta.lastUpdated` |
| `notes` | `Note[]` | Indicator's Extension-FlagNotes |
| `provenance` | `Provenance \| null` | Indicator's contained Provenance |

### `Adjustment`

| Field | Type | Meaning |
|---|---|---|
| `id` | `str \| null` | Resource id (read only) |
| `status` | `str \| null` | Flag status; defaults to `active` on write |
| `categoryCode` | `str \| null` | `RA-AdjustmentCategory` code, e.g. `001` |
| `categoryDisplay` | `str \| null` | Its display |
| `code` | `Coding \| null` | The SNOMED adjustment code |
| `notes` | `Note[]` | Extension-FlagNotes free text |
| `provenance` | `Provenance \| null` | Per-resource provenance (write: overrides the record default) |

### `SupportingResource` (impairment or underlying condition)

| Field | Type | Meaning |
|---|---|---|
| `id` | `str \| null` | Resource id (read only) |
| `code` | `Coding \| null` | `RA-ConditionCode` for an impairment; SNOMED for an underlying condition |
| `notes` | `Note[]` | FHIR `note[]` free text |
| `provenance` | `Provenance \| null` | Per-resource provenance |

### `Coding`, `Note`, `Provenance`

```text
Coding      = { system: str|null, code: str|null, display: str|null }
Note        = { text: str|null, author: str|null }     // author maps to FHIR authorString
Provenance  = { recorded: str|null, recordedBy: str|null, organisation: str|null, activity: str|null }
```

### A complete read output

```json
{
  "nhsNumber": "9449306753",
  "flag": {
    "present": true,
    "flagId": "40ae1d57-746f-4188-a681-17b3bb6b69dd",
    "status": "active",
    "category": "NRAF",
    "categoryDisplay": "National Reasonable Adjustments Flag",
    "lastUpdated": "2025-01-01T01:10:10+00:00",
    "notes": [{ "text": "A unicode Ǝ string ñ", "author": "authorString" }],
    "provenance": { "recorded": "2018-07-24T10:05:33+00:00", "recordedBy": "Some user", "organisation": "Some Org", "activity": "CREATE" }
  },
  "adjustments": [
    {
      "id": "0630ada4-7e35-49b5-af7b-926a3a937820",
      "status": "active",
      "categoryCode": "001",
      "categoryDisplay": "Communication support",
      "code": { "system": "https://snomed.info/sct", "code": "520491000000109", "display": "Preferred method of communication: written" },
      "notes": [],
      "provenance": { "recorded": "2018-07-24T10:05:33+00:00", "recordedBy": "Some user", "organisation": "Some Org", "activity": "CREATE" }
    }
  ],
  "impairments": [
    { "id": "a6546ed0-3c1c-4e86-8ee4-8c55d2d2fce7", "code": { "system": "https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode", "code": "6", "display": "Memory" }, "notes": [], "provenance": { "recorded": "2018-07-24T10:05:33+00:00", "recordedBy": "Some user", "organisation": "Some Org", "activity": "CREATE" } }
  ],
  "conditions": [
    { "id": "3cb5ed19-619f-4b42-bd09-daa69adc459b", "code": { "system": "https://snomed.info/sct", "code": "2395124124", "display": "Some snomed condition" }, "notes": [], "provenance": { "recorded": "2018-07-24T10:05:33+00:00", "recordedBy": "Some user", "organisation": "Some Org", "activity": "CREATE" } }
  ]
}
```

---

## Read: classification rules

`fhir_bundle_to_internal` walks the bundle entries once and classifies each by
**resource type plus code system**, in this order:

1. **Validate** the input is a `Bundle`, else raise `ValueError`.
2. **Find the indicator** (`_find_indicator_flag`): the `Flag` whose `code` carries
   a `PatientFlagCategory` coding `NRAF`, preferring one with `flag-detail` refs.
   The NHS number is taken from the indicator's `subject` reference (falling back to
   any other resource's subject if the indicator has none).
3. **For each remaining entry**, skip it if it **is** the indicator or if it
   **`_belongs_to_other_flag`** (see below), then:
   - `Flag` **with** an `RA-AdjustmentCategory` category -> append to `adjustments`.
     A `Flag` without that category is ignored (it is not an adjustment).
   - `Condition` **with** an `RA-ConditionCode` code -> append to `impairments`.
   - `Condition` **without** it -> append to `conditions` (underlying condition).
4. **Build the flag summary**: `present = true` with the indicator's details, or
   `present = false` with all-null fields and empty note list when no NRAF indicator
   was found.

### Why FGM and CP-IS resources are skipped

An unfiltered `GET /PatientFlag` (no `code` query parameter) can return several
flag types in one bundle — for example NRAF alongside FGM or CP-IS. The RA service
supports access and update; CP-IS is access-only. This converter maps **only** the
reasonable-adjustment data.

`_belongs_to_other_flag` returns `true` when a resource carries a
`PatientFlagCategory` coding (in either its `category` or its `code`) whose value is
**anything other than `NRAF`** — i.e. `FGM` or `CP-IS`. Such resources are skipped
entirely, so an FGM or CP-IS resource is never misclassified as a reasonable
adjustment. The recognised codes are pinned in `KNOWN_FLAG_CODES`
(`{NRAF, FGM, CP-IS}`); the guard keys off "not NRAF" rather than an allow-list, so
an unexpected future category is also excluded rather than silently treated as RA.

### The multi-flag case

Because classification is structural and the other-flag guard runs on every entry,
a mixed bundle is handled deterministically: the NRAF indicator and its
adjustments/impairments/conditions are emitted; FGM/CP-IS resources are dropped. If
there is no NRAF indicator at all, the result is the `present == false` "no
reasonable adjustment recorded" record with empty part lists — itself a meaningful
signal to downstream systems, not an error.

---

## Write: the create-payload shape

`internal_to_fhir_bundle` produces a FHIR R4 **`transaction`** Bundle whose shape
mirrors the OAS "Reasonable adjustments transaction bundle" create example: each
entry carries only a `resource` (no per-entry `fullUrl` or `request` scaffolding,
and no `flag-detail` cross-references — the server associates resources within the
transaction).

```json
{
  "resourceType": "Bundle",
  "type": "transaction",
  "entry": [
    { "resource": { "...indicator Flag..." } },
    { "resource": { "...adjustment Flag(s)..." } },
    { "resource": { "...impairment Condition(s)..." } },
    { "resource": { "...underlying Condition(s)..." } }
  ]
}
```

Construction rules:

- **`nhsNumber` is required**; absence raises `ValueError`. The patient reference is
  `PDS_PATIENT_BASE + nhsNumber`
  (`https://api.service.nhs.uk/personal-demographics/FHIR/R4/Patient/<nhsNumber>`).
- **Indicator Flag**: `meta.profile = [England-PatientFlag]`, `status` (default
  `active`), `category = [NRAF]`, `code = [NRAF]`, the patient `subject`, optional
  Extension-FlagNotes from `flag.notes`, and a contained Provenance.
- **Adjustment Flag** (`_build_adjustment`): `meta.profile = [England-Flag-PatientFlag-Adjustment]`,
  `status` (default `active`), `category = [RA-AdjustmentCategory coding, NRAF]`,
  `code` from the supplied SNOMED coding, `subject`, optional Extension-FlagNotes,
  contained Provenance. The `NRAF` `PatientFlagCategory` coding is always appended so
  the resource is still recognisably a reasonable-adjustment Flag.
- **Impairment and underlying Condition** (`_build_condition`, shared):
  `meta.profile = [England-Condition-Flag]`, `clinicalStatus = active`,
  `category = [NRAF]`, `code` passed through, `subject`, optional FHIR `note[]`,
  contained Provenance. Impairment vs underlying condition is distinguished purely
  by the `code.system` the caller supplies (`RA-ConditionCode` vs SNOMED); the write
  builder does not enforce which list an item came from.
- **Provenance precedence**: each part uses its own `provenance` if present,
  otherwise the record-level default `internal.provenance`, otherwise none. No
  author is ever fabricated.

Sample adjustment entry produced:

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
  "contained": [ { "resourceType": "Provenance", "target": [{ "reference": "#" }], "activity": { "coding": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-DataOperation", "code": "CREATE", "display": "create" }] }, "agent": [ { "who": { "display": "..." }, "onBehalfOf": { "display": "..." } } ] } ]
}
```

> POC note. The application is deliberately not wired to POST anything, but the
> generated create Bundle has been POSTed to the sandbox manually and is **accepted
> (HTTP 201)** — the sandbox validates the request and confirms the structure
> against the live API. (This is also how the required Bundle `id` was found: a
> missing id is rejected `400 INVALID_REQUEST_BODY`, so the converter always emits
> one.) The sandbox is stateless, so nothing is persisted. There is no update of an
> individual supporting resource in the API — a change is delete-then-re-create.
> Real, persisted writes require the authenticated INT/Production environments and
> the onboarding governance described in the [README](../README.md); validate the
> generated Bundle against INT before relying on it.

---

## Round-trip guarantee and its limits

The two converters are inverses with respect to **clinical content**: converting a
read output back to a Bundle, then reading it again, reproduces the same internal
record. Specifically, these survive a round trip:

- `nhsNumber` and the NRAF indicator's presence, status and category;
- each adjustment's `categoryCode`, `categoryDisplay`, SNOMED `code` and notes;
- each impairment's `RA-ConditionCode` and notes;
- each underlying condition's SNOMED `code` and notes;
- provenance `recorded`, `recordedBy`, `organisation` and `activity`.

### Limits

The guarantee is over content, not byte-for-byte FHIR. The following do **not**
round-trip, by design:

- **Resource ids** (`flagId`, each part's `id`) are read-only outputs; the write
  path does not emit them. A server allocates ids on create.
- **`flag-detail` cross-references** are read but not re-emitted; the server
  re-establishes associations within the transaction. The `type` hints
  (`Adjustment`/`Condition`/`Impairment`) are not used for classification on read.
- **`meta.lastUpdated`** is a server-managed read output; not written.
- **Bundle framing**: read consumes a `searchset` Bundle; write produces a
  `transaction` Bundle. Entry ordering is not significant — classification is
  structural — so order need not be preserved.
- **The auto-asserted `1326341000000105`** and **fallback `1108111000000107`** are
  not injected by this POC (see above); a production implementation must apply them.
- **`England-Provenance-Flag`** is not stamped on the contained Provenance.
- **The merge-on-create behaviour** of the live API (a second create for an existing
  patient merges resources and may return additional resources/notes in the
  response, with HTTP 201) is a server behaviour the converter does not model;
  callers must cater for a response body that differs from the request body.

Worked, runnable round-trip fixtures live under
[`examples/`](../examples/) and the test fixtures under
[`tests/fixtures/`](../tests/fixtures/).
