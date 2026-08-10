"""Optional read-only PostgreSQL catalog snapshot provider."""

from __future__ import annotations

from collections import defaultdict

from schemahandshake.domain import Column, Evidence, SchemaSnapshot, Table
from schemahandshake.errors import ExtractionError
from schemahandshake.type_utils import normalize_type

_CATALOG_QUERY = """
SELECT table_schema, table_name, column_name, data_type, udt_name,
       is_nullable = 'YES' AS nullable,
       column_default IS NOT NULL AS has_default
FROM information_schema.columns
WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY table_schema, table_name, ordinal_position
"""


def capture_postgres(database_url: str, version: str) -> SchemaSnapshot:
    """Capture table/column metadata through one read-only catalog query."""

    if not database_url.lower().startswith(("postgresql://", "postgres://")):
        raise ExtractionError("live capture accepts only postgresql:// or postgres:// URLs")
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - exercised in minimal-install smoke tests
        raise ExtractionError(
            "live capture requires: pip install 'schemahandshake[postgres]'"
        ) from exc
    grouped: dict[tuple[str, str], list[Column]] = defaultdict(list)
    try:
        with psycopg.connect(database_url) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            rows = connection.execute(_CATALOG_QUERY).fetchall()
    except Exception as exc:  # psycopg exposes many environment-specific subclasses
        raise ExtractionError(
            f"PostgreSQL catalog capture failed: {type(exc).__name__}: {exc}"
        ) from exc
    for schema_name, table_name, column_name, data_type, udt_name, nullable, has_default in rows:
        raw_type = str(udt_name or data_type)
        grouped[(str(schema_name), str(table_name))].append(
            Column(
                name=str(column_name),
                type_family=normalize_type(raw_type),
                raw_type=raw_type,
                nullable=bool(nullable),
                has_default=bool(has_default),
                evidence=(
                    Evidence(path="postgresql-catalog", detail="information_schema.columns"),
                ),
            )
        )
    tables = tuple(
        Table(
            schema_name=schema_name,
            name=table_name,
            columns=tuple(columns),
            evidence=(Evidence(path="postgresql-catalog", detail="read-only catalog snapshot"),),
        )
        for (schema_name, table_name), columns in sorted(grouped.items())
    )
    return SchemaSnapshot(version=version, source="postgresql-catalog", tables=tables)
