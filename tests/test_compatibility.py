from schemahandshake.compatibility import evaluate_matrix, policy_satisfied
from schemahandshake.domain import (
    ApplicationSnapshot,
    Column,
    Evidence,
    SchemaSnapshot,
    Status,
    Table,
    TypeFamily,
    Unknown,
)


def _app(
    version: str, columns: tuple[Column, ...], *, unknown: bool = False
) -> ApplicationSnapshot:
    unknowns = (
        (
            Unknown(
                code="dynamic-sql",
                message="dynamic",
                evidence=Evidence(path="models.py", line=1, detail="test"),
            ),
        )
        if unknown
        else ()
    )
    return ApplicationSnapshot(
        version=version,
        source="test",
        tables=(Table(name="users", columns=columns),),
        unknowns=unknowns,
    )


def _schema(version: str, columns: tuple[Column, ...]) -> SchemaSnapshot:
    return SchemaSnapshot(
        version=version,
        source="test.sql",
        tables=(Table(name="users", columns=columns),),
    )


ID = Column(name="id", type_family=TypeFamily.INTEGER, raw_type="BIGINT")
EMAIL = Column(name="email", type_family=TypeFamily.TEXT, raw_type="TEXT")
DISPLAY = Column(name="display_name", type_family=TypeFamily.TEXT, raw_type="TEXT")


def test_expand_first_matrix_separates_rollout_and_rollback() -> None:
    report = evaluate_matrix(
        _app("app-v1", (ID, EMAIL)),
        _app("app-v2", (ID, EMAIL, DISPLAY)),
        _schema("schema-v1", (ID, EMAIL)),
        _schema("schema-v2", (ID, EMAIL, DISPLAY)),
    )

    statuses = {cell.key: cell.status for cell in report.cells}
    assert statuses["new_app_old_schema"] == Status.FAIL
    assert report.decision.forward_rollout_ready is True
    assert report.decision.app_rollback_ready is False
    assert policy_satisfied(report, "forward") is True
    assert policy_satisfied(report, "rollback") is False
    assert policy_satisfied(report, "strict") is False


def test_missing_table_and_type_change_block_rollout() -> None:
    old_schema = _schema("old", (ID, EMAIL))
    new_schema = SchemaSnapshot(version="new", source="new.sql", tables=())
    report = evaluate_matrix(
        _app("old", (ID, EMAIL)), _app("new", (ID, EMAIL)), old_schema, new_schema
    )
    assert report.decision.forward_rollout_ready is False
    assert any(f.code == "missing-table" for f in report.cells[1].findings)

    bad_type = _schema("bad", (Column(name="id", type_family=TypeFamily.TEXT), EMAIL))
    report = evaluate_matrix(
        _app("old", (ID, EMAIL)), _app("new", (ID, EMAIL)), old_schema, bad_type
    )
    assert any(f.code == "incompatible-type" for f in report.cells[1].findings)


def test_unknowns_warn_and_block_strict_only() -> None:
    app = _app("v1", (Column(name="id", type_family=TypeFamily.UNKNOWN),), unknown=True)
    schema = _schema("v1", (ID,))
    report = evaluate_matrix(app, app, schema, schema)
    assert all(cell.status == Status.WARN for cell in report.cells)
    assert report.decision.forward_rollout_ready is True
    assert report.decision.strict_ready is False
    assert {finding.code for finding in report.cells[0].findings} == {
        "dynamic-sql",
        "unknown-type-compatibility",
    }
