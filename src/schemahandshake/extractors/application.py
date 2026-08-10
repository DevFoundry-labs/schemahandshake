"""Extract SQLAlchemy-style requirements without importing target code."""

from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sqlglot import exp, parse
from sqlglot.errors import ParseError

from schemahandshake.domain import ApplicationSnapshot, Column, Evidence, Table, TypeFamily, Unknown
from schemahandshake.errors import ExtractionError
from schemahandshake.type_utils import normalize_type

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 10_000
IGNORED_PARTS = {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__"}


@dataclass
class _MutableColumn:
    name: str
    type_family: TypeFamily
    raw_type: str | None
    nullable: bool | None
    has_default: bool | None
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class _MutableTable:
    name: str
    schema_name: str
    columns: dict[str, _MutableColumn] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)


def _node_name(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _node_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Subscript):
        return _node_name(node.value)
    return ""


def _literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _literal_bool(node: ast.AST | None) -> bool | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, bool) else None


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((item.value for item in call.keywords if item.arg == name), None)


def _annotation_type(annotation: ast.AST | None) -> str | None:
    if isinstance(annotation, ast.Subscript) and _node_name(annotation.value).endswith("Mapped"):
        return _node_name(annotation.slice)
    return _node_name(annotation) or None


def _call_type(call: ast.Call) -> str | None:
    if not call.args:
        return None
    first = call.args[0]
    if _literal_string(first) is not None and len(call.args) > 1:
        first = call.args[1]
    return _node_name(first) or None


def _schema_from_table_args(node: ast.AST | None) -> str:
    mappings: list[ast.Dict] = []
    if isinstance(node, ast.Dict):
        mappings.append(node)
    elif isinstance(node, ast.Tuple):
        mappings.extend(item for item in node.elts if isinstance(item, ast.Dict))
    for mapping in mappings:
        for key, value in zip(mapping.keys, mapping.values, strict=True):
            if _literal_string(key) == "schema":
                return _literal_string(value) or "public"
    return "public"


class _FileVisitor(ast.NodeVisitor):
    def __init__(
        self, path: str, tables: dict[str, _MutableTable], unknowns: list[Unknown]
    ) -> None:
        self.path = path
        self.tables = tables
        self.unknowns = unknowns
        self.static_sql: set[tuple[str, int]] = set()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        table_name: str | None = None
        table_args: ast.AST | None = None
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                targets = (
                    statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                )
                value = statement.value
                for target in targets:
                    if isinstance(target, ast.Name) and target.id == "__tablename__":
                        table_name = _literal_string(value)
                    if isinstance(target, ast.Name) and target.id == "__table_args__":
                        table_args = value
        if table_name:
            schema_name = _schema_from_table_args(table_args)
            key = f"{schema_name}.{table_name}"
            table = self.tables.setdefault(key, _MutableTable(table_name, schema_name))
            table.evidence.append(
                Evidence(path=self.path, line=node.lineno, detail=f"model {node.name}")
            )
            for statement in node.body:
                self._column_from_statement(statement, table)
        self.generic_visit(node)

    def _column_from_statement(self, node: ast.stmt, table: _MutableTable) -> None:
        target: ast.AST | None = None
        annotation: ast.AST | None = None
        value: ast.AST | None = None
        if isinstance(node, ast.AnnAssign):
            target, annotation, value = node.target, node.annotation, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        if not isinstance(target, ast.Name) or not isinstance(value, ast.Call):
            return
        call_name = _node_name(value.func).split(".")[-1]
        if call_name not in {"Column", "mapped_column"}:
            return
        explicit_name = _literal_string(value.args[0]) if value.args else None
        column_name = explicit_name or target.id
        raw_type = _annotation_type(annotation) or _call_type(value)
        primary_key = _literal_bool(_keyword(value, "primary_key")) is True
        nullable = _literal_bool(_keyword(value, "nullable"))
        if nullable is None and primary_key:
            nullable = False
        has_default = any(_keyword(value, key) is not None for key in ("default", "server_default"))
        evidence = Evidence(
            path=self.path, line=node.lineno, detail=f"model column {table.name}.{column_name}"
        )
        existing = table.columns.get(column_name)
        if existing:
            existing.evidence.append(evidence)
            return
        table.columns[column_name] = _MutableColumn(
            name=column_name,
            type_family=normalize_type(raw_type),
            raw_type=raw_type,
            nullable=nullable,
            has_default=has_default,
            evidence=[evidence],
        )

    def visit_Call(self, node: ast.Call) -> None:
        name = _node_name(node.func)
        terminal = name.split(".")[-1]
        if terminal == "text" and node.args:
            sql = _literal_string(node.args[0])
            if sql is None:
                self.unknowns.append(
                    Unknown(
                        code="dynamic-sql",
                        message="SQL text is constructed dynamically and cannot be verified",
                        evidence=Evidence(path=self.path, line=node.lineno, detail=name),
                    )
                )
            else:
                self.static_sql.add((sql, node.lineno))
        elif terminal == "execute" and node.args:
            first = node.args[0]
            sql = _literal_string(first)
            if sql is not None:
                self.static_sql.add((sql, node.lineno))
            elif isinstance(first, (ast.JoinedStr, ast.BinOp)):
                self.unknowns.append(
                    Unknown(
                        code="dynamic-sql",
                        message="executed SQL is constructed dynamically and cannot be verified",
                        evidence=Evidence(path=self.path, line=node.lineno, detail=name),
                    )
                )
        self.generic_visit(node)

    def merge_static_sql(self) -> None:
        for sql, line in sorted(self.static_sql, key=lambda item: item[1]):
            evidence = Evidence(path=self.path, line=line, detail="static SQL statement")
            try:
                statements = parse(sql, read="postgres")
            except ParseError as exc:
                self.unknowns.append(
                    Unknown(
                        code="unparsed-sql",
                        message=f"static SQL could not be parsed: {exc}",
                        evidence=evidence,
                    )
                )
                continue
            for statement in statements:
                if statement is None:
                    continue
                sql_tables = list(statement.find_all(exp.Table))
                table_keys: list[str] = []
                alias_map: dict[str, str] = {}
                for sql_table in sql_tables:
                    schema_name = sql_table.db or "public"
                    key = f"{schema_name}.{sql_table.name}"
                    table_keys.append(key)
                    alias_map[sql_table.alias_or_name] = key
                    table = self.tables.setdefault(key, _MutableTable(sql_table.name, schema_name))
                    table.evidence.append(evidence)
                column_refs: list[tuple[str, str | None]] = [
                    (column.name, column.table or None) for column in statement.find_all(exp.Column)
                ]
                if isinstance(statement, exp.Insert) and isinstance(statement.this, exp.Schema):
                    column_refs.extend((item.name, None) for item in statement.this.expressions)
                for column_name, qualifier in column_refs:
                    if qualifier and qualifier in alias_map:
                        candidate_keys = [alias_map[qualifier]]
                    elif len(set(table_keys)) == 1:
                        candidate_keys = [table_keys[0]]
                    else:
                        self.unknowns.append(
                            Unknown(
                                code="ambiguous-sql-column",
                                message=f"column {column_name!r} cannot be assigned to one table",
                                evidence=evidence,
                            )
                        )
                        continue
                    table = self.tables[candidate_keys[0]]
                    if column_name not in table.columns:
                        table.columns[column_name] = _MutableColumn(
                            name=column_name,
                            type_family=TypeFamily.UNKNOWN,
                            raw_type=None,
                            nullable=None,
                            has_default=None,
                            evidence=[evidence],
                        )


