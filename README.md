# SchemaHandshake

[![CI](https://github.com/DevFoundry-labs/schemahandshake/actions/workflows/ci.yml/badge.svg)](https://github.com/DevFoundry-labs/schemahandshake/actions/workflows/ci.yml)
[![CodeQL](https://github.com/DevFoundry-labs/schemahandshake/actions/workflows/codeql.yml/badge.svg)](https://github.com/DevFoundry-labs/schemahandshake/actions/workflows/codeql.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

**Verify that old and new SQLAlchemy application versions can safely overlap old and new PostgreSQL schemas during a rolling deployment.**

SchemaHandshake is a local, deterministic CLI. It statically extracts the tables and columns required by SQLAlchemy/SQLModel source, snapshots PostgreSQL structures, and evaluates all four application/schema pairings. It never imports scanned application code and never executes migrations.

```text
                 SchemaHandshake compatibility matrix
+--------------------------------------------------------------------+
| Pairing              | Application | Schema    | Status | Findings |
|----------------------+-------------+-----------+--------+----------|
| Old app x old schema | app-v1      | schema-v1 | PASS   |        0 |
| Old app x new schema | app-v1      | schema-v2 | PASS   |        0 |
| New app x old schema | app-v2      | schema-v1 | FAIL   |        1 |
| New app x new schema | app-v2      | schema-v2 | PASS   |        0 |
+--------------------------------------------------------------------+
Forward rollout: READY | App rollback: BLOCKED | Strict: BLOCKED
```

This example is a valid expand-first rollout: migrate the schema, deploy the new application, then contract later. It also makes the rollback limitation explicit.

## Why this exists

Alembic, Atlas, Bytebase, pgroll, and migration linters solve important migration planning and execution problems. They do not answer the same question SchemaHandshake asks:

> Does each application version's observed structural requirement fit each schema version involved in this rollout?

That distinction matters during canary, blue/green, and rolling deployments, when old instances continue serving traffic after a schema change.

## Five-minute quick start

Requires Python 3.12+.

```bash
git clone https://github.com/DevFoundry-labs/schemahandshake.git
cd schemahandshake
python -m venv .venv
```

Activate the environment, then install and run the bundled offline demo:

```bash
# Linux/macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1

python -m pip install -e .
schemahandshake demo
```

No database, application dependencies, or network access are required for the demo.

## Real project workflow

Capture both application versions without importing them:

```bash
schemahandshake snapshot-app ./worktrees/app-v1/src \
  --version-name app-v1 --output snapshots/app-v1.json

schemahandshake snapshot-app ./worktrees/app-v2/src \
  --version-name app-v2 --output snapshots/app-v2.json
```

Capture complete PostgreSQL DDL snapshots:

```bash
schemahandshake snapshot-schema ./schemas/v1.sql \
  --version-name schema-v1 --output snapshots/schema-v1.json

schemahandshake snapshot-schema ./schemas/v2.sql \
  --version-name schema-v2 --output snapshots/schema-v2.json
```

Verify the matrix and enforce the forward-rollout gate:

```bash
schemahandshake verify \
  --old-app snapshots/app-v1.json \
  --new-app snapshots/app-v2.json \
  --old-schema snapshots/schema-v1.json \
  --new-schema snapshots/schema-v2.json \
  --policy forward
```

Use `--format json` for automation, `--format markdown` for CI summaries, and `--output FILE` to write atomically. `--history-db .schemahandshake/history.db` optionally records local verification summaries.

## Release policies and exit codes

| Policy | Required condition |
|---|---|
| `forward` | Old/old, old/new, and new/new contain no structural errors. |
| `rollback` | `forward` passes and new-app/old-schema contains no structural errors. |
| `strict` | Every pairing is `PASS`; warnings and unknowns block the gate. |

Exit codes:

- `0`: selected policy satisfied;
- `1`: report completed, selected policy blocked;
- `2`: invalid input, extraction, snapshot, or history error.

`WARN` means the structural checks found no contradiction but could not prove everything—usually because of dynamic SQL or an unknown type.

## Optional live PostgreSQL snapshot

Install the optional driver:

```bash
python -m pip install -e ".[postgres]"
```

Use a read-only database account and prefer an environment variable so credentials do not enter shell history:

```bash
export DATABASE_URL='postgresql://readonly@localhost/app'
schemahandshake snapshot-postgres \
  --version-name production-before --output snapshots/production.json
```

The command opens a read-only transaction and queries `information_schema.columns`. Credentials are never written to snapshots or history.

## What is supported in v0.1

- SQLAlchemy/SQLModel declarative `__tablename__` models.
- `Column(...)` and `mapped_column(...)` declarations.
- Optional `__table_args__` schema dictionaries.
- Statically declared SQL passed to `text(...)` and common `execute(...)` patterns.
- PostgreSQL `CREATE TABLE`, column `ADD`, `DROP`, `RENAME`, and type changes in ordered DDL.
- Offline JSON snapshots and optional live PostgreSQL catalog snapshots.
- Missing-table, missing-column, incompatible-type, and unknown-confidence findings.

See [supported syntax and limitations](docs/supported-syntax.md) before using the tool as a CI gate.

## Safety and honest limits

SchemaHandshake verifies a structural contract. It does **not** prove:

- data backfills or transformations are correct;
- migration locks or runtime performance are safe;
- dynamic SQL is compatible;
- application behavior, permissions, triggers, views, functions, or constraints are correct;
- a rollback migration can restore modified data.

Unknown constructs remain warnings and block `strict`. Pair SchemaHandshake with migration linting, integration tests, backups, and rollout observability.

## Architecture

```text
Python source --AST--> application requirements --+
                                                   +--> four-cell engine --> reports
PostgreSQL DDL/catalog --> schema provisions ------+
```

All report formats use the same immutable Pydantic domain objects. Snapshots and reports have a strict `schema_version`. JSON is authoritative; optional SQLite history stores local summaries only.

Read [architecture](docs/architecture.md) and [the compatibility model](docs/compatibility-model.md) for the full design.

## Development

```bash
python -m pip install -e ".[dev,postgres]"
ruff format --check src tests
ruff check src tests
mypy src tests
pytest --cov=schemahandshake --cov-report=term-missing
python -m build
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the adapter and fixture workflow.

## Security

Source and SQL are untrusted input. SchemaHandshake parses but never imports scanned Python or executes input SQL. Please read [SECURITY.md](SECURITY.md) for supported versions, threat boundaries, and private reporting instructions.

## Roadmap

The project starts deliberately narrow. Likely next adapters are Django, Alembic snapshot input, Prisma, and Spring/JPA—but only after the v0.1 confidence model proves useful. See [ROADMAP.md](ROADMAP.md).

## License

Apache-2.0. See [LICENSE](LICENSE).

