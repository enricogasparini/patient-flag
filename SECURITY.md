---
type: explanation
audience: Anyone assessing or forking this project, to see how it handles patient data and to report a vulnerability
---

# Security policy

## Scope

This repository is a proof of concept. It has **no** connection to any live NHS environment and contains no credentials or secrets. It targets only the open-access NHS Patient Flags **sandbox**, which needs no authentication.

## Handling of patient data

- The project processes no real patient data. The NHS numbers in the repository are NHS England's published sandbox test values, plus the numbers that `tests/test_nhs.py` and `tests/test_api.py` use to test validation.
- By design, the HTTP service never echoes upstream error detail to the caller, because that detail can contain patient-identifiable data. It logs only the status code or the type of exception. See [`api.py`](src/patient_flag/api.py).
- The HTTP service redacts NHS numbers from its access logs. The filter hides whatever follows `/patient-flag/` in a request path, even a mistyped number. Elsewhere in a line, it hides 10 or more digits with no letter between them, whatever punctuation, spaces or escaped characters separate them. IPv4 addresses stay readable, so a number typed in exactly that form does too.
- The filter covers the access log only. The `DEBUG` logs of `urllib3`, which are off by default, hold the address of each upstream request with its NHS number.
- When a call fails, the `ra-flag` command prints a [short error](README.md#cli-ra-flag) without the NHS number or the URL. It never prints the body of an error response.
- The client refuses to send its placeholder identity headers to any address outside the sandbox. The scheme and the whole host name must match.
- The client never follows a redirect, because that would send the NHS number and the identity headers to another address.
- The HTTP service and the CLI refuse a reply about [another patient](docs/data-model.md#malformed-bundles).

The HTTP service has no authentication and listens on `127.0.0.1` only. Add access control before you expose it to a network.

## Reporting a vulnerability

If you believe you have found a security issue, you may open a private security advisory through the repository's **Security** tab ("Report a vulnerability"). Please include steps to reproduce it and the affected commit.

This is a personal project, so there is no guarantee of a response or a fix. The most reliable remedy is to fork it and address the issue in your own copy.

## Dependencies

`pyproject.toml` declares dependencies with lower bounds, and the maintainer reviews and updates them by hand. CI runs `pip-audit` as an **advisory** step, which lists known vulnerabilities in the build log but does not block the build. For a production deployment, pin dependencies with a lockfile and make the audit block the build.

## Production note

Any production deployment must complete the NHS [governance gates](docs/governance-and-onboarding.md#governance-gates-before-production-checklist). Those gates include the DSPT (data security toolkit), DCB0129/DCB0160 clinical safety, a DPIA (data protection impact assessment) and penetration testing. Production also needs CIS2 (NHS staff sign-in) or signed-JWT (system sign-in) authentication.

The open sandbox needs none of these.
