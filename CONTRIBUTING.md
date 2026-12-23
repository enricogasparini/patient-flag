---
type: how-to
audience: Developers who fork this repository, to set it up and run its checks in their own copy
---

# Using and forking this project

This repository is a proof of concept, shared publicly under the [MIT licence](LICENSE). It is a reference for anyone integrating with NHS England's Patient Flags Service to handle the Reasonable Adjustment (NRAF) flag. One developer offers it on a best-endeavours, **as-is** basis, to give back what they have learned.

## Not accepting contributions

This repository does **not accept issues or pull requests**. It is here for reading, learning and **forking**, so if you want to build on it, please fork it and take it wherever you need. Do not expect support, maintenance or a response.

## Running it in your fork

Python 3.10 or later is the only prerequisite.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

ruff check src tests examples     # lint and import order
mypy                              # type-check
pytest                            # offline test suite + coverage gate (>=80%)
python examples/generate_examples.py   # regenerate the worked examples

pytest -m sandbox --no-cov        # optional: live tests against the open NHS sandbox
```

After you change either converter, commit the regenerated examples too. CI fails when they differ from the code. The [README](README.md#testing-and-coverage) describes the test suites and CI jobs.

## Scope and safety

This proof of concept has no clinical assurance and no connection to any live NHS environment. Treat it as a starting point rather than a finished product. Production use needs the authentication, clinical safety, data protection and conformance work in [Governance and onboarding](docs/governance-and-onboarding.md).
