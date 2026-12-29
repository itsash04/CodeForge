from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from codeforge.patching import PatchError, apply_patch, validate_patch
from codeforge.sandbox import DockerSandboxRunner
from codeforge.workspace import WorkspaceError, resolve_workspace, workspace_fingerprint


def test_patch_applies_and_changes_fingerprint(project: Path) -> None:
    before = workspace_fingerprint(project)
    patch = (
        "--- a/pricing.py\n"
        "+++ b/pricing.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def calculate_discount(price: float, percent: float) -> float:\n"
        "-    return price - percent\n"
        "+    return price * (1 - percent / 100)\n"
    )
    assert validate_patch(patch) == ("pricing.py",)
    apply_patch(project, patch)
    assert "percent / 100" in (project / "pricing.py").read_text(encoding="utf-8")
    assert workspace_fingerprint(project) != before


def test_patch_rejects_path_traversal() -> None:
    patch = (
        "--- a/../../outside.txt\n"
        "+++ b/../../outside.txt\n"
        "@@ -1 +1 @@\n-old\n+new\n"
    )
    with pytest.raises(PatchError, match="Unsafe patch path"):
        validate_patch(patch)


def test_patch_rejects_secret_files() -> None:
    patch = (
        "--- a/.env\n"
        "+++ b/.env\n"
        "@@ -1 +1 @@\n-KEY=old\n+KEY=new\n"
    )
    with pytest.raises(PatchError, match="protected file"):
        validate_patch(patch)


def test_workspace_must_be_inside_allowlist(project: Path, tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="outside CODEFORGE_ALLOWED_ROOTS"):
        resolve_workspace(str(project), [tmp_path / "unrelated"])


def test_fingerprint_detects_added_symlink(project: Path, tmp_path: Path) -> None:
    before = workspace_fingerprint(project)
    outside = tmp_path / "outside.txt"
    outside.write_text("not in workspace", encoding="utf-8")
    (project / "link.txt").symlink_to(outside)
    assert workspace_fingerprint(project) != before


def test_docker_runner_fails_closed_without_docker(project: Path, monkeypatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    result = DockerSandboxRunner().run(project)
    assert not result.passed
    assert result.exit_code == 127
    assert "never falls back" in result.stderr


def test_patch_rejects_protected_path_even_when_diff_header_disagrees() -> None:
    patch = (
        "diff --git a/safe.txt b/safe.txt\n"
        "--- a/.env\n"
        "+++ b/.env\n"
        "@@ -1 +1 @@\n-KEY=old\n+KEY=new\n"
    )
    with pytest.raises(PatchError, match="protected file"):
        validate_patch(patch)


def test_patch_rejects_symlink_mode_change() -> None:
    patch = (
        "diff --git a/link b/link\n"
        "new file mode 120000\n"
        "--- /dev/null\n"
        "+++ b/link\n"
        "@@ -0,0 +1 @@\n+../../outside\n"
    )
    with pytest.raises(PatchError, match="regular-file mode"):
        validate_patch(patch)


def test_patch_rejects_protected_rename_source() -> None:
    patch = (
        "diff --git a/safe.txt b/safe.txt\n"
        "rename from .env\n"
        "rename to safe.txt\n"
    )
    with pytest.raises(PatchError, match="protected file"):
        validate_patch(patch)
