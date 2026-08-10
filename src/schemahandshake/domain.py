"""Versioned domain models shared by extractors, engine, and reporters."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SNAPSHOT_SCHEMA_VERSION = "1.0"
REPORT_SCHEMA_VERSION = "1.0"


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""

    return datetime.now(UTC)


class StrictModel(BaseModel):
    """Reject unknown fields so artifact drift fails loudly."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Confidence(StrEnum):
    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class Status(StrEnum):
    PASS = "PASS"  # noqa: S105 - compatibility status, not a credential
    WARN = "WARN"
    FAIL = "FAIL"


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class TypeFamily(StrEnum):
    INTEGER = "integer"
    NUMERIC = "numeric"
    TEXT = "text"
    BOOLEAN = "boolean"
    DATETIME = "datetime"
    DATE = "date"
    UUID = "uuid"
    JSON = "json"
    BINARY = "binary"
    ARRAY = "array"
    UNKNOWN = "unknown"


class Evidence(StrictModel):
    path: str
    line: Annotated[int | None, Field(ge=1)] = None
    detail: str


class Unknown(StrictModel):
    code: str
    message: str
    evidence: Evidence


class Column(StrictModel):
    name: str
    type_family: TypeFamily = TypeFamily.UNKNOWN
    raw_type: str | None = None
    nullable: bool | None = None
    has_default: bool | None = None
    evidence: tuple[Evidence, ...] = ()


class Table(StrictModel):
    name: str
    schema_name: str = "public"
    columns: tuple[Column, ...]
    evidence: tuple[Evidence, ...] = ()

    @model_validator(mode="after")
    def unique_columns(self) -> Table:
        names = [column.name for column in self.columns]
        if len(names) != len(set(names)):
            raise ValueError(f"table {self.qualified_name!r} has duplicate columns")
        return self

    @property
    def qualified_name(self) -> str:
        return f"{self.schema_name}.{self.name}"

    def column_map(self) -> dict[str, Column]:
        return {column.name: column for column in self.columns}


class SnapshotBase(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    version: str
    source: str
    generated_at: datetime = Field(default_factory=utc_now)
    tables: tuple[Table, ...]
    unknowns: tuple[Unknown, ...] = ()

    @model_validator(mode="after")
    def unique_tables(self) -> SnapshotBase:
        names = [table.qualified_name for table in self.tables]
        if len(names) != len(set(names)):
            raise ValueError("snapshot has duplicate qualified table names")
        return self

    def table_map(self) -> dict[str, Table]:
        return {table.qualified_name: table for table in self.tables}


class ApplicationSnapshot(SnapshotBase):
    kind: Literal["application"] = "application"


class SchemaSnapshot(SnapshotBase):
    kind: Literal["schema"] = "schema"


class Finding(StrictModel):
    code: str
    severity: Severity
    message: str
    table: str | None = None
    column: str | None = None
    evidence: tuple[Evidence, ...] = ()


class MatrixCell(StrictModel):
    key: Literal[
        "old_app_old_schema", "old_app_new_schema", "new_app_old_schema", "new_app_new_schema"
    ]
    application_version: str
    schema_version_name: str
    status: Status
    findings: tuple[Finding, ...] = ()


class ReleaseDecision(StrictModel):
    forward_rollout_ready: bool
    app_rollback_ready: bool
    strict_ready: bool
    rationale: tuple[str, ...]


class CompatibilityReport(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    generated_at: datetime = Field(default_factory=utc_now)
    cells: tuple[MatrixCell, ...]
    decision: ReleaseDecision

    @model_validator(mode="after")
    def exactly_four_cells(self) -> CompatibilityReport:
        keys = [cell.key for cell in self.cells]
        if len(keys) != 4 or len(set(keys)) != 4:
            raise ValueError("compatibility report must contain exactly four distinct cells")
        return self
