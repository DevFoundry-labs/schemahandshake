"""Optional local SQLite verification history."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from schemahandshake.domain import CompatibilityReport
from schemahandshake.errors import HistoryError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schemahandshake_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR IGNORE INTO schemahandshake_meta(key, value) VALUES ('schema_version', '1');
CREATE TABLE IF NOT EXISTS verification_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    forward_ready INTEGER NOT NULL CHECK (forward_ready IN (0, 1)),
    rollback_ready INTEGER NOT NULL CHECK (rollback_ready IN (0, 1)),
    strict_ready INTEGER NOT NULL CHECK (strict_ready IN (0, 1)),
    report_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verification_runs_created_at
    ON verification_runs(created_at DESC);
"""


class HistoryStore:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=5)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)
            return connection
        except sqlite3.Error as exc:
            raise HistoryError(f"cannot open history database {self.path}: {exc}") from exc

    def record(self, report: CompatibilityReport) -> str:
        run_id = str(uuid.uuid4())
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO verification_runs(
                        id, created_at, forward_ready, rollback_ready, strict_ready, report_json
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        report.generated_at.isoformat(),
                        report.decision.forward_rollout_ready,
                        report.decision.app_rollback_ready,
                        report.decision.strict_ready,
                        report.model_dump_json(exclude_none=True),
                    ),
                )
        except sqlite3.Error as exc:
            raise HistoryError(f"cannot record verification history: {exc}") from exc
        return run_id

    def recent(self, limit: int = 20) -> list[dict[str, str | bool]]:
        if not 1 <= limit <= 100:
            raise HistoryError("history limit must be between 1 and 100")
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT id, created_at, forward_ready, rollback_ready, strict_ready
                    FROM verification_runs ORDER BY created_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        except sqlite3.Error as exc:
            raise HistoryError(f"cannot read verification history: {exc}") from exc
        return [
            {
                "id": str(row[0]),
                "created_at": str(row[1]),
                "forward_ready": bool(row[2]),
                "rollback_ready": bool(row[3]),
                "strict_ready": bool(row[4]),
            }
            for row in rows
        ]
