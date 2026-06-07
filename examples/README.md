# Worked examples

Both directions of the converter, with real input and output files. Everything
here is **regenerated from the live code** by `generate_examples.py`, so the
outputs can never drift from actual behaviour:

```bash
python examples/generate_examples.py
```

These examples make the conversion concrete. For the full, field-by-field
explanation of the model behind them — the National Reasonable Adjustments Flag
(NRAF) FHIR resources, the England R4 profiles, the SNOMED CT coding and the
provenance handling — see [`../docs/data-model.md`](../docs/data-model.md).

## Direction 1 — FHIR in, internal JSON out (`fhir_to_internal/`)

The **read** path. It takes a FHIR R4 `searchset` Bundle as returned by
`GET /PatientFlag` and flattens it into internal JSON, produced by
`patient_flag.fhir_to_internal.fhir_bundle_to_internal`.

| File | What it is |
|------|------------|
| `input.fhir.json` | A real NRAF Bundle captured from the NHS sandbox (four resources: the indicator `Flag`, an adjustment `Flag`, an impairment `Condition` and an underlying-condition `Condition`). |
| `output.internal.json` | The converted result: a flag summary (`present`, `status`, `category`, notes) plus typed lists of adjustments, impairments and conditions, with provenance preserved on each. |

What to notice in the output:

- The converter classifies each Bundle entry **structurally** (by resource type
  and code system) rather than by relying on profile declarations, which is
  robust across both the live sandbox response and the official OAS example.
  The mapping rules are tabulated in
  [`../docs/data-model.md`](../docs/data-model.md).
- `flag.present` is the meaningful read signal: `true` when an RA Flag is on
  record; `false` with empty lists means none recorded.
- Each element carries its `provenance` (who recorded it, on behalf of which
  organisation, when, and the activity), so nothing clinically meaningful is
  silently dropped.

## Direction 2 — internal JSON in, FHIR out (`internal_to_fhir/`)

The **write** path. It takes internal JSON describing a reasonable-adjustment
record and builds an "Add RA Record" style FHIR **transaction** Bundle of
England-profiled resources, ready to POST to the Patient Flags API. Produced by
`patient_flag.internal_to_fhir.internal_to_fhir_bundle`.

> This generated create payload is **accepted by the sandbox (HTTP 201)**, which
> validates its structure against the live API. The sandbox is stateless, so
> nothing is persisted; real, persisted writes require an authenticated INT or
> Production environment plus onboarding; see
> [`../docs/governance-and-onboarding.md`](../docs/governance-and-onboarding.md).

| File | What it is |
|------|------------|
| `input.internal.json` | An internal RA record: one adjustment, one impairment, one condition, flag notes and provenance. Only `nhsNumber` is strictly required; the rest is optional. |
| `output.fhir.json` | The generated FHIR transaction Bundle. The Bundle carries the deterministic id `example-bundle`; the resources carry no ids (real calls let the server allocate them). |

What to notice in the FHIR output, which mirrors the official "Add RA Record"
create example in the OpenAPI spec:

- The **indicator** `Flag` (category code `NRAF`) is the first entry. It carries
  the free-text flag notes in an `Extension-FlagNotes` annotation. It does **not**
  carry `flag-detail` cross-references: the server associates the resources within
  the transaction.
- The **adjustment** `Flag` carries its own free text via `Extension-FlagNotes`;
  **conditions and impairments** carry free text via the FHIR `note[]` element.
- Each resource declares its **England profile** on `meta.profile` and, when
  provenance is supplied, a `contained` `Provenance` (who, organisation, when,
  activity). No author is fabricated when provenance is absent.
- The Bundle is a `transaction`; each entry carries only a `resource` (no
  per-entry `request` or `fullUrl` scaffolding). See
  [`../docs/data-model.md`](../docs/data-model.md) for the full write mapping.

## Round-trip

`internal -> FHIR -> internal` preserves the clinical content. The generator
asserts this on every run, and `tests/test_round_trip.py` covers it in CI.
