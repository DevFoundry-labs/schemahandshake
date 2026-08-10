"""Human and machine report renderers over the same domain object."""

from __future__ import annotations

from io import StringIO

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from schemahandshake.domain import CompatibilityReport, MatrixCell, Status

_LABELS = {
    "old_app_old_schema": "Old app x old schema",
    "old_app_new_schema": "Old app x new schema",
    "new_app_old_schema": "New app x old schema",
    "new_app_new_schema": "New app x new schema",
}


def _status_text(status: Status) -> Text:
    styles = {Status.PASS: "bold green", Status.WARN: "bold yellow", Status.FAIL: "bold red"}
    return Text(status.value, style=styles[status])


def render_terminal(report: CompatibilityReport, *, color: bool = True) -> str:
    output = StringIO()
    console = Console(
        file=output, force_terminal=color, color_system="standard" if color else None, width=110
    )
    table = Table(title="SchemaHandshake compatibility matrix", show_lines=True, box=box.ASCII)
    table.add_column("Pairing", style="bold")
    table.add_column("Application")
    table.add_column("Schema")
    table.add_column("Status")
    table.add_column("Findings", justify="right")
    for cell in report.cells:
        table.add_row(
            _LABELS[cell.key],
            cell.application_version,
            cell.schema_version_name,
            _status_text(cell.status),
            str(len(cell.findings)),
        )
    console.print(table)
    console.print(
        f"Forward rollout: {'READY' if report.decision.forward_rollout_ready else 'BLOCKED'} | "
        f"App rollback: {'READY' if report.decision.app_rollback_ready else 'BLOCKED'} | "
        f"Strict: {'READY' if report.decision.strict_ready else 'BLOCKED'}"
    )
    for cell in report.cells:
        if cell.findings:
            console.print(f"\n[bold]{_LABELS[cell.key]}[/bold]")
            for finding in cell.findings:
                evidence = ", ".join(
                    f"{item.path}:{item.line}" if item.line else item.path
                    for item in finding.evidence
                )
                suffix = f" [{evidence}]" if evidence else ""
                console.print(
                    f"- {finding.severity.value.upper()} {finding.code}: {finding.message}{suffix}"
                )
    return output.getvalue()


def _finding_markdown(cell: MatrixCell) -> str:
    if not cell.findings:
        return "No findings."
    lines: list[str] = []
    for finding in cell.findings:
        evidence = ", ".join(
            f"`{item.path}:{item.line}`" if item.line else f"`{item.path}`"
            for item in finding.evidence
        )
        suffix = f" Evidence: {evidence}." if evidence else ""
        lines.append(
            f"- **{finding.severity.value.upper()} `{finding.code}`:** {finding.message}.{suffix}"
        )
    return "\n".join(lines)


def render_markdown(report: CompatibilityReport) -> str:
    lines = [
        "# SchemaHandshake Compatibility Report",
        "",
        "| Pairing | Application | Schema | Status | Findings |",
        "|---|---|---|---:|---:|",
    ]
    for cell in report.cells:
        lines.append(
            f"| {_LABELS[cell.key]} | `{cell.application_version}` | "
            f"`{cell.schema_version_name}` | "
            f"**{cell.status.value}** | {len(cell.findings)} |"
        )
    lines.extend(
        [
            "",
            "## Release decision",
            "",
            "- Forward rollout: "
            f"**{'READY' if report.decision.forward_rollout_ready else 'BLOCKED'}**",
            "- Application rollback: "
            f"**{'READY' if report.decision.app_rollback_ready else 'BLOCKED'}**",
            f"- Strict readiness: **{'READY' if report.decision.strict_ready else 'BLOCKED'}**",
            "",
        ]
    )
    for rationale in report.decision.rationale:
        lines.append(f"- {rationale}")
    for cell in report.cells:
        lines.extend(["", f"## {_LABELS[cell.key]}", "", _finding_markdown(cell)])
    return "\n".join(lines) + "\n"
