---
type: explanation
audience: Developers and architects reviewing or extending the proof of concept, to see how it fits together and what production would add
---

# Architecture

This proof of concept (POC) converts the Reasonable Adjustment Flag between NHS England's Patient Flags Service and a simplified internal JSON shape. The service uses FHIR R4 (health data exchange standard).

The design is small, stateless and layered by intention. It also isolates the parts that a production version would need to extend, such as authentication.

## Components

| Component | Module | Responsibility | Nature |
|-----------|--------|----------------|--------|
| FHIR -> internal | [`fhir_to_internal.py`](../src/patient_flag/fhir_to_internal.py) | Convert a `GET /PatientFlag` `searchset` Bundle into internal JSON (read path) | Pure, stateless |
| internal -> FHIR | [`internal_to_fhir.py`](../src/patient_flag/internal_to_fhir.py) | Build an England-profiled `transaction` Bundle from internal JSON (write path) | Stateless. Generates a Bundle id, and a `recorded` time when the provenance has none |
| Code systems | [`codes.py`](../src/patient_flag/codes.py) | Single source of code systems, England profiles and category codes | Constants |
| Internal model | [`models.py`](../src/patient_flag/models.py) | Typed contract (`TypedDict` classes) for the internal shape | Types |
| NHS number check | [`nhs.py`](../src/patient_flag/nhs.py) | Validate the length, digits and modulus-11 check digit. The HTTP harness and the write converter call it | Pure, stateless |
| HTTP client | [`client.py`](../src/patient_flag/client.py) | Read-only `GET /PatientFlag`, with the marked authentication seam | Stateless, read-only |
| Environment/headers | [`config.py`](../src/patient_flag/config.py) | Base URL for each environment, and the NHS context headers | Config |
| HTTP harness | [`api.py`](../src/patient_flag/api.py) | FastAPI service for the read chain, with error mapping that hides patient data | Stateless |
| CLI | [`cli.py`](../src/patient_flag/cli.py) | NHS number in, internal JSON out, with an offline file mode | Stateless |

## Data flow

![The CLI and the HTTP harness call the Patient Flags Service through the client and convert the Bundle that comes back. Separately, the write converter turns internal JSON into a transaction Bundle that the package never sends.](assets/data-flow.png)

The read path starts from the CLI, the HTTP harness or your own code. The client fetches a `searchset` Bundle, and `fhir_bundle_to_internal()` turns it into internal JSON.

The write path is a library function only, with no CLI command or HTTP endpoint. `internal_to_fhir_bundle()` builds a `transaction` Bundle that is ready to POST, and the package stops there. See the [data model](data-model.md) for the full mapping.

## Deliberate seams

The POC isolates the parts that a production version would replace or extend, so that work adds to the code and does not rewrite it:

- **The authentication seam is in `client.py`.** The client sends only NHS context headers to the open sandbox, and a comment marks where to add an `Authorization` token. For INT (the integration test environment) and Production, a token broker would sit there, for the CIS2 (NHS staff sign-in) user-restricted flow or the signed-JWT (system sign-in) application-restricted flow. The client also refuses to send placeholder identity headers outside the sandbox.
- **Environment selection is in `config.py`.** It holds the sandbox, INT and Production base URLs and the context headers, separate from the converter logic.
- **The internal-model contract is in `models.py`.** It defines the internal shape as a typed contract, so consumers and any later version share it.

## Healthcare non-functional concerns

- **Patient-identifiable data stays out of the HTTP harness's error responses and logs.** It maps upstream failures to generic messages and logs only a status code or exception type. It also redacts NHS numbers from access logs. Keep this rule in any production version. The [security policy](../SECURITY.md#handling-of-patient-data) gives the limits, including what the CLI prints.
- **The NHS number is in the request path.** The harness uses `/patient-flag/{nhs_number}`, which is acceptable here only because the sandbox data is synthetic. A production design should prefer the identifier in a request body or header. It should also ensure that every log, proxy and tracing tool redacts the identifier.
- **The HTTP harness checks the modulus-11 check digit of each NHS number**, not just its length, so it rejects transposition typos. The write converter checks it too, but the CLI, the client and the read converter do not.
- **Each upstream request carries a fresh `X-Request-ID`**, to correlate calls.
- **A change is a delete followed by a create.** The OpenAPI specification (OAS) gives no way to update an individual supporting resource, so a production write flow must be idempotent (safe to repeat). A repeated `POST /PatientFlag` [merges into the existing flag](api-reference.md#post-patientflag), but the OAS does not say what a repeated `POST /Flag` or `POST /Condition` does, so allow for duplicates. The POC has no write flow, so this hazard remains open.

## What is proven now versus what production requires

This repository proves:

- the full read chain, end to end against the open-access sandbox
- the create payload, which [round-trips](data-model.md#round-trip-guarantee-and-its-limits) through the read converter and matches the shape of the official OAS create example. The **sandbox accepts it with HTTP 201**
- refusal of a reply that is incomplete, unreadable or about another patient, in offline tests
- classification of NRAF parts by structure, which correctly skips Female Genital Mutilation (FGM) and Child Protection - Information Sharing (CP-IS) resources in an unfiltered response

Production also requires these, which are out of scope here:

- authentication and authorisation (CIS2 or signed JWT)
- persisted writes against INT and Production
- a check of full conformance to the England profiles
- the [governance gates](governance-and-onboarding.md#governance-gates-before-production-checklist), which include a Connection Agreement, data protection and clinical safety work, and penetration testing
