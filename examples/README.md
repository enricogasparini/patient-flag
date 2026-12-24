<!--
type: explanation
audience: Developers new to the converter, to see what each direction takes in and gives out before reading the data model
-->

# Worked examples

These examples show both directions of the converter with real input and output files. `generate_examples.py` **regenerates the outputs from the live code**, and CI fails if they differ, so they always match what the code does:

```bash
python examples/generate_examples.py
```

The [data model](../docs/data-model.md) explains every field, the England R4 profiles (rules for each resource), the SNOMED CT (clinical terms) coding and the provenance handling.

## Direction 1: FHIR in, internal JSON out (`fhir_to_internal/`)

This is the **read** path. `patient_flag.fhir_to_internal.fhir_bundle_to_internal` flattens the FHIR R4 (health data exchange standard) `searchset` Bundle that `GET /PatientFlag` returns into internal JSON.

| File | What it is |
|------|------------|
| `input.fhir.json` | A real National Reasonable Adjustments Flag (NRAF) Bundle captured from the NHS sandbox. It holds the indicator `Flag` and an adjustment `Flag`, plus one `Condition` for an impairment and one for an underlying condition |
| `output.internal.json` | The converted result: a flag summary (`present`, `status`, `category`, notes) plus typed lists of adjustments, impairments and conditions, each with its provenance |

Look for these points in the output:

- The converter classifies each Bundle entry by its **structure** (resource type and code system), and does not rely on profile declarations. That works for both the live sandbox response and the official OpenAPI specification (OAS) example. The data model lists the [classification rules](../docs/data-model.md#read-classification-rules).
- `flag.present` is the signal to read. It is `true` when an RA Flag is on record, and `false` with empty lists when none is. Read `flag.status` too, because an inactive flag also gives `true`.
- Each element carries its `provenance`: who recorded it, for which organisation, when, and the activity.

## Direction 2: internal JSON in, FHIR out (`internal_to_fhir/`)

This is the **write** path. `patient_flag.internal_to_fhir.internal_to_fhir_bundle` takes internal JSON that describes a reasonable-adjustment record. It builds an "Add RA Record" style FHIR **transaction** Bundle of England-profiled resources, ready to POST to the Patient Flags API.

| File | What it is |
|------|------------|
| `input.internal.json` | An internal RA record with flag notes and provenance, plus one adjustment, one impairment and one condition. The converter needs only `nhsNumber`, a `code` for each part and a `categoryCode` for each adjustment, but the sandbox [rejects a create without provenance](../docs/data-model.md#what-the-sandbox-needs-beyond-the-converter) (seen in the sandbox on 23 December 2026) |
| `output.fhir.json` | The generated FHIR transaction Bundle. The Bundle has the fixed id `example-bundle`, and the resources have no ids because the server allocates them on a real call |

The sandbox **accepts this create payload (HTTP 201)** but stores nothing. See [the limits of a sandbox result](../docs/api-reference.md#sandbox-what-it-can-and-cannot-prove).

Look for these points in the output, which mirrors the official "Add RA Record" create example in the OpenAPI specification:

- The **indicator** `Flag` (category code `NRAF`) comes first. It carries the free-text flag notes in an `Extension-FlagNotes` annotation. It has no `flag-detail` cross-references, because the server associates the resources within the transaction.
- The **adjustment** `Flag` carries its own free text in `Extension-FlagNotes`. **Conditions and impairments** carry theirs in the FHIR `note[]` element.
- Each resource declares its **England profile** in `meta.profile`. When the record supplies provenance, each resource also has a `contained` `Provenance` with the author, organisation, time and activity. The converter never invents an author.
- The Bundle is a `transaction`, and each entry carries only a `resource`, without `request` or `fullUrl`. See the data model for the [full write mapping](../docs/data-model.md#write-the-create-payload-shape).

## Round-trip

The generator converts its FHIR output back to internal JSON on every run, and stops if the codes, categories or notes differ from the input. `tests/test_round_trip.py` covers the same guarantee in CI.
