"""Pure application/schema compatibility evaluation and release policy."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from schemahandshake.domain import (
    ApplicationSnapshot,
    CompatibilityReport,
    Finding,
    MatrixCell,
    ReleaseDecision,
    SchemaSnapshot,
    Severity,
    Status,
)
from schemahandshake.type_utils import types_compatible

Policy = Literal["forward", "rollback", "strict"]


def _status(findings: Iterable[Finding]) -> Status:
    severities = {finding.severity for finding in findings}
    if Severity.ERROR in severities:
        return Status.FAIL
    if Severity.WARNING in severities:
        return Status.WARN
    return Status.PASS


def evaluate_pair(
    application: ApplicationSnapshot,
    schema: SchemaSnapshot,
    key: Literal[
        "old_app_old_schema", "old_app_new_schema", "new_app_old_schema", "new_app_new_schema"
    ],
) -> MatrixCell:
    """Evaluate one application snapshot against one schema snapshot."""

    findings: list[Finding] = []
    schema_tables = schema.table_map()
    for unknown in (*application.unknowns, *schema.unknowns):
        findings.append(
            Finding(
                code=unknown.code,
                severity=Severity.WARNING,
                message=unknown.message,
                evidence=(unknown.evidence,),
            )
        )
    for required_table in application.tables:
        qualified = required_table.qualified_name
        provided_table = schema_tables.get(qualified)
        if provided_table is None:
            findings.append(
                Finding(
                    code="missing-table",
                    severity=Severity.ERROR,
                    message=(
                        f"application requires table {qualified}, "
                        "but the schema does not provide it"
                    ),
                    table=qualified,
                    evidence=required_table.evidence,
                )
            )
            continue
        provided_columns = provided_table.column_map()
        for required_column in required_table.columns:
            provided_column = provided_columns.get(required_column.name)
            if provided_column is None:
                findings.append(
                    Finding(
                        code="missing-column",
                        severity=Severity.ERROR,
                        message=(
                            f"application requires column {qualified}.{required_column.name}, "
                            "but the schema does not provide it"
                        ),
                        table=qualified,
                        column=required_column.name,
                        evidence=required_column.evidence + provided_table.evidence,
                    )
                )
                continue
            compatible = types_compatible(required_column.type_family, provided_column.type_family)
            if compatible is False:
                findings.append(
                    Finding(
                        code="incompatible-type",
                        severity=Severity.ERROR,
                        message=(
                            f"{qualified}.{required_column.name} requires "
                            f"{required_column.type_family.value}, but the schema provides "
                            f"{provided_column.type_family.value}"
                        ),
                        table=qualified,
                        column=required_column.name,
                        evidence=required_column.evidence + provided_column.evidence,
                    )
                )
            elif compatible is None:
                findings.append(
                    Finding(
                        code="unknown-type-compatibility",
                        severity=Severity.WARNING,
                        message=(
                            f"type compatibility for {qualified}.{required_column.name} "
                            "cannot be proven "
                            f"({required_column.raw_type or 'unknown'} -> "
                            f"{provided_column.raw_type or 'unknown'})"
                        ),
                        table=qualified,
                        column=required_column.name,
                        evidence=required_column.evidence + provided_column.evidence,
                    )
                )
    ordered = tuple(
        sorted(
            findings,
            key=lambda item: (
                0 if item.severity == Severity.ERROR else 1,
                item.code,
                item.table or "",
                item.column or "",
                item.message,
            ),
        )
    )
    return MatrixCell(
        key=key,
        application_version=application.version,
        schema_version_name=schema.version,
        status=_status(ordered),
        findings=ordered,
    )


def evaluate_matrix(
    old_application: ApplicationSnapshot,
    new_application: ApplicationSnapshot,
    old_schema: SchemaSnapshot,
    new_schema: SchemaSnapshot,
) -> CompatibilityReport:
    """Evaluate all four pairings and calculate rollout/rollback decisions."""

    cells = (
        evaluate_pair(old_application, old_schema, "old_app_old_schema"),
        evaluate_pair(old_application, new_schema, "old_app_new_schema"),
        evaluate_pair(new_application, old_schema, "new_app_old_schema"),
        evaluate_pair(new_application, new_schema, "new_app_new_schema"),
    )
    by_key = {cell.key: cell for cell in cells}
    required_forward = (
        by_key["old_app_old_schema"],
        by_key["old_app_new_schema"],
        by_key["new_app_new_schema"],
    )
    forward_ready = all(cell.status != Status.FAIL for cell in required_forward)
    rollback_ready = forward_ready and by_key["new_app_old_schema"].status != Status.FAIL
    strict_ready = all(cell.status == Status.PASS for cell in cells)
    rationale: list[str] = []
    rationale.append(
        "Forward rollout structural checks have no errors."
        if forward_ready
        else "Forward rollout is blocked by at least one structural compatibility error."
    )
    rationale.append(
        "Application rollback against the old schema has no errors."
        if rollback_ready
        else "Application rollback is not structurally safe against the old schema."
    )
    if not strict_ready:
        rationale.append(
            "Strict readiness is not satisfied because at least one cell fails "
            "or contains unknowns."
        )
    return CompatibilityReport(
        cells=cells,
        decision=ReleaseDecision(
            forward_rollout_ready=forward_ready,
            app_rollback_ready=rollback_ready,
            strict_ready=strict_ready,
            rationale=tuple(rationale),
        ),
    )


def policy_satisfied(report: CompatibilityReport, policy: Policy) -> bool:
    if policy == "forward":
        return report.decision.forward_rollout_ready
    if policy == "rollback":
        return report.decision.app_rollback_ready
    return report.decision.strict_ready
