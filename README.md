# NHS Patient Flags: Reasonable Adjustment Flag (NRAF) — FHIR R4 to internal JSON converter (POC)

[![CI](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml/badge.svg)](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml)
[![Coverage](.github/badges/coverage.svg)](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](pyproject.toml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-blue)](https://mypy-lang.org/)

This project converts a patient's **Reasonable Adjustment (RA) Flag** between
the NHS England **Patient Flags Service - FHIR API** (FHIR R4, UK Core based)
and a simplified internal JSON shape, in both directions, so that a health or
care system can read RA Flags from, and prepare RA Flag records for, the National
Care Records Service (NCRS) without working in raw FHIR. The Reasonable
Adjustment Flag (category `NRAF`) is one of the flags the Patient Flags Service
carries, alongside Female Genital Mutilation (FGM) and Child Protection -
Information Sharing (CP-IS). The driver is **DAPB4019**: the Information
Standards Notice published under section 250 of the Health and Social Care Act
2012 makes recording, sharing and reading the Reasonable Adjustment Digital Flag
(RADF) **mandatory** for all NHS and publicly funded health and social care
providers in England, with full compliance required by **30 September 2026**.

> **Status: proof of concept.** Built to prove the integration end to end.
> The **read path runs today** against the open-access NHS sandbox with zero
> onboarding paperwork. The **write path's create payload is accepted by the
> sandbox (HTTP 201)** — that is *structural* acceptance against the live API
> (required fields and shape), **not** full England-profile conformance — and the
> sandbox is stateless, so nothing is persisted. Real, persisted writes and full
> conformance validation need an authenticated INT or Production environment plus
> the onboarding gates set out in
> [`docs/governance-and-onboarding.md`](docs/governance-and-onboarding.md).

## Contents

- [Documentation](#documentation)
- [Background](#background)
- [Feature overview](#feature-overview)
- [Install](#install)
- [Usage](#usage)
  - [CLI: `ra-flag`](#cli-ra-flag)
  - [HTTP service: `ra-flag-api`](#http-service-ra-flag-api)
  - [As a library](#as-a-library)
- [Testing and coverage](#testing-and-coverage)
- [Project layout](#project-layout)
- [Environments](#environments)
- [References](#references)
- [Acknowledgements](#acknowledgements)
- [Project meta](#project-meta)

## Documentation

Deep documentation lives under [`docs/`](docs/). Start here:

| Document | What it covers |
|----------|----------------|
| [docs/api-reference.md](docs/api-reference.md) | Precise reference for the Patient Flags Service - FHIR API: every path and operation, headers, query parameters, response and error model, and operational semantics (no individual update, delete-then-create, the INT calling-system requirement). Derived from the OpenAPI spec and cross-checked against the client code. |
| [docs/data-model.md](docs/data-model.md) | The NRAF data model and the exact FHIR Bundle <-> internal JSON mapping this converter applies in both directions, including the England R4 profiles, SNOMED CT coding and provenance handling. |
| [docs/governance-and-onboarding.md](docs/governance-and-onboarding.md) | The non-code route to production: the DAPB4019 mandate, provider versus supplier responsibilities, authentication modes (CIS2 user-restricted, signed-JWT application-restricted), and the onboarding gates (ODS code, DSPT, DCB0129/DCB0160 clinical safety, DPIA, Connection Agreement, conformance and penetration testing). |
| [docs/architecture.md](docs/architecture.md) | The POC architecture: components, data flow, the deliberate seams (authentication, environment, internal model) and healthcare non-functionals, and what is proven today versus what production requires. |

## Background

The RA Flag is a national record held on the NCRS. It is delivered through the
consolidated **Patient Flags Service - FHIR API** (FHIR R4), which carries three
flag categories: the National Reasonable Adjustments Flag (NRAF), Female Genital
Mutilation (FGM) and Child Protection - Information Sharing (CP-IS). RA and FGM
support both access and update; CP-IS is access-only. The legacy STU3
"Reasonable Adjustment Flag - FHIR API" is retired and superseded, and the
associated legacy servers were decommissioned in March 2026; this project
targets the current FHIR R4 service only.

The genuinely hard parts of an integration are the governance gates (CIS2
authentication, DCB0129 clinical safety, DSPT, technical conformance), **not**
the JSON <-> FHIR transformation. This POC proves out the transformation and the
read contract, and documents the governance route separately in
[`docs/governance-and-onboarding.md`](docs/governance-and-onboarding.md).

## Feature overview

The converter works in both directions:

```
  read   GET /PatientFlag ──▶ fhir_bundle_to_internal()  ──▶ internal JSON
         (FHIR searchset      (fhir_to_internal.py)
          Bundle)

  write  internal JSON    ──▶ internal_to_fhir_bundle()  ──▶ FHIR transaction
                              (internal_to_fhir.py)           Bundle (ready to POST)
```

- **FHIR to internal (read):** take the FHIR `searchset` Bundle returned by
  `GET /PatientFlag` and flatten it into internal JSON: a flag summary plus typed
  lists of adjustments, impairments and conditions. `flag.present` is the
  meaningful "is there a reasonable adjustment recorded?" signal.
- **Internal to FHIR (write):** take an internal RA record and build an
  England-profiled FHIR **transaction** Bundle, ready to POST. Only `nhsNumber`
  is required; everything else is optional.

The two directions **round-trip**: converting a Bundle built from an internal
record reproduces the original clinical content (NHS number, adjustments,
impairments, conditions, flag notes). Provenance (who recorded it, on behalf of
which organisation, and when) is preserved on every element in both directions.
For the full mapping, including England R4 profiles and SNOMED CT coding, see
[`docs/data-model.md`](docs/data-model.md).

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Requires Python 3.10 or later.

## Usage

### CLI: `ra-flag`

The `ra-flag` console script reads an RA Flag for an NHS number and prints the
converted internal JSON.

```bash
# Live sandbox read (open access, no credentials):
ra-flag 9449306753                 # or: python -m patient_flag.cli 9449306753

# Offline — convert a saved Bundle, no network:
ra-flag --from-file tests/fixtures/nraf_bundle.json

# Show the raw FHIR Bundle and the converted output side by side:
ra-flag 9449306753 --raw

# Different flag category (default is NRAF):
ra-flag 9449306753 --code FGM
```

You must supply either an NHS number or `--from-file`. If the upstream service
returns a FHIR `OperationOutcome` (an error), the CLI prints it to stderr and
exits non-zero.

### HTTP service: `ra-flag-api`

The `ra-flag-api` console script starts a thin FastAPI service that wraps the
read path, so you can exercise the whole chain (sandbox call -> FHIR ->
internal JSON) from a browser, curl or Postman. It binds to
`http://127.0.0.1:8000`. It is a deliberately simple, stateless HTTP shape, so
the local test harness doubles as a reference for a production service.

```bash
ra-flag-api            # or: python -m patient_flag.api
```

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/healthz` | Liveness probe; reports the upstream environment label (`sandbox`, `integration`, `production` or `other`), not the full URL. |
| GET | `/patient-flag/{nhs_number}` | Converted internal RA-flag JSON for a patient. Optional `?code=` query parameter selects the flag category (one of `NRAF`, `FGM`, `CP-IS`); defaults to `NRAF`. |
| GET | `/docs` | Swagger UI, to try the endpoints in the browser. |

```bash
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/patient-flag/9449306753
```

Error mapping: an NHS number that is not 10 digits, or an unknown `code`, returns
`422`; an upstream `OperationOutcome` or non-2xx response returns `502`; an
upstream network failure or timeout returns `504`. The service never echoes
upstream detail (which may contain patient-identifiable data) to the caller;
detail is logged server-side only, and the access logs redact 10-digit NHS
numbers.

### As a library

The package exports the two converter functions and the read client:

```python
from patient_flag import (
    PatientFlagsClient,
    fhir_bundle_to_internal,
    internal_to_fhir_bundle,
)

# Read: sandbox call -> FHIR Bundle -> internal JSON
client = PatientFlagsClient()
bundle = client.get_patient_flags("9449306753", code="NRAF")
internal = fhir_bundle_to_internal(bundle)

# Write: internal record -> FHIR transaction Bundle (build only;
# submission is out of scope for the stateless sandbox)
transaction_bundle = internal_to_fhir_bundle({
    "nhsNumber": "9449306753",
    "adjustments": [{
        "categoryCode": "001",
        "code": {"system": "https://snomed.info/sct", "code": "520491000000109"},
    }],
})
```

See [`examples/`](examples/) for both directions with real input and output
files, all regenerated from the live code by `python examples/generate_examples.py`.

## Testing and coverage

```bash
ruff check .        # lint
mypy                # static type checking (src/patient_flag)
pytest              # tests + coverage
```

The default suite is **fully offline and CI-safe**: sandbox calls are mocked, and
the fixtures are a real captured sandbox response plus the official OAS example.
Coverage is enforced at **>= 80%** (`--cov-fail-under=80`); the current total is
**~97%** across the offline suite (plus the live sandbox tests, run separately).

| Suite | Covers |
|-------|--------|
| `test_fhir_to_internal.py` | FHIR -> internal against the captured sandbox Bundle |
| `test_oas_example.py` | FHIR -> internal against the official OAS example |
| `test_internal_to_fhir.py` | internal -> FHIR transaction Bundle shape |
| `test_round_trip.py` | internal -> FHIR -> internal preserves clinical content |
| `test_client.py` | request shape + required NHS context headers |
| `test_api.py` | HTTP service happy path, validation and error mapping |
| `test_cli.py` | CLI entry point (file and live modes) |
| `test_sandbox_live.py` | live NHS sandbox: read chain + create payload accepted (HTTP 201) |

The live `test_sandbox_live.py` tests make real network calls to the open NHS
sandbox and are marked `sandbox`, so they are **deselected from the default
`pytest` run**. CI runs them in a dedicated **NHS sandbox validity** job, so every
change is checked against the live API:

```bash
pytest -m sandbox --no-cov   # run the live sandbox checks explicitly
```

## Project layout

```
src/patient_flag/
  config.py             env base URLs + required NHS context headers
  codes.py              flag category + SNOMED CT code constants
  client.py             read-only GET /PatientFlag client (auth-injection seam marked)
  fhir_to_internal.py   FHIR Bundle -> internal JSON   (read path)
  internal_to_fhir.py   internal JSON -> FHIR Bundle   (write path)
  models.py             internal record shapes
  cli.py                ra-flag console script: NHS number in -> internal JSON out
  api.py                ra-flag-api console script: local FastAPI harness
examples/
  fhir_to_internal/     FHIR in -> internal JSON out  (input + output)
  internal_to_fhir/     internal JSON in -> FHIR out  (input + output)
  generate_examples.py  regenerates the above from live code
tests/
  fixtures/             captured sandbox response + OAS example Bundle
docs/                   deep documentation (see the Documentation section above)
reference/
  patient-flags-api-oas.json   the Patient Flags API OpenAPI spec (source of truth)
```

## Environments

| Env | Base URL | Auth |
|-----|----------|------|
| Sandbox | `https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4` | None (open access, stateless, canned scenarios) |
| INT | `https://int.api.service.nhs.uk/patient-flags-api/FHIR/R4` | Enforced (CIS2 or signed-JWT); also requires an app-level calling-system attribute, or GET calls fail with HTTP 400 |
| Production | `https://api.service.nhs.uk/patient-flags-api/FHIR/R4` | Live NCRS; onboarding required |

The sandbox needs no OAuth, but it does expect a set of NHS context headers
(user, role and organisation identity); these are sent by `config.UserContext`
with sandbox-acceptable placeholders. In INT and Production they are populated
from the authenticated CIS2 session, and an `Authorization: Bearer` token is
injected at the seam marked in `client.py`. The full authentication model and
the onboarding gates are documented in
[`docs/governance-and-onboarding.md`](docs/governance-and-onboarding.md).

The sandbox proves **read correctness, the transformation, and that the write
create payload is accepted (HTTP 201)** — but not persistence, full profile
conformance, authentication or business rules, and it returns canned data with
per-call randomised ids. For exactly what it can and cannot prove, see
[`docs/api-reference.md`](docs/api-reference.md#sandbox-what-it-can-and-cannot-prove).

## References

- [docs/api-reference.md](docs/api-reference.md) — Patient Flags Service - FHIR API reference
- [docs/data-model.md](docs/data-model.md) — RA Flag data model and FHIR <-> internal mapping
- [docs/governance-and-onboarding.md](docs/governance-and-onboarding.md) — mandate, governance and onboarding
- [docs/architecture.md](docs/architecture.md) — POC architecture and what production requires
- Patient Flags API OpenAPI spec — [`reference/patient-flags-api-oas.json`](reference/patient-flags-api-oas.json) (see [`reference/NOTICE.md`](reference/NOTICE.md) for provenance)
- NHS England — Patient Flags Service - FHIR API; Patient Flag Implementation Guide (Simplifier); DAPB4019 Information Standards Notice

## Acknowledgements

This project is built on the **Patient Flags Service - FHIR API**, designed and
published by **NHS England** as part of the NHS England developer platform
(<https://digital.nhs.uk/developer>). All credit for the API, its FHIR R4
profiles, the UK Core and England code systems, the Reasonable Adjustment Digital
Flag standard (DAPB4019) and the open-access sandbox belongs to NHS England.

The OpenAPI specification vendored at
[`reference/patient-flags-api-oas.json`](reference/patient-flags-api-oas.json) is
NHS England's published artefact, included unmodified for reference under the
terms described in [`reference/NOTICE.md`](reference/NOTICE.md). It is not covered
by this repository's MIT licence.

This project also relies on open healthcare standards and tools from
[HL7 FHIR](https://www.hl7.org/fhir/), [SNOMED CT](https://www.snomed.org/) and
[NHS England UK Core](https://simplifier.net/hl7fhirukcorer4).

This is an **independent, unofficial** proof of concept. It is not affiliated
with, endorsed by, or supported by NHS England.

## Project meta

This is a personal, best-endeavours proof of concept, shared **as-is** under the
MIT licence for reference and **forking**. It is **not accepting contributions,
issues or pull requests** — if you want to build on it, please fork it. There is
no expectation of support or maintenance; it is simply one developer giving back
what they have learned.

- [LICENSE](LICENSE) — MIT
- [CONTRIBUTING.md](CONTRIBUTING.md) — using and forking this project (not accepting contributions)
- [SECURITY.md](SECURITY.md) — security posture and reporting
