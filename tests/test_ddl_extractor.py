from pathlib import Path

import pytest

from schemahandshake.domain import TypeFamily
from schemahandshake.errors import ExtractionError
from schemahandshake.extractors.ddl import capture_schema_ddl


def test_applies_create_add_drop_rename_and_type_change(tmp_path: Path) -> None:
    (tmp_path / "001_base.sql").write_text(
        """
CREATE TABLE public.users (
    id INTEGER PRIMARY KEY,
    old_name TEXT,
    removed TEXT
);
""",
        encoding="utf-8",
    )
    (tmp_path / "002_change.sql").write_text(
        """
ALTER TABLE public.users ADD COLUMN active BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE public.users RENAME COLUMN old_name TO display_name;
ALTER TABLE public.users DROP COLUMN removed;
ALTER TABLE public.users ALTER COLUMN id TYPE BIGINT;
""",
        encoding="utf-8",
    )

    snapshot = capture_schema_ddl(tmp_path, "schema-v2")

    columns = snapshot.table_map()["public.users"].column_map()
    assert set(columns) == {"id", "display_name", "active"}
    assert columns["id"].type_family == TypeFamily.INTEGER
    assert columns["active"].nullable is False
    assert columns["active"].has_default is True


def test_drop_table_and_non_surface_ddl(tmp_path: Path) -> None:
    sql = tmp_path / "schema.sql"
    sql.write_text(
        """
CREATE TABLE doomed (id INTEGER);
CREATE INDEX doomed_id_idx ON doomed (id);
DROP TABLE doomed;
""",
        encoding="utf-8",
    )
    assert capture_schema_ddl(sql, "empty").tables == ()


def test_unsupported_statement_becomes_unknown(tmp_path: Path) -> None:
    sql = tmp_path / "schema.sql"
    sql.write_text("SELECT 1;", encoding="utf-8")
    snapshot = capture_schema_ddl(sql, "v1")
    assert snapshot.unknowns[0].code == "unsupported-ddl"


@pytest.mark.parametrize(
    "sql, message",
    [
        ("ALTER TABLE users ADD COLUMN email TEXT;", "before its CREATE TABLE"),
        ("CREATE TABLE users (id INT); CREATE TABLE users (id INT);", "duplicate CREATE TABLE"),
        ("CREATE TABLE users (id INT); ALTER TABLE users DROP COLUMN email;", "unknown column"),
    ],
)
def test_rejects_incomplete_or_inconsistent_ddl(tmp_path: Path, sql: str, message: str) -> None:
    path = tmp_path / "bad.sql"
    path.write_text(sql, encoding="utf-8")
    with pytest.raises(ExtractionError, match=message):
        capture_schema_ddl(path, "bad")


def test_rejects_missing_non_sql_and_parse_errors(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="does not exist"):
        capture_schema_ddl(tmp_path / "missing", "v1")
    text = tmp_path / "schema.txt"
    text.write_text("CREATE TABLE x(id INT)", encoding="utf-8")
    with pytest.raises(ExtractionError, match=r"\.sql"):
        capture_schema_ddl(text, "v1")
    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE", encoding="utf-8")
    with pytest.raises(ExtractionError, match="cannot parse"):
        capture_schema_ddl(broken, "v1")
