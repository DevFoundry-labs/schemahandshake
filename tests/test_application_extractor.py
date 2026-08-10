from pathlib import Path

import pytest

from schemahandshake.domain import TypeFamily
from schemahandshake.errors import ExtractionError
from schemahandshake.extractors.application import capture_application


def test_extracts_models_schema_and_static_sql(tmp_path: Path) -> None:
    source = tmp_path / "models.py"
    source.write_text(
        """
from sqlalchemy import text
from sqlalchemy.orm import Mapped, mapped_column

class Account:
    __tablename__ = "accounts"
    __table_args__ = {"schema": "billing"}
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(nullable=False)

def lookup(connection):
    return connection.execute(text("SELECT id, email FROM billing.accounts"))
""",
        encoding="utf-8",
    )

    snapshot = capture_application(tmp_path, "app-v1")

    table = snapshot.table_map()["billing.accounts"]
    assert table.column_map()["id"].type_family == TypeFamily.INTEGER
    assert table.column_map()["email"].nullable is False
    assert snapshot.unknowns == ()


def test_dynamic_and_ambiguous_sql_are_unknown(tmp_path: Path) -> None:
    (tmp_path / "query.py").write_text(
        """
from sqlalchemy import text

def run(connection, suffix):
    connection.execute(f"SELECT id FROM users_{suffix}")
    connection.execute(text("SELECT id FROM users JOIN teams ON users.team_id = teams.id"))
    connection.execute(text("SELECT FROM definitely invalid"))
""",
        encoding="utf-8",
    )

    snapshot = capture_application(tmp_path, "dynamic")

    codes = {unknown.code for unknown in snapshot.unknowns}
    assert "dynamic-sql" in codes
    assert "ambiguous-sql-column" in codes


def test_malicious_top_level_code_is_never_executed(tmp_path: Path) -> None:
    marker = tmp_path / "should-not-exist"
    (tmp_path / "models.py").write_text(
        f"""
from pathlib import Path
Path({str(marker)!r}).write_text("executed")

class Safe:
    __tablename__ = "safe"
""",
        encoding="utf-8",
    )

    capture_application(tmp_path, "safe")

    assert not marker.exists()


def test_reports_unparseable_and_oversized_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "broken.py").write_text("def broken(:", encoding="utf-8")
    huge = tmp_path / "huge.py"
    huge.write_text("x = 1", encoding="utf-8")
    monkeypatch.setattr("schemahandshake.extractors.application.MAX_FILE_BYTES", 1)

    snapshot = capture_application(tmp_path, "broken")

    assert {item.code for item in snapshot.unknowns} == {"file-too-large"}


def test_rejects_missing_or_empty_input(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="does not exist"):
        capture_application(tmp_path / "missing", "v1")
    with pytest.raises(ExtractionError, match="no Python files"):
        capture_application(tmp_path, "v1")
    non_python = tmp_path / "readme.txt"
    non_python.write_text("hello", encoding="utf-8")
    with pytest.raises(ExtractionError, match="Python file"):
        capture_application(non_python, "v1")
