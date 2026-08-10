# Contributing

Thanks for helping SchemaHandshake make database rollouts more explainable.

## Set up

Use Python 3.12 or newer:

```bash
python -m venv .venv
python -m pip install -e ".[dev,postgres]"
```

Activate the environment before running checks.

## Required checks

```bash
ruff format --check src tests
ruff check src tests
mypy src tests
pytest --cov=schemahandshake --cov-report=term-missing
python -m build
```

## Changes to extraction or policy

- Add the smallest fixture that demonstrates the syntax or compatibility case.
- Preserve the rule that unknown behavior is never silently treated as proven safe.
- Do not import scanned application modules or execute input SQL.
- Update `docs/supported-syntax.md` for user-visible coverage changes.
- Add or update JSON/report compatibility notes when schemas change.

## Pull requests

Keep pull requests focused. Explain the user problem, compatibility impact, tests, and security implications. New adapters should include success, unsupported, malformed, and malicious-input fixtures.

For security issues, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

