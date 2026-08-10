"""Validated and atomic snapshot/report file I/O."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from schemahandshake.domain import ApplicationSnapshot, CompatibilityReport, SchemaSnapshot
from schemahandshake.errors import SnapshotError

SnapshotT = TypeVar("SnapshotT", ApplicationSnapshot, SchemaSnapshot, CompatibilityReport)


def _load[SnapshotT: BaseModel](path: Path, model: type[SnapshotT]) -> SnapshotT:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return model.model_validate(data)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise SnapshotError(f"cannot load {path}: {exc}") from exc


def load_application_snapshot(path: Path) -> ApplicationSnapshot:
    return _load(path, ApplicationSnapshot)


def load_schema_snapshot(path: Path) -> SchemaSnapshot:
    return _load(path, SchemaSnapshot)


def write_text(path: Path, payload: str) -> None:
    """Atomically write UTF-8 text."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        Path(temporary).replace(path)
    except OSError as exc:
        raise SnapshotError(f"cannot write {path}: {exc}") from exc


def write_json(
    path: Path, model: ApplicationSnapshot | SchemaSnapshot | CompatibilityReport
) -> None:
    """Atomically write a model as stable indented UTF-8 JSON."""

    write_text(path, model.model_dump_json(indent=2, exclude_none=True) + "\n")
