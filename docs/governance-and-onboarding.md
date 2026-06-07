# Governance and onboarding — the non-code path to production

This document covers the **non-code** work required to take a Reasonable
Adjustment (RA) Flag integration from the open sandbox to live production. The
[README](../README.md) proves the *technical* contract (FHIR R4 read/write
against NHS England's Patient Flags Service). The genuinely hard part is the
governance, and that is the subject here.

> **Scope.** This is the proof-of-concept (POC) view of the route to
> production. It states what the NHS process requires; it does **not** claim the
> POC has completed any of it. Where something is a POC simplification rather
> than a production requirement, it is called out explicitly. Throughout,
> "manufacturer" means the software supplier building the integration, and
> "provider" means the NHS or publicly funded health and social care
> organisation that uses it.

## Contents

- [The DAPB4019 mandate](#the-dapb4019-mandate)
- [Who must do what: providers vs software suppliers](#who-must-do-what-providers-vs-software-suppliers)
- [Authentication and authorisation](#authentication-and-authorisation)
- [The Digital Onboarding Service route](#the-digital-onboarding-service-route)
- [The staged journey: sandbox -> INT -> production](#the-staged-journey-sandbox---int---production)
- [Governance gates before production (checklist)](#governance-gates-before-production-checklist)
- [What the sandbox needs: nothing](#what-the-sandbox-needs-nothing)
- [References](#references)

## The DAPB4019 mandate

The **DAPB4019 Information Standards Notice (ISN)** was published in **December
2025** under **section 250 of the Health and Social Care Act 2012**. It makes
recording, sharing and reading the **Reasonable Adjustment Digital Flag (RADF)**
**mandatory** for all NHS and publicly funded health and social care providers
in England.

- **Compliance deadline: 30 September 2026.** Full compliance with the standard
  is required by that date.
- It **replaced** the earlier **September 2023** publication, which was
  **advisory**. The two material changes are:
  - **advisory -> mandatory** (an obligation under s250, not guidance); and
  - the patient **consent basis changed from explicit to implied** (the
    patient's **right to object is retained**).

The flag itself is held nationally on the National Care Records Service (NCRS)
and accessed through the **Patient Flags Service – FHIR API** (FHIR R4, UK Core
based). The legacy STU3 "Reasonable Adjustment Flag" API is retired and is not
in scope. See the [data model](./data-model.md) for how a
single RA Flag maps to FHIR resources and England R4 profiles.

## Who must do what: providers vs software suppliers

The mandate binds **providers**, but compliance in practice depends on the
**software supplier**. The two obligations are distinct.

| Party | Obligation under / driven by DAPB4019 |
|-------|----------------------------------------|
| **Provider** (NHS / publicly funded health and social care org in England) | Must record, share and read the RADF by **30 September 2026**. Must hold its own end-user clinical safety case (**DCB0160**) and meet the information-governance prerequisites for live access (ODS code, current-year DSPT). |
| **Software supplier / manufacturer** | Must build a conformant integration and complete **manufacturer-side** governance and onboarding so the provider can use it: **DCB0129** clinical safety, technical conformance, Connection Agreement, penetration testing. |

**The fallback if the supplier is not ready.** If a provider's software supplier
has **not onboarded** by the deadline, the provider must use the **NCRS web
portal directly** to meet the obligation. In other words, the mandate lands on
the provider regardless of supplier readiness — the portal is the manual
backstop.

## Authentication and authorisation

Production access uses one of **two OAuth2 modes**. Sandbox uses neither (it is
open access — see [below](#what-the-sandbox-needs-nothing)). **NHS login
(citizen authentication) is not supported** by this API.

### User-restricted (recommended)

A clinician is present and authenticates with strong authentication via the
**NHS Care Identity Service 2 (CIS2)** using **OAuth2 / OIDC**. Authorisation is
driven by **national RBAC (role-based access control) activity codes**:

| RBAC activity code | Grants |
|--------------------|--------|
| **B0264** | See that a flag exists |
| **B0257** | View flag details |
| **B0380** | View, create, edit and delete |

This is the recommended mode wherever a user is in the loop, because the
national RBAC codes scope exactly what that user may do.

### Application-restricted (signed JWT)

For **unattended or bulk** access where no user is present, the calling system
authenticates with a **signed (private-key) JWT** OAuth2 flow. This mode
**requires justification at onboarding**.

> **Important — application-restricted is not inherently read-only.** Unlike
> some NHS APIs where application-restricted access is limited to reads,
> application-restricted access to the Patient Flags Service is **not**
> read-only by default. The mode is chosen for *attended vs unattended*, not for
> *read vs write*. Write capability must be justified and scoped at onboarding;
> do not assume an app-restricted integration is safe by virtue of being
> "just reading".

### POC note

The POC read path runs against the open sandbox with placeholder NHS context
headers and **no token**; the authentication seam (CIS2 or signed-JWT token
injection) is marked but not implemented. See
[Environments in the README](../README.md#environments) and the auth-injection
seam in `src/patient_flag/client.py`.

## The Digital Onboarding Service route

Onboarding to INT and production runs through the **Digital Onboarding Service
(DOS)**. Two specifics matter for this API:

- **A pre-populated, read-only risk-log template exists** in the DOS to support
  the clinical safety work — it is a starting point, not a substitute for the
  manufacturer's own hazard log and safety case.
- **An app-level "calling-system" attribute must be configured** in the DOS.
  If it is not, **INT `GET` calls fail with HTTP 400**. This is a configuration
  prerequisite, not a code change — the same request that succeeds in sandbox
  will be rejected at INT until the attribute is set.

## The staged journey: sandbox -> INT -> production

| Stage | Base URL | State | Auth | Onboarding |
|-------|----------|-------|------|------------|
| **Sandbox** | `https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4` | Stateless, canned scenarios | **None** (open access) | None |
| **INT** (integration) | `https://int.api.service.nhs.uk/patient-flags-api/FHIR/R4` | Stateful | **Enforced** (CIS2 or signed-JWT) | Calling-system attribute configured in DOS (else `GET` -> HTTP 400) |
| **Production** | `https://api.service.nhs.uk/patient-flags-api/FHIR/R4` | Live NCRS | Enforced | Full governance gates; **first-of-type** for external integrators |

The journey is deliberately staged:

1. **Open sandbox today** — develop and prove the contract against canned
   scenarios with zero paperwork (what the POC does now).
2. **INT** — exercise the integration **stateful and authenticated**, against a
   non-live environment, once DOS configuration and credentials are in place.
3. **Production first-of-type** — the first external integrator of this kind
   goes through a **first-of-type** assurance process before live NCRS access.

The three flag categories the service carries are **NRAF** (National Reasonable
Adjustments Flag), **FGM** (Female Genital Mutilation) and **CP-IS** (Child
Protection – Information Sharing). RA/NRAF and FGM support access **and** update;
CP-IS is **access-only**.

## Governance gates before production (checklist)

All of the following must be in place **before production** access is granted.
None of them apply to the sandbox.

| # | Gate | Owner | What it is | Required for production? |
|---|------|-------|------------|--------------------------|
| 1 | **ODS code** | Provider | Organisation Data Service code identifying the connecting organisation | Yes |
| 2 | **DSPT (current year)** | Provider | Data Security and Protection Toolkit, current year's submission | Yes |
| 3 | **DCB0129** | Manufacturer | Clinical risk management for the **manufacturer**: named **Clinical Safety Officer (CSO)**, hazard log and safety case | Yes |
| 4 | **DCB0160** | Provider (end-user org) | Clinical risk management for **deployment and use** by the end-user organisation | Yes |
| 5 | **Connection Agreement** | Manufacturer / Provider | Contract for connection, **including an Acceptable Use Policy** | Yes |
| 6 | **DPIA + lawful basis** | Provider | Data Protection Impact Assessment plus a valid legal basis: **direct care**, **UK GDPR Article 6 and Article 9** | Yes |
| 7 | **CHECK / CREST penetration testing** | Manufacturer | Independent security penetration testing to NCSC CHECK / CREST standard | Yes |
| 8 | **Technical conformance** | Manufacturer | Demonstrated conformance of the integration to the API specification | Yes |

Notes:

- **DCB0129 is the manufacturer's** clinical safety obligation (with a **named
  CSO**, a hazard log and a safety case); **DCB0160 is the end-user
  organisation's**. Both are required — they are not interchangeable.
- The **lawful basis** for processing is **direct care** under **UK GDPR
  Article 6** with **Article 9** (special category data) conditions, evidenced
  by a **DPIA**.
- The DOS provides a **pre-populated read-only risk-log template** to help
  start the DCB0129 work (see
  [the DOS route](#the-digital-onboarding-service-route)).

## What the sandbox needs: nothing

The sandbox at
`https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4` is **open
access**: no authentication, stateless, returning **canned scenarios**. It
requires **none** of the eight gates above — no ODS code, no DSPT, no DCB0129 or
DCB0160, no Connection Agreement, no DPIA, no penetration testing and no formal
conformance sign-off. This is exactly why the POC read path runs today with zero
onboarding paperwork.

Because the sandbox is **stateless**, it does **not persist writes** — but it
does validate the create request: the converter's generated Bundle is **accepted
with HTTP 201**, confirming its structure against the live API. Real, persisted
writes require the authenticated **INT** and **production** environments and the
gates above. See the
[architecture](./architecture.md).

## References

- **DAPB4019 Information Standards Notice** — NHS England (December 2025, under
  s250 Health and Social Care Act 2012)
- **Patient Flags Service – FHIR API** — NHS England Digital
- **Patient Flags API OpenAPI specification** —
  [`../reference/patient-flags-api-oas.json`](../reference/patient-flags-api-oas.json)
- **Digital Onboarding Service** — NHS England (onboarding, calling-system
  attribute, risk-log template)
- Clinical safety: **DCB0129** (manufacturer) and **DCB0160** (end-user
  organisation)
- Sibling documentation: [project README](../README.md);
  [worked examples](../examples/README.md)
