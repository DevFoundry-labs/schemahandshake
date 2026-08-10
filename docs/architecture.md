# Architecture

## Goals

SchemaHandshake must be deterministic, offline by default, safe on untrusted repositories, and explicit about incomplete static knowledge. The architecture therefore separates extraction from compatibility policy and never imports target code.

## Components

```text
+----------------------+       +----------------------+
| Python app extractor |       | PostgreSQL provider  |
| AST + static SQL     |       | DDL or live catalog  |
+----------+-----------+       +-----------+----------+
           |                               |
           v                               v
  ApplicationSnapshot               SchemaSnapshot
           |                               |
           +---------------+---------------+
                           v
                Compatibility engine
                           |
                           v
                CompatibilityReport
                 /        |         \
           terminal      JSON     Markdown
                           |
                  optional SQLite history
```

### Domain

Pydantic models reject unknown fields and freeze validated values. Snapshot and report formats carry independent `schema_version` fields. JSON is the portable public contract.

### Application extraction

The extractor reads bounded UTF-8 Python files and calls `ast.parse`. It detects declarative model classes and selected static SQL call sites. It never alters `sys.path`, imports a target module, evaluates annotations, or invokes a project command.

### Schema extraction

The offline provider applies ordered PostgreSQL DDL to an in-memory table/column state using SQLGlot. The optional live provider performs one `information_schema.columns` query in a read-only transaction.

### Compatibility engine

Each application requirement is matched against one schema provision. Missing tables/columns and incompatible known type families are errors. Dynamic SQL, ambiguous columns, unsupported DDL, and unclassified types are warnings. The engine is pure and has no filesystem, database, or console dependency.

### Reporting and persistence

Terminal, JSON, and Markdown are views over the same report. Writes use temporary files plus atomic replacement. SQLite history is caller-selected, enables foreign keys and WAL, and stores report JSON without credentials.

## Failure behavior

- Structural contradiction: `FAIL` cell.
- Incomplete static knowledge: `WARN` cell.
- Fully supported and compatible: `PASS` cell.
- Invalid input: concise error and exit code 2.
- Unsatisfied policy: complete report and exit code 1.

## Trust boundaries

- Python, SQL, JSON, database metadata, and paths are untrusted.
- File counts and sizes are bounded.
- Inputs are parsed, never executed.
- Network access occurs only for the explicit live PostgreSQL command.
- Database URLs are accepted in memory and never serialized.

## Technology rationale

- Python 3.12: strong AST and CLI ecosystem.
- SQLGlot: PostgreSQL parsing without database execution.
- Pydantic: strict versioned artifact validation.
- Typer/Rich: discoverable CLI and readable deterministic output.
- SQLite: optional zero-service local history.

No server, frontend, WebSocket, AI, or remote telemetry is justified for v0.1.

