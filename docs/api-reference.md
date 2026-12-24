---
type: reference
audience: Developers building against the NHS Patient Flags Service, to look up a path, header, parameter, response or error
---

# Patient Flags Service - FHIR API: API reference

This page covers the NHS England **Patient Flags Service - FHIR API** (FHIR R4, based on UK Core, the UK's shared FHIR profiles). It comes from the [OpenAPI specification](../reference/patient-flags-api-oas.json) (OAS) in this repository, version `4.2.11`, titled "Patient flags API". Where the proof of concept (POC) in this repository does less than production needs, the text says so.

Facts marked "seen live" come from calls to the open sandbox on 23 December 2026, and NHS England can change that behaviour. For the route to production, see [Governance and onboarding](governance-and-onboarding.md). To use the converter, see the [README](../README.md).

## Contents

- [Scope and status](#scope-and-status)
- [Environments and base URLs](#environments-and-base-urls)
- [Flag categories](#flag-categories)
- [Request headers](#request-headers)
- [Query parameters](#query-parameters)
- [Operations](#operations)
- [Recommended read approaches](#recommended-read-approaches)
- [Data model and codes](#data-model-and-codes)
- [Error model](#error-model)
- [Operational semantics](#operational-semantics)
- [Sandbox: what it can and cannot prove](#sandbox-what-it-can-and-cannot-prove)
- [POC simplifications vs production](#poc-simplifications-vs-production)

## Scope and status

| Topic | Status |
|---|---|
| Role | The **current** way to deliver the Reasonable Adjustment Digital Flag |
| Older API | This API supersedes the **retired** STU3 "Reasonable Adjustment Flag - FHIR API", so do not target the old one. The legacy `developer.nhs.uk` / `fhir.nhs.uk` servers went out of service on 2 March 2026 |
| Maturity | The OAS marks the API as **Internal** and **Beta**, and says "we do not expect further breaking changes" |
| FHIR conformance | RESTful FHIR R4, with one documented exception. `/PatientFlag` is not a valid FHIR R4 resource type, so the API is not fully compliant |
| Change events | The OAS describes events on the Multicast Notification Service (MNS), which tell a subscriber that a patient's flags have changed. An event holds the NHS number only, so the subscriber then calls `GET /PatientFlag`. Nothing in this repository uses them |
| This repository | The package [client](../src/patient_flag/client.py) covers `GET /PatientFlag` only. The [live tests](../tests/test_sandbox_live.py) also call `POST /PatientFlag` on the sandbox. Nothing here calls the other operations, which this page documents from the OAS |

## Environments and base URLs

These base URLs match the constants in [`config.py`](../src/patient_flag/config.py).

| Environment | Base URL | Auth | State | Notes |
|---|---|---|---|---|
| Sandbox | `https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4` | None (open access) | Stateless | Canned scenarios. The only `servers` entry in the OAS |
| Integration (INT) | `https://int.api.service.nhs.uk/patient-flags-api/FHIR/R4` | Enforced (CIS2 staff sign-in, or a signed JWT for systems) | Stateful | Needs a calling-system attribute (see below) |
| Production | `https://api.service.nhs.uk/patient-flags-api/FHIR/R4` | Enforced | Stateful (live National Care Records Service, NCRS) | Needs onboarding, with [first-of-type](governance-and-onboarding.md#the-staged-journey-sandbox-to-int-to-production) assurance for the first external integrator |

INT has a **calling-system requirement**. You must configure an app-level calling-system attribute for the application in the Digital Onboarding Service, or INT `GET` calls fail with **HTTP 400**. The open sandbox does not need it.

## Flag categories

The `code` query parameter selects a category. Returned resources carry the same code in their `code` or `category`, under the system `https://fhir.nhs.uk/England/CodeSystem/PatientFlagCategory`.

| Code | Meaning | Access | Update | Supporting resources |
|---|---|---|---|---|
| `NRAF` | National Reasonable Adjustments Flag | Yes | Yes | Adjustments, impairments and underlying conditions |
| `FGM` | Female Genital Mutilation | Yes | Yes | None |
| `CP-IS` | Child Protection - Information Sharing | Yes | No (access-only) | Care team details, in a `CarePlan` resource |

The OAS examples include CP-IS records of type LAC (looked-after child) and UCP (unborn child protection). You cannot create, update or delete a CP-IS flag through this API.

## Request headers

Every operation declares a common set of context headers. For user-restricted access, the OAS describes three of them (`x-user-id`, `x-role-id` and `NHSD-end-user-organisation-ods`) as "automatically populated with User Restricted access".

### OAS-declared headers

| OAS parameter | Header name | Required (OAS) | Example | Notes |
|---|---|---|---|---|
| `RequestID` | `x-request-id` | Yes | `ec5ac5f6-dad3-4de4-9e3d-e0bb35b75cb6` | Unique correlation id, echoed for tracing |
| `UserID` | `x-user-id` | Yes | `2409734170295` | User UUID. Populated automatically under user-restricted access |
| `UserName` | `x-user-name` | Yes | `Jane Doe` | Human-readable user name |
| `RoleID` | `x-role-id` | Yes | `0982357` | User Role ID (URID) for the session. Populated automatically |
| `RoleName` | `x-role-name` | Yes | `Consultant` | Human-readable role name |
| `OrgCode` | `NHSD-end-user-organisation-ods` | Yes | `Y56345` | User's ODS (Organisation Data Service) code. Populated automatically |
| `OrgName` | `x-org-name` | Yes | `The Oak Surgery` | Human-readable organisation name |
| `Authorization` | `Authorization` | Conditional | `Bearer g1112R_ccQ1Ebbb4gtHBP1aaaNM` | OAuth 2.0 bearer token. **Required everywhere except the sandbox, where you must omit it.** The OAS gives its shape as a regular expression in the `format` field of the schema, where `pattern` would be usual |
| `TextContent` | `Content-Type: text/plain` | Yes (where used) | `text/plain` | Only on `GET /ReferenceData` and `POST /BulkUpload` |

### Headers this POC sends

`UserContext.headers()` in [`config.py`](../src/patient_flag/config.py) sends these headers, and the client adds the last two. The defaults are placeholders that the sandbox accepts.

| Header | `UserContext` field | Default | OAS-declared? |
|---|---|---|---|
| `x-user-id` | `user_id` | `555254240100` | Yes |
| `x-user-name` | `user_name` | `Dr Test User` | Yes |
| `x-user-role` | `user_role` | `S0080:G0450:R5080` | **No** |
| `x-role-id` | `role_id` | `555254240100` | Yes |
| `x-role-name` | `role_name` | `Clinical Practitioner Access Role` | Yes |
| `x-org-code` | `org_code` | `A20047` | **No** |
| `x-org-name` | `org_name` | `Test Practice` | Yes |
| `nhsd-end-user-organisation-ods` | `end_user_ods` | `A20047` | Yes |
| `Accept` | None | `application/fhir+json` | No |
| `X-Request-ID` | None | A new UUID4 for each request | Yes |

- **`x-user-role` and `x-org-code` are extras.** A comment in `config.py` says that the sandbox enforces them, but the sandbox accepted reads without them (seen live).
- **In INT and Production, use the OAS header set.** The role and ODS context come from the CIS2 session there.
- **The client sends no `Authorization` or `apikey` header.** A comment marks where to add them.
- **The client refuses to send placeholder identity headers** to any base URL outside the sandbox. It also never follows a redirect, which would send the headers elsewhere.

## Query parameters

| OAS parameter | Name | In | Required | Used by | Example | Notes |
|---|---|---|---|---|---|---|
| `Patient` | `patient` | query | Yes | `GET`/`DELETE /PatientFlag` | `9694201438` | Patient's 10-digit NHS number |
| `Code` | `code` | query | No | `GET`/`DELETE /PatientFlag` | `NRAF` | Flag category code. Omit it on `GET` to return indicators only |
| `RemovalReason` | `reason` | query | Yes | all `DELETE` operations | `Error` | A valid removal reason (see [`GET /ReferenceData`](#get-referencedata)) |
| `ResourceID` | `ResourceID` | path | Yes | `DELETE /Flag/{ResourceID}`, `DELETE /Condition/{ResourceID}` | `5900026175.3d368fbe-e621-4c0b-be74-9a59b4f0e467` | The id of the supporting resource to remove |

## Operations

The API has 11 operations across eight paths.

| Method and path | operationId | Summary (OAS) | Success | Errors |
|---|---|---|---|---|
| `GET /PatientFlag` | `getFlag` | Get patient flags | 200 | 400 |
| `POST /PatientFlag` | `postFlag` | Create a patient flag | 201 | 400, 422 |
| `DELETE /PatientFlag` | `deleteFlag` | Delete a patient flag | 204 | 400 |
| `POST /Flag` | `postFlagResource` | Create a Flag-type supporting resource | 200 | 400 |
| `POST /Condition` | `postConditionResource` | Create a Condition-type supporting resource | 200 | 400 |
| `DELETE /Flag/{ResourceID}` | `deleteFlagResource` | Delete a Flag-type supporting resource | 204 | 400 |
| `DELETE /Condition/{ResourceID}` | `deleteConditionResource` | Delete a Condition-type supporting resource | 204 | 400 |
| `GET /ReferenceData` | `getReferenceData` | Get reference data | 200 | None declared |
| `POST /BulkUpload` | `bulkUpload` | Bulk upload patient flags | 201, 207 | 400 |
| `GET /Encounter` | `getUnscheduledCareEvent` | Get unscheduled care events | 201 | 400 |
| `POST /Encounter` | `postUnscheduledCareEvent` | Create an unscheduled care event | 201 | 400, 409 |

The two `/Encounter` operations record that someone opened a child's `CP-IS` care plan in unscheduled care. The OAS calls them pre-release, not yet available in Production, and open to change without notice. They have nothing to do with an RA Flag.

### GET /PatientFlag

This operation returns a FHIR `Bundle` of type `searchset`. It takes `patient` (required) and `code` (optional).

| Request | Returns | OAS example |
|---|---|---|
| Without `code` | One indicator `Flag` for each active category, the "does a flag exist" view | "All flags for a patient": `total: 2`, with FGM and NRAF indicators and no supporting resources |
| With `code` | The indicator `Flag` plus its supporting resources, the "flag detail" view | "code=NRAF 1 flag returned": `total: 4`, with `Condition` entries (impairment and underlying condition) and `Flag` entries (indicator and adjustment) |
| No match | `200` with `total: 0` and an empty `entry` array | "No flags found for search criteria" |

An indicator `Flag` has these parts:

- `resourceType: Flag` and `status: active`
- `category` and `code`, both coded to the `PatientFlagCategory` system
- a `subject.reference` to the patient in the Personal Demographics Service (PDS)
- a `contained` `Provenance`
- optional flag notes in the `Extension-FlagNotes` extension (`valueAnnotation`)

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

The OAS example response, shortened:

```json
{
  "resourceType": "Bundle",
  "type": "searchset",
  "total": 4,
  "link": [{ "relation": "self", "url": ".../PatientFlag?code=NRAF&patient=9449306753" }],
  "entry": [
    { "resource": { "resourceType": "Condition", "category": [{"coding":[{"code":"NRAF"}]}], "code": {"coding":[{"system":"https://snomed.info/sct","code":"2395124124","display":"Some snomed condition"}]} } },
    { "resource": { "resourceType": "Flag", "status": "active", "code": {"coding":[{"system":"https://snomed.info/sct"}]} } }
  ]
}
```

### POST /PatientFlag

This operation creates a flag and its supporting resources in one transaction. The body is an `application/fhir+json` FHIR `Bundle` of `type: transaction`.

| Topic | Detail |
|---|---|
| Success | `201` |
| Errors | `400` (client error), `422` (business-logic failure) |
| Contents for an RA Flag | One flag resource, plus any number of optional underlying conditions, impairments and adjustments |
| OAS examples | "Reasonable adjustments flag bundle (1 of each resource)", with the entries `Condition`, `Flag`, `Flag`, `Condition`, and "FGM bundle" |
| Existing flag | Each patient can have only one flag of each type. A second create returns `201` and merges its extra resources and notes into the first, so the response body can hold more than the request did |
| Required by the sandbox (seen live) | A Bundle `id`, and a `contained` `Provenance` on every resource with both `who` and `onBehalfOf`. A Bundle without them gets `400 INVALID_REQUEST_BODY` |

### DELETE /PatientFlag

This operation deletes a patient's flag for one category **and all its supporting resources**.

| Topic | Detail |
|---|---|
| Query | `patient`, `code` and `reason`. The OAS lists `code` as optional in its shared parameter, but its description of this operation asks for all three |
| Success | `204` |
| Errors | `400` |

### POST /Flag

Use this operation to add an **adjustment**, modelled as a `Flag` resource, to an existing flag. The body is `application/fhir+json`, and the OAS example wraps the resource in a top-level `resource` key.

| Topic | Detail |
|---|---|
| `category` | A `PatientFlagCategory` coding (`NRAF`) and an `RA-AdjustmentCategory` code, such as `003` "Requires specific contact method" |
| `code` | A SNOMED CT (clinical terms) code, such as `719561001` "Requires contact via carer" |
| Other parts | An optional `Extension-FlagNotes` annotation, a `contained` `Provenance` and a `subject.reference` to the PDS patient |
| Success | `200` |
| Errors | `400` |

### POST /Condition

**Impairments** and **underlying conditions** are `Condition` resources, and this operation adds one of them. The body is `application/fhir+json`, with the same wrapper as `POST /Flag`.

| Topic | Detail |
|---|---|
| `category` | A `PatientFlagCategory` coding (`NRAF`) |
| `code` for an impairment | An `RA-ConditionCode` code, such as `7` "Mental health" |
| `code` for an underlying condition | A SNOMED code. The API does not validate it, so the calling system must |
| OAS examples | "Post supporting impairment for NRAF Flag" and "Post supporting underlying condition for NRAF Flag" |
| Success | `200` |
| Errors | `400` |

### DELETE /Flag/{ResourceID}

This operation deletes one supporting `Flag` (an adjustment) by its resource id. Send a `GET` first, to find the id and check that you hold the latest version of the flag.

| Topic | Detail |
|---|---|
| Path | `ResourceID` (required) |
| Query | `reason` (required) |
| Success | `204` |
| Errors | `400`, such as `Flag with given ID could not be found` or `DELETE on endpoint=/Flag requires an ID` |

### DELETE /Condition/{ResourceID}

This is the equivalent of `DELETE /Flag/{ResourceID}` for impairments and underlying conditions, with the same parameters and status codes.

### GET /ReferenceData

This operation returns the code lists that the API uses, as plain JSON keyed by flag category (`NRAF`, `CP-IS` and `FGM`). It needs `Content-Type: text/plain`. Take `reason` values and the impairment and adjustment codes from here instead of hard-coding them. The OAS warns that the endpoint "is under active development and is subject to change".

| Key under `NRAF` | Holds |
|---|---|
| `display` | The category name |
| `removalReason` | `Error`, `DoesntApply`, `BestInterest`, `PatientObjection` and `ProxyObjection` |
| `impairment` | Codes `1` to `10`, plus `12` ("Patient would prefer not to say") |
| `adjustmentCategory` | Categories `001` to `011`, each with its valid SNOMED `adjustment` codes |

### POST /BulkUpload

This operation uploads locally collected flags in bulk, and currently supports the RA Flag only. NHS England expects suppliers to upload all their locally collected RA Flags before they start to use the API.

The body is a text file with one JSON record on each line. The OAS instructions say to compress it with Gzip and then encode it as Base64, although some OAS request examples show plain JSON lines.

| Topic | Detail |
|---|---|
| Content type | The OAS header parameter requires `text/plain`, although it declares the request body as `application/fhir+json` |
| OAS request examples | Lines with and without display values, a line with notes and a best-interest summary, and an encoded multi-line file |
| `201` | All lines uploaded, with an empty body |
| `207` | Some lines uploaded. The body holds the failed lines, encoded the same way, each with an `error` key |
| `400` | The request failed entirely |
| Validation | The API does not check patients, so you must check every record against PDS first. Underlying condition codes are not validated either |
| Repeats | You can post the whole file again, because the API ignores duplicates |
| Concurrency | Parallel requests can finish in any order. Keep all records for a patient in one file, or send files one at a time |

Bulk upload is application-restricted by nature, and that access [needs justification at onboarding](governance-and-onboarding.md#application-restricted-signed-jwt).

## Recommended read approaches

Both approaches use `GET /PatientFlag`. Empty lists after an indicator read do not mean that no adjustments are on record. A typical client reads the indicators first, then fetches the detail for a chosen category when a user needs it.

| Approach | Call | Returns | Use it for | Role-based access (RBAC) activity |
|---|---|---|---|---|
| Indicator read: does a flag exist? | Without `code` | One indicator `Flag` for each active category | A "this patient has a Reasonable Adjustment flag" banner | **B0264** |
| Detail read: what are the adjustments? | With `code`, such as `code=NRAF` | The indicator plus all supporting `Condition` and `Flag` resources | Showing the flag details | **B0257** and **B0380** |

[Governance and onboarding](governance-and-onboarding.md#user-restricted-recommended) explains what each RBAC activity code grants.

## Data model and codes

The [data model](data-model.md) covers the resources, profiles, code systems and mapping in full. These facts come from the NHS England standard:

- The indicator `Flag` asserts SNOMED **`1326341000000105`** automatically. See the [well-known SNOMED codes](data-model.md#well-known-snomed-codes).
- **Impairments are optional**, because a patient may choose "prefer not to say" (impairment code `12`).
- **Adjustments** use categorised SNOMED CT codes. They include Accessible Information Standard codes and more than 200 language codes for the primary language. Each can have up to **5000 characters** of supporting comment.
- Where no suitable adjustment code exists, use SNOMED **`1108111000000107`**.
- **Underlying conditions** use the `England-Condition-Flag` profile.
- The December 2025 standard [changed the consent basis](governance-and-onboarding.md#the-dapb4019-mandate) from explicit to implied consent.

## Error model

The API returns errors as a FHIR **`OperationOutcome`** resource. Each `issue` has a `severity`, a FHIR `code`, a `details.coding` from the Spine error and warning code system, and a readable `diagnostics` string.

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

These Spine error codes appear in the OAS or the sandbox. The `STU3` in the system URI belongs to the code system only, and the API itself is R4.

| Spine code | Source | Example diagnostics |
|---|---|---|
| `MISSING_QUERY_PARAMETER` | OAS | `Required query string parameter missing - patient` |
| `INVALID_REQUEST` | OAS | `DELETE on endpoint=/Flag requires an ID` |
| `RESOURCE_NOT_FOUND` | OAS | `Flag with given ID could not be found` |
| `MISSING_OR_INVALID_HEADER` | OAS (bulk upload), seen live | `'x-user-id' header missing or invalid` |
| `MISSING_REQUEST_BODY` | OAS (bulk upload) | `Post method must include request body` |
| `INVALID_REQUEST_BODY` | OAS (bulk upload), seen live | `field: id - error: Field required` |
| `INVALID_QUERY_PARAMETER` | Seen live | `Parameter 'patient' is not a valid NHS number` |

| HTTP status | Meaning |
|---|---|
| `400` | A client or validation error. On INT, also a missing calling-system attribute, even when the `GET` is otherwise correct |
| `404` | A wrong method on `/BulkUpload`. The response has no body |
| `422` | A business-logic failure on `POST /PatientFlag` |
| `207` | Partial success on `POST /BulkUpload` |

The POC client calls `response.raise_for_status()` before it returns the parsed JSON. A 4xx or 5xx status raises `requests.HTTPError`, and so does a redirect, so only a 2xx body can reach the caller as an `OperationOutcome`.

## Operational semantics

- **You cannot update an individual supporting resource.** To change an adjustment, impairment or underlying condition, **delete it and create it again**. The API has no `PUT` or `PATCH`.
- **Deleting a flag also deletes** all its supporting resources.
- **Every delete needs a removal reason** in the `reason` query parameter.
- **The OAS recommends at least three retries** for a transient error. The POC client makes one attempt, so pass in a `requests.Session` with retries if you need them.

## Sandbox: what it can and cannot prove

The open sandbox needs no onboarding, and it can prove the read chain and the mapping between FHIR and internal JSON. It proves little about real data, security or business rules.

| Topic | What the sandbox does | What that leaves unproven |
|---|---|---|
| Access | Needs no OAuth token, but needs the OAS context headers. It returns `400 MISSING_OR_INVALID_HEADER` if you omit any one of them (seen live) | CIS2, RBAC and the calling-system attribute, which apply at INT and Production |
| Data | Returns canned scenarios | How the API behaves with your data |
| Resource ids | Can change between captures. The live ids differ from those in the captured fixture (seen live) | Nothing, but **never assert on ids** from the sandbox |
| Writes | Validates the create body and returns `201`, `400` or `422`, but stores nothing | Persistence, and reading back what you wrote |
| Structure | Accepts the converter's create Bundle with **HTTP 201**, when the record has [the provenance it needs](data-model.md#what-the-sandbox-needs-beyond-the-converter) | Full conformance to the England profiles. That needs the HL7 FHIR validator with the Patient Flag and UK Core packages, and end-to-end tests against **INT** |
| Errors | Returns `400` for a missing or invalid `patient`, an unknown `code`, a missing header or an invalid body (seen live) | Other errors, and malformed Bundles in responses. Offline fixtures and unit tests cover those |

### Sandbox test patients

These NHS England test numbers return data in the sandbox (seen live). Other valid numbers can return an empty Bundle.

| NHS number | Without `code` | With `code` |
|---|---|---|
| `9449306753` | NRAF indicator | `NRAF` returns the full record. `FGM` and `CP-IS` return an empty Bundle |
| `9694201438` | FGM and NRAF indicators | `NRAF` returns the full record, and `FGM` returns the indicator |
| `9449308853` | CP-IS indicator | `CP-IS` returns the indicator and a `CarePlan` |

## POC simplifications vs production

| Aspect | POC (this repository) | Production requirement |
|---|---|---|
| Operations | `GET /PatientFlag` only | All the create, delete and bulk operations above |
| Auth | None, on the open sandbox | OAuth 2.0: CIS2 user-restricted (recommended) or signed-JWT application-restricted. See [authentication](governance-and-onboarding.md#authentication-and-authorisation) |
| Identity headers | Placeholder `UserContext`, including `x-user-role` and `x-org-code` | The OAS header set from the CIS2 session, plus a bearer token |
| Categories converted | `NRAF` only. The converter skips `FGM` and `CP-IS` resources, and refuses a [Bundle about another flag type](data-model.md#why-the-converter-skips-fgm-and-cp-is-resources) | All categories in scope for the use case |
| Retries | None | No fixed requirement, but the OAS recommends at least three retries before you fail the transaction |
| Onboarding | None for the open sandbox | All the [governance gates](governance-and-onboarding.md#governance-gates-before-production-checklist) |
