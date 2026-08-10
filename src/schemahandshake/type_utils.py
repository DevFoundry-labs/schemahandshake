"""Normalize language and PostgreSQL type names into conservative families."""

from __future__ import annotations

import re

from schemahandshake.domain import TypeFamily

_FAMILIES: tuple[tuple[TypeFamily, frozenset[str]], ...] = (
    (
        TypeFamily.INTEGER,
        frozenset({"int", "integer", "smallint", "bigint", "serial", "bigserial", "smallserial"}),
    ),
    (TypeFamily.NUMERIC, frozenset({"float", "double", "real", "numeric", "decimal", "money"})),
    (
        TypeFamily.TEXT,
        frozenset({"str", "string", "text", "varchar", "char", "character", "citext", "unicode"}),
    ),
    (TypeFamily.BOOLEAN, frozenset({"bool", "boolean"})),
    (TypeFamily.DATETIME, frozenset({"datetime", "timestamp", "timestamptz", "datetime64"})),
    (TypeFamily.DATE, frozenset({"date"})),
    (TypeFamily.UUID, frozenset({"uuid"})),
    (TypeFamily.JSON, frozenset({"json", "jsonb", "dict", "mapping"})),
    (TypeFamily.BINARY, frozenset({"bytes", "binary", "varbinary", "bytea", "largebinary"})),
    (TypeFamily.ARRAY, frozenset({"array", "list", "tuple", "set"})),
)


def normalize_type(raw_type: str | None) -> TypeFamily:
    """Return a conservative family for a Python or SQL type spelling."""

    if not raw_type:
        return TypeFamily.UNKNOWN
    normalized = raw_type.strip().lower()
    normalized = normalized.replace("typing.", "").replace("sqlalchemy.", "")
    if normalized.startswith("mapped[") and normalized.endswith("]"):
        normalized = normalized[7:-1]
    normalized = re.split(r"[\[(<\s.]", normalized, maxsplit=1)[0]
    for family, names in _FAMILIES:
        if normalized in names:
            return family
    return TypeFamily.UNKNOWN


def types_compatible(required: TypeFamily, provided: TypeFamily) -> bool | None:
    """Return True/False, or None when either side cannot be classified."""

    if TypeFamily.UNKNOWN in {required, provided}:
        return None
    if required == provided:
        return True
    # PostgreSQL integer columns safely satisfy numeric-reading application declarations.
    return required == TypeFamily.NUMERIC and provided == TypeFamily.INTEGER
