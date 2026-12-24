<!--
type: explanation
audience: Developers and architects integrating with the NHS Patient Flags Service, to decide whether to fork this converter and to install and run it
-->

# NHS Patient Flags: Reasonable Adjustment Flag (NRAF) FHIR R4 and internal JSON converter (POC)

[![CI](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml/badge.svg)](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml)
[![Coverage](.github/badges/coverage.svg)](https://github.com/enricogasparini/patient-flag/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](pyproject.toml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-blue)](https://mypy-lang.org/)

This project converts a patient's **Reasonable Adjustment (RA) Flag** between NHS England's FHIR (health data exchange standard) format and a simplified internal JSON shape, in both directions. The flag records the changes a patient needs to use a service, such as written communication.

With the converter, a health or care system can read RA Flags from the National Care Records Service (NCRS) without working in raw FHIR. The system can also prepare RA Flag records for the NCRS.

The FHIR side is the NHS England **Patient Flags Service - FHIR API** (FHIR R4, based on UK Core, the UK's shared FHIR profiles).

Under the **DAPB4019** standard, recording, sharing and reading the flag is **mandatory** for all NHS and publicly funded health and social care providers in England. The deadline for full compliance is **30 September 2026**. See [the mandate](docs/governance-and-onboarding.md#the-dapb4019-mandate).

> **Status: proof of concept (POC).** Its purpose is to prove the integration end to end.
>
> - The **read path runs today** against the open-access NHS sandbox, with no onboarding paperwork.
> - The sandbox **accepts the create payload from the write path (HTTP 201)**. That confirms its required fields and shape against the live API. It does not confirm full conformance to the England profiles.
> - The sandbox is stateless, so it stores nothing. Persisted writes and full conformance checks need an authenticated INT (integration test) or Production environment, plus the [onboarding gates](docs/governance-and-onboarding.md#governance-gates-before-production-checklist).

## Contents

- [Documentation](#documentation)
- [Background](#background)
- [Feature overview](#feature-overview)
- [Install](#install)
- [Usage](#usage)
  - [CLI: `ra-flag`](#cli-ra-flag)
  - [HTTP service: `ra-flag-api`](#http-service-ra-flag-api)
  - [As a library](#as-a-library)
- [Limits to know before you rely on it](#limits-to-know-before-you-rely-on-it)
- [Fix common problems](#fix-common-problems)
- [Testing and coverage](#testing-and-coverage)
- [Project layout](#project-layout)
- [Environments](#environments)
- [References](#references)
- [Acknowledgements](#acknowledgements)
- [Project meta](#project-meta)

## Documentation

| Document | Use it to |
|----------|-----------|
| [Architecture](docs/architecture.md) | See the components, the data flow, the seams left for production, and what the POC has and has not proved |
| [API reference](docs/api-reference.md) | Look up each Patient Flags API path, header, query parameter, response and error |
| [Data model](docs/data-model.md) | Look up the exact mapping between the FHIR Bundle and the internal JSON, including profiles, SNOMED CT (clinical terms) coding and provenance |
| [Governance and onboarding](docs/governance-and-onboarding.md) | Plan the non-code route to production: the mandate, authentication modes and onboarding gates |
| [Worked examples](examples/README.md) | Compare real input and output files for both directions |
| [Using and forking](CONTRIBUTING.md) | Run the checks in your own fork |
| [Security policy](SECURITY.md) | See how the project handles patient data, and report a vulnerability |
| [Notice for vendored material](reference/NOTICE.md) | Check who owns the OpenAPI specification in this repository |

## Background

The RA Flag is a national record that the NCRS holds. The Patient Flags Service carries it as category `NRAF` (National Reasonable Adjustments Flag), alongside two others:

- Female Genital Mutilation (FGM)
- Child Protection - Information Sharing (CP-IS)

The [category table](docs/api-reference.md#flag-categories) shows which categories a system can update. This project targets the current FHIR R4 service only. That service supersedes the [retired](docs/api-reference.md#scope-and-status) "Reasonable Adjustment Flag - FHIR API", which used STU3 (an older FHIR version).

The hard part of an integration is governance, such as CIS2 (NHS staff sign-in) authentication, DCB0129 (manufacturer clinical safety standard), the DSPT (data security toolkit) and technical conformance. Converting between JSON and FHIR is the easier part. This POC proves the conversion and the read contract, and documents the [governance route](docs/governance-and-onboarding.md) separately.

## Feature overview

The converter works in both directions, and the [architecture](docs/architecture.md#data-flow) has a diagram of the flow.

- **FHIR to internal (read):** `fhir_bundle_to_internal()` takes the FHIR `searchset` Bundle that `GET /PatientFlag` returns. It produces a flag summary plus typed lists of adjustments, impairments and conditions. `flag.present` answers the question "is there a reasonable adjustment recorded?". Read `flag.status` too, because an inactive flag also gives `present: true`.
- **Internal to FHIR (write):** `internal_to_fhir_bundle()` takes an internal RA record and builds a FHIR **transaction** Bundle (a set of resources sent together) that follows the England profiles. The function needs only `nhsNumber`, but the sandbox rejects a create without [provenance](#limits-to-know-before-you-rely-on-it).

The converter **round-trips**, so converting a Bundle built from an internal record reproduces its clinical content, apart from the [losses listed below](#limits-to-know-before-you-rely-on-it). Provenance (who recorded an element, for which organisation, and when) stays with each element in both directions. The [data model](docs/data-model.md#round-trip-guarantee-and-its-limits) lists in full what survives and what does not.

## Install

You need Python 3.10 or later. CI tests 3.10, 3.11 and 3.12.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

The `dev` extra adds the test, lint, type-check and audit tools. To run the converter alone, use `pip install -e .` instead.

## Usage

### CLI: `ra-flag`

The `ra-flag` command reads an RA Flag for an NHS number and prints the converted internal JSON.

```bash
# Live sandbox read (open access, no credentials):
ra-flag 9449306753                 # or: python -m patient_flag.cli 9449306753

# Offline: convert a saved Bundle, no network:
ra-flag --from-file tests/fixtures/nraf_bundle.json

# Show the raw FHIR Bundle, then the converted output:
ra-flag 9449306753 --raw
```

| Argument | Effect |
|----------|--------|
| `nhs_number` | The NHS number to look up in the sandbox. The CLI does not validate it, but refuses a Bundle about anyone else |
| `--from-file PATH` | Converts a saved Bundle and makes no network call. If you also give an NHS number, the Bundle must be a search result about that patient. On its own, it also reads a Bundle that the write converter built, such as `examples/internal_to_fhir/output.fhir.json` |
| `--code CODE` | The category to request, or that the search behind a saved file requested. Only `NRAF` is valid, and a lookup uses it by default. With `--from-file` there is no default, and the converter goes by the `self` link. Any other value stops the CLI with exit code 2 before it makes a call |
| `--raw` | Prints the raw Bundle before the converted JSON |

You must supply either an NHS number or `--from-file`. The CLI prints a one-line error to stderr and exits with code 1 when:

- the service returns a 3xx, 4xx or 5xx status
- the call times out or fails
- the response or saved file is a FHIR `OperationOutcome` (an error)
- the CLI cannot read the response or saved file, or part of the result is missing
- the Bundle is about another patient or another flag type

The error never includes the NHS number, the URL or the response body, even with `--raw`.

### HTTP service: `ra-flag-api`

The `ra-flag-api` command starts a thin, stateless FastAPI service around the read path. It is a local test harness that doubles as a reference for a production service. You can then try the whole chain from a browser, curl or Postman.

The service listens on `http://127.0.0.1:8000`, which `api.py` fixes in code, and always calls the sandbox.

```bash
ra-flag-api            # or: python -m patient_flag.api
```

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/healthz` | Liveness probe. Reports the upstream environment label (`sandbox`, `integration`, `production` or `other`), not the full URL |
| GET | `/patient-flag/{nhs_number}` | Converted internal JSON for a patient. The optional `code` query parameter accepts `NRAF` only, which is the default |
| GET | `/docs` | Swagger UI, to try the endpoints in the browser |

```bash
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/patient-flag/9449306753
```

| Status | Cause |
|--------|-------|
| `422` | The NHS number is not 10 digits, its check digit is wrong, or `code` is not `NRAF`. The service makes no upstream call |
| `502` | The upstream service returned an `OperationOutcome`, a non-2xx status, or a body that is not JSON. It also covers an incomplete or malformed Bundle, and one about another patient or flag type |
| `504` | The upstream service timed out, or the network failed |

The service has no authentication of its own, so keep it on the local machine. [Security policy](SECURITY.md#handling-of-patient-data) explains how it keeps patient data out of errors and access logs.

### As a library

The package exports the two converter functions and the read client, plus `UserContext`, `NRAF_CODE` and `SANDBOX_BASE_URL`:

```python
from patient_flag import (
    PatientFlagsClient,
    fhir_bundle_to_internal,
    internal_to_fhir_bundle,
)

# Read: sandbox call -> FHIR Bundle -> internal JSON
client = PatientFlagsClient()
bundle = client.get_patient_flags("9449306753", code="NRAF")
internal = fhir_bundle_to_internal(
    bundle, requested_code="NRAF", requested_nhs_number="9449306753"
)

# Write: internal record -> FHIR transaction Bundle (build only;
# submission is out of scope for the stateless sandbox)
transaction_bundle = internal_to_fhir_bundle({
    "nhsNumber": "9449306753",
    "adjustments": [{
        "categoryCode": "001",
        "code": {"system": "https://snomed.info/sct", "code": "520491000000109"},
    }],
    "provenance": {"recordedBy": "Dr Test", "organisation": "Test Practice"},
})
```

`PatientFlagsClient` takes all its settings as arguments. The project reads no environment variables or configuration files.

| Argument | Default | Purpose |
|----------|---------|---------|
| `base_url` | The sandbox URL | The environment to call. `config.py` also defines `INT_BASE_URL` and `PROD_BASE_URL` |
| `user_context` | Placeholder `UserContext` | The user, role and organisation headers. Any other environment needs a real context with `is_placeholder=False`, or the client raises `ValueError` |
| `timeout` | `20.0` | Seconds to wait for the service |
| `session` | A new `requests.Session` | Pass your own to add retries, because the client makes one attempt only |

## Limits to know before you rely on it

- **The converter reads `NRAF` only.** The CLI and the HTTP service refuse `FGM` and `CP-IS`, and the read converter raises `UnsupportedFlagTypeError` for a [Bundle about another flag type](docs/data-model.md#why-the-converter-skips-fgm-and-cp-is-resources). `flag.present: false` says nothing about those flags.
- **Tell the read converter which code you requested.** Pass `requested_code` to `fhir_bundle_to_internal()`, and it refuses any code except `NRAF`. Without it, the converter relies on the Bundle's `self` link. An `FGM` or `CP-IS` search can then read as `flag.present: false` if the link leaves out the code. The same limit applies to `--from-file` without `--code`.
- **Tell the read converter whose record you requested.** Pass `requested_nhs_number`, and it raises `PatientMismatchError` if any of the Bundle is about another patient. Without it, the converter can only check that the Bundle names one patient throughout.
- **An unfiltered read shows only whether the flag exists.** Without `code`, the service returns no supporting resources, so the adjustments, impairments and conditions are empty even when the patient has them. Request `code=NRAF` for the detail. The Python client leaves `code` out unless you pass it.
- **An incomplete record can look complete.** The converter checks that every part the indicator names is there. An indicator that [names no parts](docs/data-model.md#malformed-bundles) proves nothing about them.
- **Some clinical content is lost without an error.** The read converter drops `clinicalStatus`, so a condition that is no longer active looks active, and the write converter always writes `active`.
- **The sandbox rejects a create without provenance.** `internal_to_fhir_bundle()` builds the Bundle anyway, and the sandbox returns HTTP 400 (seen in the sandbox on 23 December 2026). Supply `recordedBy` and `organisation`, either for the whole record or for each part and the flag.
- **Nothing here sends a write.** The package builds the Bundle, and only the live tests post one, to the sandbox.
- **The package has no authentication.** The client marks where a token would go but does not add one, and INT and Production need one.

## Fix common problems

| Symptom | Cause | Fix |
|---------|-------|-----|
| `provide an NHS number or --from-file` | The CLI had neither | Pass one of them |
| `error: the service returned HTTP status 400` from `ra-flag` | The service rejected the request, such as when the NHS number is not valid (seen in the sandbox on 23 December 2026) | Check the 10 digits |
| `--code must be NRAF`, or a `422` that says `code must be NRAF` | You asked for a flag type that the converter cannot read | Leave `code` out, or use `NRAF` |
| `UnsupportedFlagTypeError`, or `the Bundle is about another flag type` | The Bundle came from a search for `FGM` or `CP-IS`, so it cannot show whether the patient has an RA Flag | Fetch the Bundle again with `code=NRAF` |
| `flag.present` is `false` | The patient has no RA Flag in the response | In the sandbox, use a [test number that returns one](docs/api-reference.md#sandbox-test-patients) |
| `ValueError: A real UserContext ... is required` | `base_url` points outside the sandbox with placeholder identity headers | Pass a `UserContext` built from the real session, with `is_placeholder=False` |
| `ValueError: The FHIR Bundle is malformed`, or `the input is not a readable FHIR Bundle` | The converter cannot read part of the Bundle, or [part of the result is missing](docs/data-model.md#malformed-bundles). The record would look complete when it is not | Fetch the Bundle again with `code=NRAF`. Do not treat it as "not present" |
| `PatientMismatchError`, or `the Bundle is about another patient` | The Bundle names a patient other than the one you requested, or more than one | Check the NHS number and fetch the Bundle again. Do not use the record |
| `the service returned HTTP status 302`, or another 3xx status | The address in `base_url` redirects. The client does not follow, because that would send the NHS number elsewhere | Correct `base_url` |
| `ValueError: Expected a FHIR Bundle resource` | The input to the read converter is another resource, often an `OperationOutcome` | Check `resourceType` before converting |
| `ValueError: internal input must include a valid 10-digit 'nhsNumber'` | The NHS number is missing or is not valid. Spaces and a wrong check digit both make it invalid | Correct `nhsNumber` |
| `ValueError: 'present' must be true or false` | `flag.present` is another value, such as `"false"` or `0` | Use a boolean, or leave it out |
| `ValueError: every adjustment must have a 'categoryCode'` | An adjustment has no category | Add the `RA-AdjustmentCategory` code |
| `ValueError: the record says that the flag is not 'present'` | The record has `flag.present: false`, but the write converter always builds an NRAF Flag | Do not write the record. To create a flag, leave `present` out |
| `ValueError: every adjustment, impairment and condition must have a 'code'` | A part of the record has no `code.code` | Add the code |
| `ValueError: a code system must be exactly ...` | A condition or impairment has a code system that only resembles `RA-ConditionCode` | Use the address in the message for an impairment, or the right system for a condition |
| HTTP 400 with `contained - error: Field required` when you post a Bundle | The record has no provenance (seen in the sandbox on 23 December 2026) | Add `recordedBy` and `organisation` |

## Testing and coverage

```bash
ruff check .        # lint
mypy                # static type checking (src/patient_flag)
pytest              # tests + coverage
```

The default suite is **fully offline and safe for CI**. It mocks the sandbox calls, and its fixtures are a captured sandbox response and the official example from the OpenAPI specification (OAS). `pytest` fails if coverage drops below **80%** (`--cov-fail-under=80`), and the offline suite covers about **99%**.

| Suite | Covers |
|-------|--------|
| `test_fhir_to_internal.py` | FHIR to internal, against the captured sandbox Bundle and edge cases |
| `test_oas_example.py` | FHIR to internal, against the official OAS example |
| `test_internal_to_fhir.py` | Shape of the FHIR transaction Bundle |
| `test_round_trip.py` | A record keeps its content after both conversions |
| `test_client.py` | Request shape, NHS context headers, the placeholder identity guard and redirects |
| `test_api.py` | HTTP service: happy path, validation, error mapping and log redaction |
| `test_cli.py` | CLI entry point, in file and live modes |
| `test_nhs.py` | NHS number check digit |
| `test_sandbox_live.py` | Live NHS sandbox: the read chain works, and the API accepts the create payload (HTTP 201) but rejects a Bundle without an `id`. A patient without a flag reads as "not present" |

The live tests make real network calls to the open NHS sandbox. They carry the `sandbox` marker, so the default `pytest` run **deselects them**:

```bash
pytest -m sandbox --no-cov   # run the live sandbox checks explicitly
```

GitHub Actions runs three jobs on each push to `main` and each pull request into it:

| Job | Checks |
|-----|--------|
| Lint, type-check & audit | `ruff`, `mypy` and an advisory `pip-audit` |
| Test | The offline suite on each supported Python version, and that the [worked examples](examples/README.md) match the code |
| NHS sandbox validity (live) | The live sandbox tests |

## Project layout

```
src/patient_flag/
  config.py             env base URLs + required NHS context headers
  codes.py              flag category + SNOMED CT code constants
  client.py             read-only GET /PatientFlag client (auth-injection seam marked)
  fhir_to_internal.py   FHIR Bundle -> internal JSON   (read path)
  internal_to_fhir.py   internal JSON -> FHIR Bundle   (write path)
  models.py             internal record shapes
  nhs.py                NHS number check-digit validation (used by api.py)
  cli.py                ra-flag console script: NHS number in -> internal JSON out
  api.py                ra-flag-api console script: local FastAPI harness
examples/
  fhir_to_internal/     FHIR in -> internal JSON out  (input + output)
  internal_to_fhir/     internal JSON in -> FHIR out  (input + output)
  generate_examples.py  regenerates the outputs above from live code
tests/
  fixtures/             captured sandbox response + OAS example Bundle
docs/                   deep documentation (see the Documentation section above)
reference/
  patient-flags-api-oas.json   the Patient Flags API OpenAPI spec (source of truth)
```

## Environments

NHS England runs the service as a sandbox, an integration environment (INT) and Production. The API reference lists their [base URLs and authentication](docs/api-reference.md#environments-and-base-urls).

The sandbox needs no OAuth, but it does expect NHS context headers for the user, role and organisation. `config.UserContext` sends them, with placeholder values that the sandbox accepts. In INT and Production those values come from the authenticated CIS2 session, and `client.py` marks where to add the `Authorization: Bearer` token.

The sandbox proves the read, the conversion and that the API accepts the create payload. It leaves [several things unproven](docs/api-reference.md#sandbox-what-it-can-and-cannot-prove), such as authentication and persistence.

## References

- The Patient Flags API OpenAPI specification is in [`reference/patient-flags-api-oas.json`](reference/patient-flags-api-oas.json).
- NHS England publishes the Patient Flags Service - FHIR API, the Patient Flag Implementation Guide (Simplifier) and the DAPB4019 Information Standards Notice.

## Acknowledgements

This project builds on the **Patient Flags Service - FHIR API**, which
**NHS England** designed and published as part of the NHS England developer platform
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

This is a personal proof of concept, shared **as-is** under the [MIT licence](LICENSE) for reference and **forking**. [Using and forking this project](CONTRIBUTING.md) explains the terms, including that it takes no issues or pull requests.
