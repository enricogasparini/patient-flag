# Security policy

## Scope

This repository is a proof of concept. It is **not** connected to any live NHS
environment and contains no credentials or secrets. It targets only the
open-access NHS Patient Flags **sandbox**, which requires no authentication.

## Handling of patient data

- The project processes no real patient data. The only NHS numbers in the
  repository are NHS England's published sandbox test values.
- By design, the HTTP service never echoes upstream error detail (which can
  contain patient-identifiable data) to the caller, and it redacts NHS numbers
  from access logs. See `src/patient_flag/api.py`.

## Reporting a vulnerability

This is a personal, best-endeavours proof of concept shared as-is. If you believe
you have found a security issue, you may open a private security advisory via the
repository's **Security** tab ("Report a vulnerability"). Please include steps to
reproduce and the affected commit. There is no guarantee of a response or a fix —
the most reliable remedy is to fork and address it in your own copy.

## Dependencies

Dependencies are declared with lower bounds in `pyproject.toml`. CI runs
`pip-audit` as an **advisory** (non-blocking) step that surfaces known
vulnerabilities in the build log. Dependencies are reviewed and updated manually.
For a production deployment, pin dependencies (a lockfile) and make the audit
blocking.

## Production note

Any production deployment must complete the NHS governance gates described in
[`docs/governance-and-onboarding.md`](docs/governance-and-onboarding.md),
including DSPT, DCB0129/DCB0160 clinical safety, a DPIA, CIS2 authentication and
penetration testing. None of these apply to the open sandbox used here.
