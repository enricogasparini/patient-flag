# Architecture

This document describes the architecture of the proof of concept: a converter
between NHS England's Patient Flags Service (FHIR R4) Reasonable Adjustment Flag
and a simplified internal JSON representation. It is intentionally small,
stateless and layered, and it isolates the parts that a production implementation
would need to extend.

## Components

| Component | Module | Responsibility | Nature |
|-----------|--------|----------------|--------|
| FHIR -> internal | [`fhir_to_internal.py`](../src/patient_flag/fhir_to_internal.py) | Convert a `GET /PatientFlag` `searchset` Bundle into internal JSON (read path) | Pure, stateless |
| internal -> FHIR | [`internal_to_fhir.py`](../src/patient_flag/internal_to_fhir.py) | Build an England-profiled `transaction` Bundle from internal JSON (write path) | Pure, stateless |
| Code systems | [`codes.py`](../src/patient_flag/codes.py) | Single source of code systems, England profiles and category codes | Constants |
| Internal model | [`models.py`](../src/patient_flag/models.py) | Typed contract (`TypedDict`s) for the internal representation | Types |
| HTTP client | [`client.py`](../src/patient_flag/client.py) | Read-only `GET /PatientFlag`; carries the marked authentication seam | Stateless, read-only |
| Environment/headers | [`config.py`](../src/patient_flag/config.py) | Per-environment base URLs and NHS context headers | Config |
| HTTP harness | [`api.py`](../src/patient_flag/api.py) | FastAPI service exposing the read chain; PII-redacting error mapping | Stateless |
| CLI | [`cli.py`](../src/patient_flag/cli.py) | NHS number in, internal JSON out; offline file mode | Stateless |

## Data flow

```
  read   GET /PatientFlag ──▶ client.py ──▶ fhir_bundle_to_internal() ──▶ internal JSON
         (FHIR searchset Bundle)            (fhir_to_internal.py)

  write  internal JSON ──▶ internal_to_fhir_bundle() ──▶ FHIR transaction Bundle
                           (internal_to_fhir.py)          (ready to POST; accepted HTTP 201)
```

The two directions round-trip: converting a Bundle built from an internal record
reproduces the original clinical content. See [`data-model.md`](./data-model.md)
for the full mapping.

## Deliberate seams

The POC isolates the parts a production implementation would replace or extend, so
that work is additive rather than a rewrite:

- **Authentication seam** — `client.py` sends only NHS context headers against the
  open sandbox and marks exactly where an `Authorization` token would be injected.
  Against INT/Production this is where a token broker (CIS2 user-restricted, or a
  signed-JWT application-restricted flow) would sit. The client also refuses to
  send placeholder identity headers to non-sandbox environments.
- **Environment selection** — `config.py` holds the sandbox, INT and production
  base URLs and the context headers, separated from the converter logic.
- **Internal-model contract** — `models.py` defines the internal representation as
  a typed contract, so consumers and any future implementation share one shape.

## Healthcare non-functional concerns

- **No patient-identifiable data in logs or error responses.** The HTTP harness
  maps upstream failures to generic messages and logs detail server-side only, and
  it redacts NHS numbers from access logs (`api.py`). Carry this rule into any
  production implementation.
- **Identifier in the request path.** The HTTP harness places the NHS number in
  the URL path (`/patient-flag/{nhs_number}`), which is acceptable here only
  because the data is synthetic sandbox data; the access-log filter still redacts
  it. A production design should prefer the identifier in a request body or header
  and ensure it is redacted across every log, proxy and tracing surface.
- **NHS number validation.** Inbound NHS numbers are checked for the modulus-11
  check digit (`nhs.py`), not merely length, so transposition typos are rejected.
- **Correlation.** Each upstream request carries a fresh `X-Request-ID`.
- **Delete-then-create semantics.** The Patient Flags API has no update for an
  individual supporting resource; a change is a delete followed by a re-create.
  Any production write flow must handle this idempotently (a retried create can
  duplicate). The POC does not implement a write flow, so this is called out as a
  hazard rather than solved here.

## What is proven now versus what production requires

**Proven now (in this repository):**

- The full read chain end to end against the open-access sandbox.
- The write create payload: internal JSON to an England-profiled `transaction`
  Bundle, round-tripped against the read converter, matched to the official OAS
  create example, and **accepted by the sandbox with HTTP 201** (structure
  confirmed against the live API; the sandbox does not persist it).
- Structural classification of NRAF parts that correctly skips FGM/CP-IS resources
  in an unfiltered response.

**Required for production (not in scope here):**

- Authentication and authorisation (CIS2 / signed-JWT), persisted writes against
  INT/Production, full England-profile conformance validation, and the governance
  gates (DSPT, clinical safety, DPIA, connection agreement, penetration testing).

These are described in [`governance-and-onboarding.md`](./governance-and-onboarding.md).
