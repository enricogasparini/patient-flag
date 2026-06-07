# Using and forking this project

This repository is a proof of concept, shared publicly under the [MIT licence](LICENSE)
as a reference for anyone integrating with NHS England's Patient Flags Service to
handle the Reasonable Adjustment (NRAF) flag. It is offered on a best-endeavours,
**as-is** basis by one developer giving back what they have learned.

## Not accepting contributions

This repository is **not accepting issues or pull requests**. It is published for
reading, learning and **forking**. If you want to build on it, please fork it and
take it wherever you need — that is exactly what it is here for. There is no
expectation of support, maintenance or response.

## Running it in your fork

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

ruff check src tests examples     # lint and import order
mypy                              # type-check
pytest                            # offline test suite + coverage gate (>=80%)
python examples/generate_examples.py   # regenerate the worked examples

pytest -m sandbox --no-cov        # optional: live tests against the open NHS sandbox
```

The live `sandbox`-marked tests make real network calls to the open-access NHS
sandbox and are deselected from the default `pytest` run.

## Scope and safety

This is a proof of concept. It is not clinically assured and is not connected to
any live NHS environment. Production use requires the governance set out in
[`docs/governance-and-onboarding.md`](docs/governance-and-onboarding.md)
(authentication, clinical safety, data protection and conformance). Use it as a
starting point, not a finished product.
