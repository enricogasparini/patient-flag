# Patient Flags Service - FHIR API: API reference

This is a precise reference for the NHS England **Patient Flags Service - FHIR API** (FHIR R4, UK Core based), derived from the OpenAPI specification at [`../reference/patient-flags-api-oas.json`](../reference/patient-flags-api-oas.json) (spec version `4.1.43`, title "Patient flags API"), cross-checked against this repository's client code.

It documents every path and operation, the request headers and query parameters, the response shapes and error model, and the operational semantics (no-update, delete-then-create, the calling-system requirement on INT). Where this proof-of-concept (POC) simplifies against the production contract, the text says so explicitly.

For the non-code path to production (the DAPB4019 mandate, authentication modes in depth, and the onboarding gates) see [`governance-and-onboarding.md`](./governance-and-onboarding.md). For the converter and CLI/library usage see the [`../README.md`](../README.md).

## Contents

- [Scope and status](#scope-and-status)
- [Environments and base URLs](#environments-and-base-urls)
- [The three flag categories](#the-three-flag-categories)
- [Request headers](#request-headers)
- [Query parameters](#query-parameters)
- [Operations](#operations)
  - [GET /PatientFlag — get patient flags](#get-patientflag--get-patient-flags)
  - [POST /PatientFlag — create a flag (transaction bundle)](#post-patientflag--create-a-flag-transaction-bundle)
  - [DELETE /PatientFlag — delete a flag (cascades)](#delete-patientflag--delete-a-flag-cascades)
  - [POST /Flag — create a supporting Flag resource](#post-flag--create-a-supporting-flag-resource)
  - [POST /Condition — create a supporting Condition resource](#post-condition--create-a-supporting-condition-resource)
  - [DELETE /Flag/{ResourceID}](#delete-flagresourceid)
  - [DELETE /Condition/{ResourceID}](#delete-conditionresourceid)
  - [GET /ReferenceData](#get-referencedata)
  - [POST /BulkUpload](#post-bulkupload)
- [The two recommended read approaches](#the-two-recommended-read-approaches)
- [Data model and codes](#data-model-and-codes)
- [Error model](#error-model)
- [Operational semantics](#operational-semantics)
- [POC simplifications vs production](#poc-simplifications-vs-production)

## Scope and status

The Patient Flags Service - FHIR API is the **current** delivery vehicle for the Reasonable Adjustment Digital Flag. The legacy STU3 "Reasonable Adjustment Flag - FHIR API" is **retired and superseded**; do not target it. The legacy `developer.nhs.uk` / `fhir.nhs.uk` servers were decommissioned on 2 March 2026.

The OAS marks the API as **Internal** and **Beta**: no further breaking changes are expected. The API is RESTful and conforms to FHIR R4, with one documented deviation — the `/PatientFlag` path is not a valid FHIR R4 resource type, so the API is not fully FHIR-compliant by design.

This repository is a **read-only POC**. Its client ([`../src/patient_flag/client.py`](../src/patient_flag/client.py)) implements only `GET /PatientFlag` against the open sandbox. The write/delete/bulk operations below are documented from the OAS for completeness; the repository does not exercise them.

## Environments and base URLs

All three environments share the same path suffix `/patient-flags-api/FHIR/R4`. These match the constants in [`../src/patient_flag/config.py`](../src/patient_flag/config.py).

| Environment | Base URL | Auth | State | Notes |
|---|---|---|---|---|
| Sandbox | `https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4` | None (open access) | Stateless | Canned scenarios; the only `servers` entry in the OAS |
| Integration (INT) | `https://int.api.service.nhs.uk/patient-flags-api/FHIR/R4` | Enforced (CIS2 or signed JWT) | Stateful | Requires a configured calling-system attribute (see below) |
| Production | `https://api.service.nhs.uk/patient-flags-api/FHIR/R4` | Enforced | Stateful (live NCRS) | Onboarding required; first-of-type for external integrators |

**Calling-system requirement (INT):** an app-level calling-system attribute must be configured against the application in the Digital Onboarding Service. If it is missing, INT `GET` calls fail with **HTTP 400**. The open sandbox does not require this.

## The three flag categories

The service carries three flag categories, identified by the `code` query parameter and by the `code`/`category` codings on returned resources (system `https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory`):

| Code | Meaning | Access | Update |
|---|---|---|---|
| `NRAF` | National Reasonable Adjustments Flag | Yes | Yes |
| `FGM` | Female Genital Mutilation | Yes | Yes |
| `CP-IS` | Child Protection - Information Sharing | Yes | No (access-only) |

CP-IS read returns care-team supporting resources; the OAS GET examples include CP-IS records of type LAC (looked-after child) and UCP (unborn child protection). CP-IS cannot be created, updated or deleted through this API.

## Request headers

Every operation declares a common set of context headers. In user-restricted access these are populated automatically from the authenticated CIS2 session; the OAS describes several as "automatically populated with User Restricted access".

### OAS-declared headers

| OAS parameter | Header name | Required (OAS) | Example | Notes |
|---|---|---|---|---|
| `RequestID` | `x-request-id` | Yes | `ec5ac5f6-dad3-4de4-9e3d-e0bb35b75cb6` | Unique correlation id; echoed for tracing |
| `UserID` | `x-user-id` | Yes | `2409734170295` | User UUID; auto-populated under user-restricted |
| `UserName` | `x-user-name` | Yes | `Jane Doe` | Human-readable user name |
| `RoleID` | `x-role-id` | Yes | `0982357` | User Role ID (URID) for the session; auto-populated |
| `RoleName` | `x-role-name` | Yes | `Consultant` | Human-readable role name |
| `OrgCode` | `NHSD-end-user-organisation-ods` | Yes | `Y56345` | User's ODS code; auto-populated |
| `OrgName` | `x-org-name` | Yes | `The Oak Surgery` | Human-readable organisation name |
| `Authorization` | `Authorization` | Conditional | `Bearer g1112R_ccQ1Ebbb4gtHBP1aaaNM` | OAuth 2.0 bearer token. **Required everywhere except the sandbox, where it must be omitted.** |
| `TextContent` | `Content-Type: text/plain` | Yes (where used) | `text/plain` | Only on `GET /ReferenceData` and `POST /BulkUpload` |

The OAS gives the `Authorization` header an example (`Bearer <token>`) and a
description but does not impose a regex pattern on its value.

### Headers this POC additionally sends

The repository's `UserContext.headers()` in [`../src/patient_flag/config.py`](../src/patient_flag/config.py) sends a **superset** of the OAS-declared headers, reflecting what the open sandbox additionally accepts/enforces. Two of these are **not** OAS-declared:

| Header | OAS-declared? | Notes |
|---|---|---|
| `x-user-role` | No | Sent by the POC client as an additional sandbox-enforced attribute (e.g. `S0080:G0450:R5080`); not present in the spec |
| `x-org-code` | No | Sent by the POC client alongside `nhsd-end-user-organisation-ods`; the OAS carries the ODS code only in `NHSD-end-user-organisation-ods` |

The client also sets `Accept: application/fhir+json` and generates a fresh `X-Request-ID` (UUID4) per request. The auth header is a deliberate future seam: the sandbox is open access, so no `Authorization`/`apikey` is injected today. The client refuses to send placeholder identity headers to any non-sandbox base URL.

> The repository's own header note flags the divergence: `headers()` is "a superset of the OAS-declared header parameters … plus `x-user-role` and `x-org-code`, which the sandbox additionally enforces." Treat `x-user-role` and `x-org-code` as sandbox-specific; in INT/Production the role and ODS context derive from the CIS2 session and the OAS header set applies.

## Query parameters

| OAS parameter | Query name | In | Required | Used by | Example | Notes |
|---|---|---|---|---|---|---|
| `Patient` | `patient` | query | Yes | `GET`/`DELETE /PatientFlag` | `9694201438` | Patient's 10-digit NHS number |
| `Code` | `code` | query | No | `GET`/`DELETE /PatientFlag` | `NRAF` | Flag category code; omit on GET to return indicators only |
| `RemovalReason` | `reason` | query | Yes | all `DELETE` operations | `Error` | A valid removal reason (see `GET /ReferenceData`) |
| `ResourceID` | `ResourceID` | path | Yes | `DELETE /Flag/{id}`, `DELETE /Condition/{id}` | `5900026175.3d368fbe-...` | The id of the supporting resource to remove |

## Operations

The nine operations across seven paths are summarised, then detailed.

| Method & path | operationId | Summary | Success | Errors |
|---|---|---|---|---|
| `GET /PatientFlag` | `getFlag` | Get patient flags | 200 | 400 |
| `POST /PatientFlag` | `postFlag` | Create a patient flag | 201 | 400, 422 |
| `DELETE /PatientFlag` | `deleteFlag` | Delete a patient flag (cascades) | 204 | 400 |
| `POST /Flag` | `postFlagResource` | Create a supporting Flag resource | 200 | 400 |
| `POST /Condition` | `postConditionResource` | Create a supporting Condition resource | 200 | 400 |
| `DELETE /Flag/{ResourceID}` | `deleteFlagResource` | Delete a supporting Flag resource | 204 | 400 |
| `DELETE /Condition/{ResourceID}` | `deleteConditionResource` | Delete a supporting Condition resource | 204 | 400 |
| `GET /ReferenceData` | `getReferenceData` | Get reference data | 200 | — |
| `POST /BulkUpload` | `bulkUpload` | Bulk upload patient flags | 201, 207 | 400 |

### GET /PatientFlag — get patient flags

Returns a FHIR `Bundle` of type `searchset`.

- **Query:** `patient` (required), `code` (optional).
- **Behaviour:**
  - **Without `code`:** returns one indicator `Flag` resource per active category for the patient (the "does a flag exist" view). The OAS "All flags for a patient" example returns `total: 2` with two indicator `Flag` entries (FGM and NRAF) and no supporting resources.
  - **With `code`:** returns the indicator `Flag` plus its supporting resources for that category (the "flag detail" view). The "code=NRAF 1 flag returned" example returns `total: 4`, mixing `Condition` (impairments/underlying conditions) and `Flag` (adjustments) entries.
  - **No match:** returns `200` with `total: 0` and an empty `entry` array.
- **Indicator Flag shape:** `resourceType: Flag`, `status: active`, `category` and `code` both coded to the `PatientFlagCategory` system, a `subject.reference` to the PDS Patient, a `contained` `Provenance`, and optional flag notes in the `Extension-FlagNotes` extension (`valueAnnotation`).

```http
GET /patient-flags-api/FHIR/R4/PatientFlag?patient=9449306753&code=NRAF
Accept: application/fhir+json
x-request-id: ec5ac5f6-dad3-4de4-9e3d-e0bb35b75cb6
x-user-id: 2409734170295
x-user-name: Jane Doe
x-role-id: 0982357
x-role-name: Consultant
NHSD-end-user-organisation-ods: Y56345
x-org-name: The Oak Surgery
```

```json
{
  "resourceType": "Bundle",
  "type": "searchset",
  "total": 4,
  "link": [{ "relation": "self", "url": ".../PatientFlag?code=NRAF&patient=9449306753" }],
  "entry": [
    { "resource": { "resourceType": "Condition", "category": [{"coding":[{"code":"NRAF"}]}], "code": {"coding":[{"system":"https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode","code":"7","display":"Mental health"}]} } },
    { "resource": { "resourceType": "Flag", "status": "active", "code": {"coding":[{"system":"http://snomed.info/sct"}]} } }
  ]
}
```

### POST /PatientFlag — create a flag (transaction bundle)

Creates a flag and its supporting resources atomically. The request body is an `application/fhir+json` FHIR `Bundle` of `type: transaction` containing the indicator and supporting resources (the OAS "Reasonable adjustments transaction bundle" example has four entries: `Condition`, `Flag`, `Flag`, `Condition`; an "FGM transaction bundle" example is also provided).

- **Success:** `201`.
- **Errors:** `400` (client error), `422` (business-logic failure).

### DELETE /PatientFlag — delete a flag (cascades)

Deletes a patient's flag for a category **and all its supporting resources**.

- **Query:** `patient` (required), `code` (required category), `reason` (required removal reason).
- **Success:** `204`.
- **Errors:** `400`.

### POST /Flag — create a supporting Flag resource

Adds a single supporting `Flag` resource (an **adjustment**) to an existing flag. Body is `application/fhir+json` (the example is wrapped under a top-level `resource` key).

- An adjustment `Flag` carries two `category` codings — the `PatientFlagCategory` (`NRAF`) and an `RA-AdjustmentCategory` code (e.g. `003` "Requires specific contact method") — a SNOMED `code` (e.g. `719561001` "Requires contact via carer"), an optional `Extension-FlagNotes` annotation, a `contained` `Provenance`, and a `subject.reference` to the PDS Patient.
- **Success:** `200`. **Errors:** `400`.

### POST /Condition — create a supporting Condition resource

Adds a single supporting `Condition` resource — either an **impairment** or an **underlying condition**. Body is `application/fhir+json`. The OAS provides two examples: "Post supporting impairment for NRAF Flag" and "Post supporting underlying condition for NRAF Flag".

- The `Condition` carries a `PatientFlagCategory` `category` (`NRAF`) and a `code` from `RA-ConditionCode` (e.g. `7` "Mental health").
- **Success:** `200`. **Errors:** `400`.

### DELETE /Flag/{ResourceID}

Deletes one supporting `Flag` (adjustment) by its resource id.

- **Path:** `ResourceID` (required). **Query:** `reason` (required).
- **Success:** `204`. **Errors:** `400` (e.g. "Flag with given ID could not be found", or "DELETE on endpoint=/Flag requires an ID").

### DELETE /Condition/{ResourceID}

Deletes one supporting `Condition` (impairment or underlying condition) by its resource id.

- **Path:** `ResourceID` (required). **Query:** `reason` (required).
- **Success:** `204`. **Errors:** `400`.

### GET /ReferenceData

Returns the controlled vocabularies the API uses, keyed by flag category. Requires `Content-Type: text/plain`.

- **Success:** `200`. No error response is declared in the OAS.
- **Shape:** a JSON object keyed by category (e.g. `NRAF`), each carrying a `display`, a `removalReason` map, an `impairment` map, and an `adjustmentCategory` map (each adjustment category nesting its valid SNOMED `adjustment` codes). For example, `NRAF.removalReason` includes `Error`, `DoesntApply`, `BestInterest`, `PatientObjection` and `ProxyObjection`; `NRAF.impairment` includes codes `1`–`10` plus `12` ("Patient would prefer not to say").

Use this endpoint to source valid `reason` values for deletes and the impairment/adjustment code lists, rather than hard-coding them.

### POST /BulkUpload

Bulk-uploads patient flags. Requires `Content-Type: text/plain`. The body may be plain lines or a Base64-encoded, Gzip-compressed multi-line file (the OAS provides four request examples, including lines with/without display values, lines with notes and a best-interest summary, and the compressed-multi-line form).

- **Success:** `201` (all lines uploaded).
- **Partial:** `207` (some lines uploaded successfully).
- **Failure:** `400` (request failed entirely).

Bulk upload is application-restricted by nature; see [governance](./governance-and-onboarding.md) for the onboarding justification required for application-restricted access.

## The two recommended read approaches

The API supports two complementary read patterns, both via `GET /PatientFlag`:

1. **Indicator read (does a flag exist?)** — call without `code`. Cheap, returns one indicator `Flag` per active category. This is the right call to drive a "this patient has a Reasonable Adjustment flag" banner. It maps to RBAC activity **B0264** (see that a flag exists).
2. **Detail read (what are the adjustments?)** — call with `code` (e.g. `code=NRAF`). Returns the indicator plus all supporting `Condition` and `Flag` resources. This maps to RBAC activities **B0257** (view flag details) and **B0380** (view/create/edit/delete).

A typical client reads indicators first, then fetches detail for a chosen category on demand.

## Data model and codes

The England R4 profiles in play. The first three are declared in
[`../src/patient_flag/codes.py`](../src/patient_flag/codes.py) and stamped on
`meta.profile` by the write converter; the fourth is part of the standard but is
not declared in `codes.py` nor stamped by this POC (a POC simplification — see
[`data-model.md`](./data-model.md)):

- `England-PatientFlag` — the indicator `Flag`.
- `England-Flag-PatientFlag-Adjustment` — a supporting adjustment `Flag`.
- `England-Condition-Flag` — a supporting `Condition` (impairment or underlying condition).
- `England-Provenance-Flag` — governs the `contained` `Provenance` carried by each resource (not stamped by this POC).

Code systems:

| System URI | Used for |
|---|---|
| `https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory` | Flag category (`NRAF`, `FGM`, `CP-IS`) |
| `https://fhir.nhs.uk/England/CodeSystem/RA-AdjustmentCategory` | Adjustment category (e.g. `001` Communication support, `003` Requires specific contact method) |
| `https://fhir.nhs.uk/England/CodeSystem/RA-ConditionCode` | Impairment / underlying condition codes (e.g. `7` Mental health) |
| `http://snomed.info/sct` (and the `https://` variant the API also emits) | SNOMED CT adjustment and clinical codes |

Authoritative model facts (per the NHS England standard):

- The indicator `Flag` auto-asserts SNOMED **`1326341000000105`** ("Impairment with substantial and long-term adverse effect … Equality Act 2010").
- **Impairments are optional** — a patient may choose "prefer not to say" (reference-data impairment code `12`).
- **Adjustments** use categorised SNOMED CT codes, including Accessible Information Standard codes and 200+ language codes for primary language, with up to **5000 characters** of supporting comment. Where no suitable code exists, use SNOMED **`1108111000000107`** ("requires reasonable adjustment for health and care access (Equality Act 2010)").
- **Underlying conditions** are modelled via `England-Condition-Flag`.
- Under the **December 2025** standard the consent basis changed from explicit to **implied**; the patient's right to object is retained.

> The POC converter ([`../README.md`](../README.md)) maps the **NRAF** category only; `FGM` and `CP-IS` indicators are recognised so they are not misclassified in an unfiltered read, but they are not converted.

## Error model

API-level errors are returned as a FHIR **`OperationOutcome`** resource. Each `issue` carries a `severity`, a FHIR `code`, a `details.coding` referencing the Spine error/warning code system, and a human-readable `diagnostics` string.

```json
{
  "resourceType": "OperationOutcome",
  "issue": [
    {
      "severity": "error",
      "code": "invalid",
      "details": {
        "coding": [
          {
            "system": "https://fhir.nhs.uk/STU3/CodeSystem/Spine-ErrorOrWarningCode-1",
            "code": "MISSING_QUERY_PARAMETER",
            "display": "Missing Query Parameter"
          }
        ]
      },
      "diagnostics": "Required query string parameter missing - patient"
    }
  ]
}
```

Spine error codes seen in the OAS examples (system `https://fhir.nhs.uk/STU3/CodeSystem/Spine-ErrorOrWarningCode-1` — note the `STU3` path segment is part of the code-system URI only; the API itself is R4):

| Spine code | Display | Example diagnostics |
|---|---|---|
| `MISSING_QUERY_PARAMETER` | Missing Query Parameter | "Required query string parameter missing - patient" |
| `INVALID_REQUEST` | Invalid Request | "DELETE on endpoint=/Flag requires an ID" |
| `RESOURCE_NOT_FOUND` | Resource Not Found | "Flag with given ID could not be found" |

HTTP status mapping: `400` for client/validation errors (the only error status on most read paths), `422` for business-logic failure on `POST /PatientFlag`, `207` for partial success on `POST /BulkUpload`, `400` for total bulk failure. Note also that on **INT**, a missing calling-system attribute surfaces as `400` even for an otherwise well-formed `GET`.

The POC client calls `response.raise_for_status()` and returns the parsed JSON; an API-level error therefore surfaces as an HTTP error from `requests`, and a `200` body may itself be an `OperationOutcome`.

## Operational semantics

- **No update of individual supporting resources.** To change an adjustment, impairment or underlying condition you **delete the resource and re-create it** — there is no `PUT`/`PATCH`. This is stated in the OAS overview and is the reason `POST /Flag` / `POST /Condition` and the matching `DELETE …/{ResourceID}` exist as a pair.
- **Flag delete cascades.** `DELETE /PatientFlag` removes the flag and all its supporting resources.
- **Removal reason is mandatory** on every delete (`reason` query parameter); valid values come from `GET /ReferenceData`.
- **Sandbox is stateless** and returns canned scenarios; writes there do not persist. INT and Production are stateful.
- **Calling-system attribute (INT):** configure it in the Digital Onboarding Service or INT `GET` calls return `400`.
- **Authorization on sandbox:** the `Authorization` header **must be omitted** on the sandbox and is required on INT/Production.

## Sandbox: what it can and cannot prove

The open-access sandbox is excellent for proving the read chain and the FHIR <-> internal mapping with zero onboarding, but it has limits worth knowing before you rely on it:

- **It is open access** — no OAuth/`Authorization` — but still **enforces a set of NHS context headers** (`x-user-id`, `x-user-name`, `x-role-id`, `x-role-name`, `x-org-name`, `NHSD-end-user-organisation-ods`, and additionally `x-user-role` and `x-org-code`). Omitting any one returns `400 MISSING_OR_INVALID_HEADER`.
- **It returns canned scenarios, not your data.** The response for a given category is a fixed example; the request does not drive the content. The test NHS number `9449306753` returns a populated NRAF record.
- **Resource ids are randomised per call.** The same request returns different resource `id` / `flagId` values each time, so **never assert on ids** from the sandbox. This is why the read tests use captured fixtures and the worked examples do not assert ids.
- **It is stateless (writes do not persist) but it DOES validate the create request.** A `POST /PatientFlag` does not store anything, but it is not a no-op: the sandbox validates the request body and returns `201` (accepted), `400` (client/structural error) or `422` (business-logic failure). The converter's generated create Bundle is **accepted with HTTP 201**, which confirms its structure and required fields end to end against the live API — a genuine "would be accepted if state were kept" signal, not just a structural match to the example. Note: this surfaced a real requirement — the **Bundle must carry an `id`** (a missing id is rejected with `400 INVALID_REQUEST_BODY`, `field: id - error: Field required`); the converter always emits one. What the sandbox does **not** give you is persistence, retrieval of what you wrote, or a guarantee of full England-profile slice conformance — that still needs the HL7 FHIR validator plus the Patient Flag/UK Core packages and end-to-end testing against **INT**.
- **Error and edge cases are not exercisable live.** No-flag-present, multi-flag responses (e.g. NRAF alongside FGM), malformed bundles and most `4xx` paths cannot be triggered through the sandbox; this repository covers them with offline fixtures and unit tests instead.
- **CIS2, RBAC and the `calling-system` attribute are not exercised** by the sandbox (they apply at INT/Production), so the authentication and authorisation paths remain unproven until INT onboarding.

In short: the sandbox proves **read correctness, the transformation, and that the create payload is accepted (HTTP 201)** — but not **persistence, full profile conformance, authentication or business rules**. Those are INT/Production concerns — see [`governance-and-onboarding.md`](./governance-and-onboarding.md).

## POC simplifications vs production

| Aspect | POC (this repository) | Production requirement |
|---|---|---|
| Operations | `GET /PatientFlag` only | Full create/delete/bulk surface as above |
| Auth | None; open sandbox | OAuth 2.0 — CIS2 user-restricted (recommended) or signed-JWT application-restricted (NHS login is not supported). See [governance](./governance-and-onboarding.md#authentication-and-authorisation) |
| Identity headers | Placeholder `UserContext`, including non-OAS `x-user-role` and `x-org-code` | CIS2-session-derived; OAS header set; bearer token present |
| Categories converted | `NRAF` only | All in-scope categories per use case |
| Onboarding | None needed for the open sandbox | ODS code, DSPT, DCB0129/DCB0160 clinical safety, Connection Agreement, conformance + pen testing, legal basis and DPIA. See [governance](./governance-and-onboarding.md) |

---

See also: [`governance-and-onboarding.md`](./governance-and-onboarding.md) for authentication, RBAC activity codes, the DAPB4019 mandate and onboarding gates; [`../README.md`](../README.md) for the converter, CLI and library usage; and the source OAS at [`../reference/patient-flags-api-oas.json`](../reference/patient-flags-api-oas.json).
