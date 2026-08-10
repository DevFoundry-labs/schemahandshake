import json
from pathlib import Path

from typer.testing import CliRunner

from schemahandshake.cli import app
from schemahandshake.domain import ApplicationSnapshot, Column, SchemaSnapshot, Table, TypeFamily
from schemahandshake.io import write_json

runner = CliRunner()


def test_version_and_demo() -> None:
    version = runner.invoke(app, ["--version"])
    assert version.exit_code == 0
    assert "0.1.0" in version.stdout

    demo = runner.invoke(app, ["demo", "--format", "markdown"])
    assert demo.exit_code == 0
    assert "Forward rollout: **READY**" in demo.stdout
    assert "Application rollback: **BLOCKED**" in demo.stdout


def test_snapshot_commands_and_verify_exit_policies(tmp_path: Path) -> None:
    old_app_source = tmp_path / "old_app.py"
    new_app_source = tmp_path / "new_app.py"
    old_app_source.write_text(
        'class User:\n    __tablename__ = "users"\n    id = Column(Integer)\n',
        encoding="utf-8",
    )
    new_app_source.write_text(
        """class User:
    __tablename__ = "users"
    id = Column(Integer)
    name = Column(Text)
""",
        encoding="utf-8",
    )
    old_ddl = tmp_path / "old.sql"
    new_ddl = tmp_path / "new.sql"
    old_ddl.write_text("CREATE TABLE users (id INTEGER);", encoding="utf-8")
    new_ddl.write_text("CREATE TABLE users (id INTEGER, name TEXT);", encoding="utf-8")
    paths = {
        "old_app": tmp_path / "old-app.json",
        "new_app": tmp_path / "new-app.json",
        "old_schema": tmp_path / "old-schema.json",
        "new_schema": tmp_path / "new-schema.json",
    }
    commands = [
        [
            "snapshot-app",
            str(old_app_source),
            "--version-name",
            "app-v1",
            "-o",
            str(paths["old_app"]),
        ],
        [
            "snapshot-app",
            str(new_app_source),
            "--version-name",
            "app-v2",
            "-o",
            str(paths["new_app"]),
        ],
        [
            "snapshot-schema",
            str(old_ddl),
            "--version-name",
            "schema-v1",
            "-o",
            str(paths["old_schema"]),
        ],
        [
            "snapshot-schema",
            str(new_ddl),
            "--version-name",
            "schema-v2",
            "-o",
            str(paths["new_schema"]),
        ],
    ]
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, result.output

    report_path = tmp_path / "report.json"
    history_path = tmp_path / "history.db"
    base = [
        "verify",
        "--old-app",
        str(paths["old_app"]),
        "--new-app",
        str(paths["new_app"]),
        "--old-schema",
        str(paths["old_schema"]),
        "--new-schema",
        str(paths["new_schema"]),
        "--format",
        "json",
        "--output",
        str(report_path),
        "--history-db",
        str(history_path),
    ]
    forward = runner.invoke(app, [*base, "--policy", "forward"])
    assert forward.exit_code == 0, forward.output
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["decision"]["forward_rollout_ready"] is True

    rollback = runner.invoke(app, [*base, "--policy", "rollback"])
    assert rollback.exit_code == 1
    history = runner.invoke(app, ["history", str(history_path)])
    assert history.exit_code == 0
    assert "Run ID" in history.stdout


def test_cli_translates_invalid_snapshot_to_exit_two(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    result = runner.invoke(
        app,
        [
            "verify",
            "--old-app",
            str(missing),
            "--new-app",
            str(missing),
            "--old-schema",
            str(missing),
            "--new-schema",
            str(missing),
        ],
    )
    assert result.exit_code == 2
    assert "Error:" in result.output


def test_terminal_report_can_be_written_without_ansi(tmp_path: Path) -> None:
    column = Column(name="id", type_family=TypeFamily.INTEGER)
    app_snapshot = ApplicationSnapshot(
        version="app", source="x", tables=(Table(name="users", columns=(column,)),)
    )
    schema_snapshot = SchemaSnapshot(
        version="schema", source="x", tables=(Table(name="users", columns=(column,)),)
    )
    old_app = tmp_path / "app.json"
    schema = tmp_path / "schema.json"
    write_json(old_app, app_snapshot)
    write_json(schema, schema_snapshot)
    output = tmp_path / "report.txt"
    result = runner.invoke(
        app,
        [
            "verify",
            "--old-app",
            str(old_app),
            "--new-app",
            str(old_app),
            "--old-schema",
            str(schema),
            "--new-schema",
            str(schema),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0
    assert "\x1b" not in output.read_text(encoding="utf-8")
