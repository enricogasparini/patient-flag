---
type: explanation
audience: Architects, product owners and clinical safety leads planning a live integration, to see what production needs beyond the code
---

# Governance and onboarding: the non-code path to production

A Reasonable Adjustment (RA) Flag integration needs **non-code** work to move from the open sandbox to live production. The [README](../README.md) covers the *technical* contract: reading and writing FHIR R4 (health data exchange standard) against NHS England's Patient Flags Service. Governance is the harder part, and this page covers it.

> **Scope.** This is the proof-of-concept (POC) view of the route to production. It states what the NHS process requires, and makes no claim that the POC has completed any of it. "Manufacturer" means the software supplier that builds the integration. "Provider" means the NHS or publicly funded health and social care organisation that uses it.

## Contents

- [The DAPB4019 mandate](#the-dapb4019-mandate)
- [Who must do what: providers vs software suppliers](#who-must-do-what-providers-vs-software-suppliers)
- [Authentication and authorisation](#authentication-and-authorisation)
- [The Digital Onboarding Service route](#the-digital-onboarding-service-route)
- [The staged journey: sandbox to INT to production](#the-staged-journey-sandbox-to-int-to-production)
- [Governance gates before production (checklist)](#governance-gates-before-production-checklist)
- [What the sandbox needs: nothing](#what-the-sandbox-needs-nothing)
- [References](#references)

## The DAPB4019 mandate

**All NHS and publicly funded health and social care providers in England must record, share and read the flag.** If you supply the software, your customers depend on you to make that possible.

**The date for full conformance is not settled.** NHS England says that "the conformance timeline for health and social care organisations is currently under review", and asks organisations to keep working through its action checklist in the meantime. Its pages gave these dates on 24 December 2026:

| NHS England page | Full conformance date | Says the timeline is under review |
|---|---|---|
| [Information Standards Notice](https://standards.nhs.uk/information-standards-notice/reasonable-adjustment-digital-flag) | 30 September 2026 | No |
| [Action checklist](https://www.england.nhs.uk/long-read/the-reasonable-adjustment-digital-flag-action-checklist-what-you-need-to-do-to-achieve-compliance/), updated 2 February 2026 | 30 September 2026 | No |
| [DAPB4019 page](https://digital.nhs.uk/data-and-information/information-standards/governance/latest-activity/standards-and-collections/dapb4019-reasonable-adjustment-digital-flag), edited 19 November 2026 | 31 March 2027 | Yes |
| [Standards directory](https://standards.nhs.uk/published-standards/reasonable-adjustment-digital-flag), updated 27 November 2026 | None | Yes |

Check these pages before you plan against a date. NHS England says that it will give more information when it has confirmed the revised timeline.

NHS England published the **DAPB4019 Information Standards Notice (ISN)** in **December 2025**, under **section 250 of the Health and Social Care Act 2012**. It is what makes the **Reasonable Adjustment Digital Flag (RADF)** **mandatory**.

The notice **replaced** the **September 2023** publication, and made these material changes:

| Topic | September 2023 | December 2025 |
|-------|----------------|---------------|
| Status | **Advisory** guidance | **Mandatory**, as an obligation under section 250 |
| Patient consent basis | **Explicit** | **Implied**. The patient **keeps the right to object** |

The National Care Records Service (NCRS) holds the flag nationally, and systems reach it through the **Patient Flags Service - FHIR API**. The [data model](data-model.md) shows how one RA Flag maps to FHIR resources and England R4 profiles.

## Who must do what: providers vs software suppliers

The mandate binds **providers**, but in practice their compliance depends on the **software supplier**. Each has its own obligations.

| Party | Obligation under or driven by DAPB4019 |
|-------|----------------------------------------|
| **Provider** (NHS or publicly funded health and social care organisation in England) | Must record, share and read the RADF. The [conformance date](#the-dapb4019-mandate) is under review. Must hold an end-user clinical safety case of its own (**DCB0160**, clinical safety standard for users). Must meet the information-governance prerequisites for live access, which are an ODS code (Organisation Data Service identifier) and a current-year DSPT (Data Security and Protection Toolkit) |
| **Software supplier (manufacturer)** | Must build a conformant integration and complete **manufacturer-side** governance and onboarding so that the provider can use it. That means **DCB0129** (clinical safety standard for manufacturers), technical conformance, the Connection Agreement and penetration testing |

**If the supplier has not onboarded by the conformance date**, the provider must use the **NCRS web portal directly** to meet the obligation. The portal is the manual fallback, because the mandate applies to the provider whether or not its supplier is ready.

## Authentication and authorisation

Production access uses **OAuth 2.0**, in either a user-restricted or an application-restricted mode. This API does **not support NHS login** (citizen authentication). The sandbox [needs neither mode](#what-the-sandbox-needs-nothing).

### User-restricted (recommended)

In this mode a clinician is present, and signs in with strong authentication through the **NHS Care Identity Service 2 (CIS2)**, using **OAuth 2.0 and OIDC** (OpenID Connect, for sign-in). **National role-based access control (RBAC) activity codes** then decide what that user may do:

| RBAC activity code | Grants |
|--------------------|--------|
| **B0264** | See that a flag exists |
| **B0257** | View flag details |
| **B0380** | View, create, edit and delete |

Use this mode wherever there is a user in the loop, because the national RBAC codes limit exactly what that user may do.

### Application-restricted (signed JWT)

This mode suits **unattended or bulk** access, where no user is present. The calling system authenticates through OAuth 2.0 with a **JWT (JSON Web Token) signed with its private key**. NHS England **requires a justification for this mode at onboarding**.

> **Important: application-restricted access is not read-only by default.** Some NHS APIs limit this mode to reads, but the Patient Flags Service does not. The choice of mode depends on whether a user is *present*, not on whether the system *reads or writes*. You must justify and scope any write capability at onboarding. Do not assume that an application-restricted integration is safe because it is "just reading".

### POC note

The POC read path calls the open sandbox with placeholder NHS context headers and **no token**. A comment in [`client.py`](../src/patient_flag/client.py) marks where the CIS2 or signed-JWT token would go, but the POC does not add one.

## The Digital Onboarding Service route

Onboarding to INT (the integration test environment) and production runs through the **Digital Onboarding Service (DOS)**. These specifics matter for this API:

- **The DOS has a pre-populated, read-only risk-log template** to support the clinical safety work. It is a starting point, and does not replace the manufacturer's own hazard log and safety case.
- **You must configure an app-level "calling-system" attribute** in the DOS. Until you do, **INT `GET` calls fail with HTTP 400**, even for a request that succeeds in the sandbox. This needs configuration, not a code change.

## The staged journey: sandbox to INT to production

The [API reference](api-reference.md#environments-and-base-urls) lists the base URL of each environment. An integration moves through them in this order:

| Stage | What you do | State | Auth | Onboarding |
|-------|-------------|-------|------|------------|
| 1. **Sandbox** | Develop, and prove the contract against canned scenarios. The POC does this today | Stateless | **None** (open access) | None |
| 2. **INT** (integration) | Test the integration with real authentication and stored data, in an environment that is not live | Stateful | **Enforced** (CIS2 or signed JWT) | DOS configuration, including the calling-system attribute, and credentials |
| 3. **Production** | Go live on the NCRS | Live NCRS | Enforced | Every governance gate below. The first external integrator of this kind goes through a **first-of-type** assurance process before live access |

Check the [flag categories](api-reference.md#flag-categories) when you plan the scope, because CP-IS (Child Protection - Information Sharing) is access-only.

## Governance gates before production (checklist)

All of these gates must be in place **before** NHS England grants production access. None of them apply to the sandbox.

| # | Gate | Owner | What it is | Required for production? |
|---|------|-------|------------|--------------------------|
| 1 | **ODS code** | Provider | Organisation Data Service code that identifies the connecting organisation | Yes |
| 2 | **DSPT (current year)** | Provider | Data Security and Protection Toolkit submission for the current year | Yes |
| 3 | **DCB0129** | Manufacturer | Clinical risk management for the **manufacturer**: a named **Clinical Safety Officer (CSO)**, a hazard log and a safety case | Yes |
| 4 | **DCB0160** | Provider (end-user organisation) | Clinical risk management for **deployment and use** by the end-user organisation | Yes |
| 5 | **Connection Agreement** | Manufacturer / Provider | Contract for connection, **including an Acceptable Use Policy** | Yes |
| 6 | **DPIA and lawful basis** | Provider | Data Protection Impact Assessment, plus a valid legal basis: **direct care**, under **UK GDPR Article 6** with **Article 9** (special category data) conditions. The DPIA evidences that basis | Yes |
| 7 | **CHECK / CREST penetration testing** | Manufacturer | Independent security penetration testing to the National Cyber Security Centre (NCSC) CHECK / CREST standard | Yes |
| 8 | **Technical conformance** | Manufacturer | Demonstrated conformance of the integration to the API specification | Yes |

DCB0129 and DCB0160 are not interchangeable. The manufacturer owns the first and the end-user organisation owns the second, and production needs both.

## What the sandbox needs: nothing

The sandbox is **open access**, so it needs **none** of the eight gates above. That is why the POC read path runs today with no onboarding paperwork.

It also **stores no writes**, although it does check them. The API reference sets out [what a sandbox result proves](api-reference.md#sandbox-what-it-can-and-cannot-prove). Real, persisted writes need the authenticated **INT** and **production** environments and the gates above.

## References

| Source | Publisher or location |
|--------|-----------------------|
| **DAPB4019 Information Standards Notice** | [NHS England](https://standards.nhs.uk/information-standards-notice/reasonable-adjustment-digital-flag) |
| **Patient Flags Service - FHIR API** | NHS England Digital |
| **Patient Flags API OpenAPI specification** | [`patient-flags-api-oas.json`](../reference/patient-flags-api-oas.json) in this repository |
| **Digital Onboarding Service** | NHS England, for onboarding, the calling-system attribute and the risk-log template |
| **DCB0129** and **DCB0160** | Clinical safety standards for the manufacturer and the end-user organisation |
