"""Filesystem-backed, human-readable run history and patch artifacts."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class RunNotFoundError(KeyError):
    pass


class RunStore:
    def __init__(self, home: Path) -> None:
        self.home = home.expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.home.chmod(0o700)
        self.runs_dir = self.home / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.chmod(0o700)

    def run_dir(self, run_id: str) -> Path:
        # UUID-style IDs are used by the service; reject separators defensively.
        if not run_id or any(char not in "0123456789abcdef-" for char in run_id.lower()):
            raise RunNotFoundError(run_id)
        path = (self.runs_dir / run_id).resolve()
        if not path.is_relative_to(self.runs_dir.resolve()):
            raise RunNotFoundError(run_id)
        return path

    def create(self, record: dict[str, Any]) -> Path:
        run_dir = self.run_dir(str(record["id"]))
        run_dir.mkdir(parents=True, exist_ok=False)
        run_dir.chmod(0o700)
        record["created_at"] = datetime.now(UTC).isoformat()
        record["updated_at"] = record["created_at"]
        self.save(record)
        return run_dir

    def save(self, record: dict[str, Any]) -> None:
        run_dir = self.run_dir(str(record["id"]))
        run_dir.mkdir(parents=True, exist_ok=True)
        run_dir.chmod(0o700)
        record["updated_at"] = datetime.now(UTC).isoformat()
        target = run_dir / "run.json"
        temporary = run_dir / "run.json.tmp"
        temporary.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temporary, target)

    def load(self, run_id: str) -> dict[str, Any]:
        target = self.run_dir(run_id) / "run.json"
        if not target.exists():
            raise RunNotFoundError(run_id)
        return json.loads(target.read_text(encoding="utf-8"))

    def write_patch(self, run_id: str, patch: str) -> None:
        run_dir = self.run_dir(run_id)
        (run_dir / "patch.diff").write_text(patch, encoding="utf-8")

    def read_patch(self, run_id: str) -> str:
        target = self.run_dir(run_id) / "patch.diff"
        return target.read_text(encoding="utf-8") if target.exists() else ""
