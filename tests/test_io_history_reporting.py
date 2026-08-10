from pathlib import Path

import pytest

from schemahandshake.compatibility import evaluate_matrix
from schemahandshake.domain import (
    ApplicationSnapshot,
    Column,
    CompatibilityReport,
    SchemaSnapshot,
    Table,
    TypeFamily,
)
from schemahandshake.errors import HistoryError, SnapshotError
from schemahandshake.history import HistoryStore
from schemahandshake.io import (
    load_application_snapshot,
    load_schema_snapshot,
    write_json,
    write_text,
)
from schemahandshake.reporting import render_markdown, render_terminal


def _report() -> tuple[ApplicationSnapshot, SchemaSnapshot, CompatibilityReport]:
    column = Column(name="id", type_family=TypeFamily.INTEGER)
    app = ApplicationSnapshot(
        version="app-v1",
        source="models.py",
        tables=(Table(name="users", columns=(column,)),),
    )
    schema = SchemaSnapshot(
        version="schema-v1",
        source="schema.sql",
        tables=(Table(name="users", columns=(column,)),),
    )
    return app, schema, evaluate_matrix(app, app, schema, schema)


def test_atomic_snapshot_round_trip(tmp_path: Path) -> None:
    app, schema, _ = _report()
    app_path = tmp_path / "nested" / "app.json"
    schema_path = tmp_path / "schema.json"
    write_json(app_path, app)
    write_json(schema_path, schema)
    assert load_application_snapshot(app_path) == app
    assert load_schema_snapshot(schema_path) == schema

    text_path = tmp_path / "report.md"
    write_text(text_path, "hello\n")
    assert text_path.read_text(encoding="utf-8") == "hello\n"


def test_invalid_snapshot_is_actionable(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(SnapshotError, match="cannot load"):
        load_application_snapshot(path)


def test_history_records_and_lists_runs(tmp_path: Path) -> None:
    _, _, report = _report()
    store = HistoryStore(tmp_path / "state" / "history.db")
    run_id = store.record(report)
    rows = store.recent(10)
    assert rows[0]["id"] == run_id
    assert rows[0]["forward_ready"] is True
    with pytest.raises(HistoryError, match="between 1 and 100"):
        store.recent(0)


def test_renderers_share_statuses_and_findings() -> None:
    _, _, report = _report()
    terminal = render_terminal(report, color=False)
    markdown = render_markdown(report)
    assert "Old app x old schema" in terminal
    assert "Forward rollout: READY" in terminal
    assert "Old app x old schema" in markdown
    assert "Forward rollout: **READY**" in markdown