def _python_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        if root.suffix != ".py":
            raise ExtractionError(f"application input must be a Python file or directory: {root}")
        yield root
        return
    count = 0
    for path in sorted(root.rglob("*.py")):
        if any(part in IGNORED_PARTS for part in path.parts):
            continue
        count += 1
        if count > MAX_FILES:
            raise ExtractionError(f"application scan exceeds {MAX_FILES} Python files")
        yield path


def capture_application(source: Path, version: str) -> ApplicationSnapshot:
    """Create an application snapshot from Python source using AST parsing only."""

    root = source.resolve()
    if not root.exists():
        raise ExtractionError(f"application path does not exist: {source}")
    base = root if root.is_dir() else root.parent
    tables: dict[str, _MutableTable] = {}
    unknowns: list[Unknown] = []
    found = False
    for path in _python_files(root):
        found = True
        relative = path.relative_to(base).as_posix()
        resolved_path = path.resolve()
        if not resolved_path.is_relative_to(base):
            unknowns.append(
                Unknown(
                    code="path-outside-root",
                    message="symbolic link resolves outside the application root and was skipped",
                    evidence=Evidence(path=relative, detail="path boundary"),
                )
            )
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                unknowns.append(
                    Unknown(
                        code="file-too-large",
                        message=f"Python file exceeds {MAX_FILE_BYTES} bytes and was skipped",
                        evidence=Evidence(path=relative, detail="size limit"),
                    )
                )
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            unknowns.append(
                Unknown(
                    code="unparsed-python",
                    message=f"Python file could not be parsed: {exc}",
                    evidence=Evidence(path=relative, detail="parse failure"),
                )
            )
            continue
        visitor = _FileVisitor(relative, tables, unknowns)
        visitor.visit(tree)
        visitor.merge_static_sql()
    if not found:
        raise ExtractionError(f"no Python files found under {source}")
    frozen_tables = tuple(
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
    return ApplicationSnapshot(
        version=version, source=str(source), tables=frozen_tables, unknowns=tuple(unknowns)
    )
