import sys
from types import SimpleNamespace, TracebackType
from typing import Any, Self

import pytest

from schemahandshake.errors import ExtractionError
from schemahandshake.extractors.postgres import capture_postgres


class _FakeResult:
    def fetchall(self) -> list[tuple[str, str, str, str, str, bool, bool]]:
        return [("public", "users", "id", "bigint", "int8", False, True)]


class _FakeConnection:
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        return None

    def execute(self, query: str) -> _FakeResult | None:
        return _FakeResult() if "information_schema" in query else None


def test_capture_postgres_uses_catalog_without_leaking_url(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = SimpleNamespace(connect=lambda _url: _FakeConnection())
    monkeypatch.setitem(sys.modules, "psycopg", fake)
    snapshot = capture_postgres("postgresql://user:secret@example/db", "live")
    assert snapshot.source == "postgresql-catalog"
    assert snapshot.table_map()["public.users"].column_map()["id"].raw_type == "int8"
    assert "secret" not in snapshot.model_dump_json()


def test_capture_postgres_rejects_wrong_scheme_and_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ExtractionError, match="only postgresql"):
        capture_postgres("mysql://localhost/db", "bad")

    def broken(_url: str) -> Any:
        raise RuntimeError("offline")

    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=broken))
    with pytest.raises(ExtractionError, match="catalog capture failed"):
        capture_postgres("postgresql://localhost/db", "bad")
