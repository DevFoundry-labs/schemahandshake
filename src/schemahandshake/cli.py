"""SchemaHandshake command-line interface."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from schemahandshake import __version__
from schemahandshake.compatibility import evaluate_matrix, policy_satisfied
from schemahandshake.domain import CompatibilityReport
from schemahandshake.errors import SchemaHandshakeError
from schemahandshake.extractors.application import capture_application
from schemahandshake.extractors.ddl import capture_schema_ddl
from schemahandshake.extractors.postgres import capture_postgres
from schemahandshake.history import HistoryStore
from schemahandshake.io import (
    load_application_snapshot,
    load_schema_snapshot,
    write_json,
    write_text,
)
from schemahandshake.reporting import render_markdown, render_terminal

app = typer.Typer(
    name="schemahandshake",
    help="Verify rolling compatibility between application and PostgreSQL schema versions.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
console = Console()
error_console = Console(stderr=True)


class OutputFormat(StrEnum):
    TERMINAL = "terminal"
    JSON = "json"
    MARKDOWN = "markdown"


class PolicyChoice(StrEnum):
    FORWARD = "forward"
    ROLLBACK = "rollback"
    STRICT = "strict"


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"schemahandshake {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = None,
) -> None:
    """SchemaHandshake verifies app/schema pairings before rolling deployments."""


def _run[T](action: Callable[[], T]) -> T:
    try:
        return action()
    except SchemaHandshakeError as exc:
        error_console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc


@app.command("snapshot-app")
def snapshot_app(
    source: Annotated[Path, typer.Argument(help="Python file or source directory to scan.")],
    version: Annotated[str, typer.Option("--version-name", help="Application version label.")],
    output: Annotated[Path, typer.Option("--output", "-o", help="Snapshot JSON path.")],
) -> None:
    """Capture SQLAlchemy/SQLModel requirements without importing application code."""

    snapshot = _run(lambda: capture_application(source, version))
    _run(lambda: write_json(output, snapshot))
    console.print(
        f"[green]Application snapshot written:[/green] {output} "
        f"({len(snapshot.tables)} tables, {len(snapshot.unknowns)} unknowns)"
    )


@app.command("snapshot-schema")
def snapshot_schema(
    source: Annotated[Path, typer.Argument(help="Ordered PostgreSQL .sql file or directory.")],
    version: Annotated[str, typer.Option("--version-name", help="Schema version label.")],
    output: Annotated[Path, typer.Option("--output", "-o", help="Snapshot JSON path.")],
) -> None:
    """Build a PostgreSQL structural snapshot from ordered DDL."""

    snapshot = _run(lambda: capture_schema_ddl(source, version))
    _run(lambda: write_json(output, snapshot))
    console.print(
        f"[green]Schema snapshot written:[/green] {output} "
        f"({len(snapshot.tables)} tables, {len(snapshot.unknowns)} unknowns)"
    )


@app.command("snapshot-postgres")
def snapshot_postgres(
    version: Annotated[str, typer.Option("--version-name", help="Schema version label.")],
    output: Annotated[Path, typer.Option("--output", "-o", help="Snapshot JSON path.")],
    database_url: Annotated[
        str,
        typer.Option(
            "--database-url",
            envvar="DATABASE_URL",
            help="PostgreSQL URL; prefer the DATABASE_URL environment variable.",
        ),
    ],
) -> None:
    """Capture a live PostgreSQL catalog using a read-only transaction."""

    snapshot = _run(lambda: capture_postgres(database_url, version))
    _run(lambda: write_json(output, snapshot))
    console.print(
        f"[green]Schema snapshot written:[/green] {output} ({len(snapshot.tables)} tables)"
    )


def _emit_report(
    report: CompatibilityReport, output_format: OutputFormat, output: Path | None
) -> None:
    if output_format == OutputFormat.JSON:
        payload = report.model_dump_json(indent=2, exclude_none=True) + "\n"
    elif output_format == OutputFormat.MARKDOWN:
        payload = render_markdown(report)
    else:
        payload = render_terminal(report, color=output is None)
    if output:
        _run(lambda: write_text(output, payload))
        console.print(f"[green]Report written:[/green] {output}")
    else:
        typer.echo(payload, nl=False)


@app.command()
def verify(
    old_app: Annotated[Path, typer.Option("--old-app", help="Old application snapshot JSON.")],
    new_app: Annotated[Path, typer.Option("--new-app", help="New application snapshot JSON.")],
    old_schema: Annotated[Path, typer.Option("--old-schema", help="Old schema snapshot JSON.")],
    new_schema: Annotated[Path, typer.Option("--new-schema", help="New schema snapshot JSON.")],
    policy: Annotated[
        PolicyChoice, typer.Option(help="Release gate to enforce.")
    ] = PolicyChoice.FORWARD,
    output_format: Annotated[
        OutputFormat, typer.Option("--format", help="Report format.")
    ] = OutputFormat.TERMINAL,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write report to this path.")
    ] = None,
    history_db: Annotated[
        Path | None,
        typer.Option("--history-db", help="Optionally record the report in this SQLite database."),
    ] = None,
) -> None:
    """Evaluate the four application/schema compatibility pairings."""

    old_application = _run(lambda: load_application_snapshot(old_app))
    new_application = _run(lambda: load_application_snapshot(new_app))
    old_schema_snapshot = _run(lambda: load_schema_snapshot(old_schema))
    new_schema_snapshot = _run(lambda: load_schema_snapshot(new_schema))
    report = evaluate_matrix(
        old_application, new_application, old_schema_snapshot, new_schema_snapshot
    )
    _emit_report(report, output_format, output)
    if history_db:
        run_id = _run(lambda: HistoryStore(history_db).record(report))
        console.print(f"[dim]Recorded history run {run_id}[/dim]")
    if not policy_satisfied(report, policy.value):
        raise typer.Exit(code=1)


@app.command("history")
def list_history(
    database: Annotated[Path, typer.Argument(help="SQLite history database path.")],
    limit: Annotated[int, typer.Option(min=1, max=100)] = 20,
) -> None:
    """List recent locally recorded verification runs."""

    rows = _run(lambda: HistoryStore(database).recent(limit))
    table = Table("Run ID", "Created", "Forward", "Rollback", "Strict")
    for row in rows:
        table.add_row(
            str(row["id"]),
            str(row["created_at"]),
            "yes" if row["forward_ready"] else "no",
            "yes" if row["rollback_ready"] else "no",
            "yes" if row["strict_ready"] else "no",
        )
    console.print(table)


@app.command()
def demo(
    output_format: Annotated[OutputFormat, typer.Option("--format")] = OutputFormat.TERMINAL,
) -> None:
    """Run the bundled expand-first example without a database."""

    demo_root = Path(__file__).parent / "demo"
    old_application = capture_application(demo_root / "old_app.py", "app-v1")
    new_application = capture_application(demo_root / "new_app.py", "app-v2")
    old_schema = capture_schema_ddl(demo_root / "old_schema.sql", "schema-v1")
    new_schema = capture_schema_ddl(demo_root / "new_schema.sql", "schema-v2")
    report = evaluate_matrix(old_application, new_application, old_schema, new_schema)
    _emit_report(report, output_format, None)


if __name__ == "__main__":  # pragma: no cover
    app()
