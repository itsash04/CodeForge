"""Application service: orchestration, approval gates, backups and rollback."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from codeforge.agent import CodeForgeAgent
from codeforge.config import Settings
from codeforge.ollama import OllamaClient
from codeforge.run_store import RunStore
from codeforge.sandbox import DockerSandboxRunner
from codeforge.workspace import resolve_workspace, workspace_fingerprint


class ApprovalError(ValueError):
    """Raised when an approval or rollback precondition is not satisfied."""


class CodeForgeService:
    def __init__(
        self,
        settings: Settings,
        model: Any | None = None,
        runner: Any | None = None,
    ) -> None:
        self.settings = settings
        self.store = RunStore(settings.home)
        self.model = model or OllamaClient(
            settings.ollama_base_url,
            settings.ollama_model,
            settings.ollama_timeout_seconds,
        )
        self.runner = runner or DockerSandboxRunner(settings.sandbox_image)
        self.agent = CodeForgeAgent(
            self.model,
            self.runner,
            max_patch_bytes=settings.max_patch_bytes,
            max_file_count=settings.max_file_count,
            max_context_chars=settings.max_context_chars,
        )
        self._lock = threading.RLock()

    def validate_workspace(self, path_value: str) -> dict[str, str]:
        workspace = resolve_workspace(path_value, self.settings.allowed_roots)
        return {
            "path": str(workspace),
            "fingerprint": workspace_fingerprint(workspace),
        }

    def create_run(
        self,
        workspace_path: str,
        objective: str,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        workspace = resolve_workspace(workspace_path, self.settings.allowed_roots)
        objective = objective.strip()
        if not objective:
            raise ValueError("Describe the change you want CodeForge to make.")
        if len(objective) > 2_000:
            raise ValueError("The request must be 2,000 characters or fewer.")
        max_attempts = max(1, min(int(max_attempts), self.settings.max_repair_attempts))
        base_fingerprint = workspace_fingerprint(workspace)
        run_id = str(uuid.uuid4())
        record: dict[str, Any] = {
            "id": run_id,
            "project_path": str(workspace),
            "objective": objective,
            "status": "running",
            "max_attempts": max_attempts,
            "attempts": [],
            "test_result": {},
            "changed_paths": [],
            "base_fingerprint": base_fingerprint,
            "patch_sha256": "",
            "error": "",
        }
        run_dir = self.store.create(record)

        try:
            result = self.agent.run(
                run_id=run_id,
                workspace=workspace,
                run_dir=run_dir,
                objective=objective,
                max_attempts=max_attempts,
            )
            patch = result.get("patch", "")
            if patch:
                self.store.write_patch(run_id, patch)
            record.update(
                {
                    "status": result.get("status", "failed"),
                    "attempts": result.get("attempt_log", []),
                    "test_result": result.get("test_result", {}),
                    "changed_paths": result.get("changed_paths", []),
                    "patch_sha256": result.get("patch_sha256", ""),
                    "error": result.get("fatal_error") or result.get("validation_error", ""),
                }
            )
            if record["status"] != "ready_for_review" and not record["error"]:
                record["error"] = "The agent could not produce a patch that passed validation."
        except Exception as exc:  # Persist a terminal state rather than losing the run history.
            record.update({"status": "failed", "error": f"Unexpected agent failure: {exc}"})
        finally:
            for candidate in run_dir.glob("candidate-*"):
                if candidate.is_dir() and not candidate.is_symlink():
                    shutil.rmtree(candidate, ignore_errors=True)
        self.store.save(record)
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        record = self.store.load(run_id)
        record["patch"] = self.store.read_patch(run_id)
        return record

    def approve(self, run_id: str, patch_sha256: str) -> dict[str, Any]:
        with self._lock:
            record = self.store.load(run_id)
            if record["status"] != "ready_for_review":
                raise ApprovalError("Only a run that passed validation can be approved.")
            patch = self.store.read_patch(run_id)
            actual_digest = hashlib.sha256(patch.encode("utf-8")).hexdigest()
            if not patch or actual_digest != record.get("patch_sha256"):
                raise ApprovalError("The saved patch failed its integrity check. Approval blocked.")
            if patch_sha256 != actual_digest:
                raise ApprovalError("The patch changed after review. Refresh and review it again.")

            workspace = resolve_workspace(record["project_path"], self.settings.allowed_roots)
            if workspace_fingerprint(workspace) != record["base_fingerprint"]:
                raise ApprovalError(
                    "Workspace changed after this run started. No files were modified; create a new run."
                )

            changed_paths = record.get("changed_paths", [])
            run_dir = self.store.run_dir(run_id)
            backup_dir = run_dir / "backup"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_manifest: list[dict[str, Any]] = []
            for relative in changed_paths:
                target = workspace / relative
                current = workspace
                for component in Path(relative).parts[:-1]:
                    current = current / component
                    if current.is_symlink():
                        raise ApprovalError(
                            f"Cannot approve a patch traversing symlink: {relative}"
                        )
                if target.is_symlink():
                    raise ApprovalError(f"Cannot approve a patch that targets symlink: {relative}")
                existed = target.exists()
                entry: dict[str, Any] = {"path": relative, "existed": existed}
                if existed:
                    if not target.is_file():
                        raise ApprovalError(f"Cannot back up a non-file patch target: {relative}")
                    data = target.read_bytes()
                    backup_path = backup_dir / relative
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    backup_path.write_bytes(data)
                    entry["mode"] = target.stat().st_mode & 0o777
                    entry["sha256"] = hashlib.sha256(data).hexdigest()
                backup_manifest.append(entry)

            # The diff is checked again at the moment it is applied.
            from codeforge.patching import apply_patch

            manifest_path = run_dir / "backup-manifest.json"
            manifest_path.write_text(json.dumps(backup_manifest, indent=2), encoding="utf-8")
            if workspace_fingerprint(workspace) != record["base_fingerprint"]:
                raise ApprovalError(
                    "Workspace changed while the backup was being prepared. No patch was applied."
                )
            apply_patch(workspace, patch, max_bytes=self.settings.max_patch_bytes)
            applied_fingerprint = workspace_fingerprint(workspace)

            record.update(
                {
                    "status": "approved",
                    "applied_fingerprint": applied_fingerprint,
                    "approved_at": datetime.now(UTC).isoformat(),
                }
            )
            self.store.save(record)
            return self.get_run(run_id)

    def rollback(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            record = self.store.load(run_id)
            if record["status"] != "approved":
                raise ApprovalError("Only an approved run can be rolled back.")
            workspace = resolve_workspace(record["project_path"], self.settings.allowed_roots)
            if workspace_fingerprint(workspace) != record.get("applied_fingerprint"):
                raise ApprovalError(
                    "Workspace changed after approval. Rollback is blocked to protect newer edits."
                )
            run_dir = self.store.run_dir(run_id)
            manifest_path = run_dir / "backup-manifest.json"
            if not manifest_path.exists():
                raise ApprovalError("Backup manifest is missing; rollback cannot be performed safely.")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self._restore_backup(workspace, run_dir / "backup", manifest)
            restored = workspace_fingerprint(workspace)
            if restored != record["base_fingerprint"]:
                raise ApprovalError("Rollback verification failed; inspect the workspace manually.")
            record.update({"status": "rolled_back", "rolled_back_fingerprint": restored})
            self.store.save(record)
            return self.get_run(run_id)

    @staticmethod
    def _restore_backup(
        workspace: Path, backup_dir: Path, manifest: list[dict[str, Any]]
    ) -> None:
        prepared: list[tuple[dict[str, Any], Path, bytes | None]] = []
        for entry in manifest:
            relative = Path(entry["path"])
            if relative.is_absolute() or ".." in relative.parts or "\\" in entry["path"]:
                raise ApprovalError("Unsafe backup path; restore aborted.")
            target = workspace / relative
            current = workspace
            for component in relative.parts[:-1]:
                current = current / component
                if current.is_symlink():
                    raise ApprovalError(f"Refusing to traverse symlink during restore: {relative}")
            if target.is_symlink():
                raise ApprovalError(f"Refusing to overwrite symlink during restore: {relative}")

            data: bytes | None = None
            if entry["existed"]:
                source = backup_dir / relative
                data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                    raise ApprovalError(f"Backup integrity check failed for {relative}.")
            prepared.append((entry, target, data))

        for entry, target, data in prepared:
            if entry["existed"]:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    prefix=".codeforge-restore-", dir=target.parent, delete=False
                ) as temporary_file:
                    temporary_file.write(data or b"")
                    temporary_path = Path(temporary_file.name)
                temporary_path.chmod(entry.get("mode", 0o644))
                os.replace(temporary_path, target)
            elif target.exists():
                target.unlink()
