"""Build complete PostgreSQL schema snapshots from ordered SQL DDL."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sqlglot import exp, parse
from sqlglot.errors import ParseError

from schemahandshake.domain import Column, Evidence, SchemaSnapshot, Table, TypeFamily, Unknown
from schemahandshake.errors import ExtractionError
from schemahandshake.type_utils import normalize_type

MAX_SQL_BYTES = 5 * 1024 * 1024
MAX_SQL_FILES = 2_000


@dataclass
class _ColumnState:
    name: str
    raw_type: str | None
    type_family: TypeFamily
    nullable: bool | None
    has_default: bool | None
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class _TableState:
    name: str
    schema_name: str
    columns: dict[str, _ColumnState] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)


def _sql_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        if root.suffix.lower() != ".sql":
            raise ExtractionError(f"schema input must be a .sql file or directory: {root}")
        yield root
        return
    files = sorted(root.rglob("*.sql"))
    if len(files) > MAX_SQL_FILES:
        raise ExtractionError(f"schema scan exceeds {MAX_SQL_FILES} SQL files")
    yield from files


def _qualified(table: exp.Table) -> tuple[str, str, str]:
    schema_name = table.db or "public"
    return schema_name, table.name, f"{schema_name}.{table.name}"


def _column_from_def(node: exp.ColumnDef, evidence: Evidence) -> _ColumnState:
    dtype = node.args.get("kind")
    raw_type = dtype.sql(dialect="postgres") if isinstance(dtype, exp.DataType) else None
    constraint_names = {
        type(constraint.args.get("kind")).__name__
        for constraint in node.args.get("constraints") or []
        if isinstance(constraint, exp.ColumnConstraint)
    }
    nullable = "NotNullColumnConstraint" not in constraint_names
    if "PrimaryKeyColumnConstraint" in constraint_names:
        nullable = False
    has_default = (
        "DefaultColumnConstraint" in constraint_names
        or "GeneratedAsIdentityColumnConstraint" in constraint_names
    )
    return _ColumnState(
        name=node.name,
        raw_type=raw_type,
        type_family=normalize_type(raw_type),
        nullable=nullable,
        has_default=has_default,
        evidence=[evidence],
    )


def _create_table(
    statement: exp.Create,
    tables: dict[str, _TableState],
    evidence: Evidence,
) -> None:
    schema = statement.this
    if not isinstance(schema, exp.Schema) or not isinstance(schema.this, exp.Table):
        raise ExtractionError(f"unsupported CREATE TABLE shape in {evidence.path}")
    schema_name, table_name, key = _qualified(schema.this)
    table = _TableState(name=table_name, schema_name=schema_name, evidence=[evidence])
    for expression in schema.expressions:
        if isinstance(expression, exp.ColumnDef):
            column = _column_from_def(expression, evidence)
            if column.name in table.columns:
                raise ExtractionError(f"duplicate column {key}.{column.name} in {evidence.path}")
            table.columns[column.name] = column
    if key in tables and not statement.args.get("replace"):
        raise ExtractionError(f"duplicate CREATE TABLE for {key} in {evidence.path}")
    tables[key] = table


def _alter_table(
    statement: exp.Alter,
    tables: dict[str, _TableState],
    unknowns: list[Unknown],
    evidence: Evidence,
) -> None:
    if not isinstance(statement.this, exp.Table):
        raise ExtractionError(f"unsupported ALTER TABLE target in {evidence.path}")
    _, _, key = _qualified(statement.this)
    table = tables.get(key)
    if table is None:
        raise ExtractionError(
            f"ALTER TABLE references {key} before its CREATE TABLE; "
            "provide a complete ordered schema"
        )
    table.evidence.append(evidence)
    for action in statement.args.get("actions") or []:
        if isinstance(action, exp.ColumnDef):
            column = _column_from_def(action, evidence)
            if column.name in table.columns:
                raise ExtractionError(f"ALTER TABLE adds existing column {key}.{column.name}")
            table.columns[column.name] = column
        elif isinstance(action, exp.Drop) and isinstance(action.this, exp.Column):
            if action.this.name not in table.columns:
                raise ExtractionError(f"ALTER TABLE drops unknown column {key}.{action.this.name}")
            del table.columns[action.this.name]
        elif isinstance(action, exp.RenameColumn):
            old = action.this.name if isinstance(action.this, exp.Column) else ""
            new_node = action.args.get("to")
            new = new_node.name if isinstance(new_node, exp.Column) else ""
            if not old or not new or old not in table.columns:
                raise ExtractionError(f"unsupported column rename on {key}")
            column = table.columns.pop(old)
            column.name = new
            column.evidence.append(evidence)
            table.columns[new] = column
        elif isinstance(action, exp.AlterColumn):
            name = action.this.name
            existing_column = table.columns.get(name)
            if existing_column is None:
                raise ExtractionError(f"ALTER TABLE changes unknown column {key}.{name}")
            dtype = action.args.get("dtype")
            if isinstance(dtype, exp.DataType):
                existing_column.raw_type = dtype.sql(dialect="postgres")
                existing_column.type_family = normalize_type(existing_column.raw_type)
                existing_column.evidence.append(evidence)
            else:
                unknowns.append(
                    Unknown(
                        code="unsupported-alter-column",
                        message=(
                            f"ALTER COLUMN action for {key}.{name} "
                            "is not represented in the snapshot"
                        ),
                        evidence=evidence,
                    )
                )
        else:
            unknowns.append(
                Unknown(
                    code="unsupported-alter-table",
                    message=(
                        f"ALTER TABLE action {type(action).__name__} "
                        "is not represented in the snapshot"
                    ),
                    evidence=evidence,
                )
            )


def _apply_statement(
    statement: exp.Expression,
    tables: dict[str, _TableState],
    unknowns: list[Unknown],
    evidence: Evidence,
) -> None:
    if isinstance(statement, exp.Create) and str(statement.args.get("kind", "")).upper() == "TABLE":
        _create_table(statement, tables, evidence)
    elif (
        isinstance(statement, exp.Alter) and str(statement.args.get("kind", "")).upper() == "TABLE"
    ):
        _alter_table(statement, tables, unknowns, evidence)
    elif isinstance(statement, exp.Drop) and str(statement.args.get("kind", "")).upper() == "TABLE":
        if isinstance(statement.this, exp.Table):
            _, _, key = _qualified(statement.this)
            if key not in tables:
                raise ExtractionError(f"DROP TABLE references unknown table {key}")
            del tables[key]
    elif isinstance(statement, (exp.Command, exp.Create, exp.Drop)):
        # These statements do not change the table/column compatibility surface.
        return
    else:
        unknowns.append(
            Unknown(
                code="unsupported-ddl",
                message=(
                    f"statement {type(statement).__name__} "
                    "is not represented in the schema snapshot"
                ),
                evidence=evidence,
            )
        )


def capture_schema_ddl(source: Path, version: str) -> SchemaSnapshot:
    """Apply ordered PostgreSQL DDL files to build a complete structural snapshot."""

    root = source.resolve()
    if not root.exists():
        raise ExtractionError(f"schema path does not exist: {source}")
    base = root if root.is_dir() else root.parent
    tables: dict[str, _TableState] = {}
    unknowns: list[Unknown] = []
    found = False
    for path in _sql_files(root):
        found = True
        relative = path.relative_to(base).as_posix()
        resolved_path = path.resolve()
        if not resolved_path.is_relative_to(base):
            unknowns.append(
                Unknown(
                    code="path-outside-root",
                    message="symbolic link resolves outside the schema root and was skipped",
                    evidence=Evidence(path=relative, detail="path boundary"),
                )
            )
            continue
        try:
            if path.stat().st_size > MAX_SQL_BYTES:
                raise ExtractionError(f"SQL file exceeds {MAX_SQL_BYTES} bytes: {relative}")
            sql = path.read_text(encoding="utf-8")
            statements = parse(sql, read="postgres")
        except (OSError, UnicodeDecodeError, ParseError) as exc:
            raise ExtractionError(f"cannot parse {relative}: {exc}") from exc
        for index, statement in enumerate(statements, start=1):
            if statement is None:
                continue
            evidence = Evidence(path=relative, detail=f"DDL statement {index}")
            _apply_statement(statement, tables, unknowns, evidence)
    if not found:
        raise ExtractionError(f"no SQL files found under {source}")
    frozen = tuple(
        Table(
            name=table.name,
            schema_name=table.schema_name,
            columns=tuple(
                Column(
                    name=column.name,
                    type_family=column.type_family,
                    raw_type=column.raw_type,
                    nullable=column.nullable,
                    has_default=column.has_default,
                    evidence=tuple(column.evidence),
                )
                for column in sorted(table.columns.values(), key=lambda item: item.name)
            ),
            evidence=tuple(table.evidence),
        )
        for table in sorted(tables.values(), key=lambda item: (item.schema_name, item.name))
    )
    return SchemaSnapshot(
        version=version, source=str(source), tables=frozen, unknowns=tuple(unknowns)
    )
