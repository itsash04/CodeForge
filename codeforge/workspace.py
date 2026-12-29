"""Safe workspace discovery, context collection and immutable snapshots."""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterable
from pathlib import Path

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "dist",
    "build",
    ".next",
    ".codeforge",
}
IGNORED_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "credentials.json",
    "service-account.json",
    "secrets.json",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".DS_Store",
}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".crt", ".cer", ".jks", ".token"}
MAX_SNAPSHOT_FILES = 2_000
MAX_SNAPSHOT_BYTES = 100 * 1024 * 1024


class WorkspaceError(ValueError):
    """Raised when a workspace is outside the configured safety boundary."""


def resolve_workspace(path_value: str | Path, allowed_roots: Iterable[Path]) -> Path:
    candidate = Path(path_value).expanduser().resolve()
    if not candidate.exists() or not candidate.is_dir():
        raise WorkspaceError("Workspace must be an existing directory.")

    resolved_roots = [Path(root).expanduser().resolve() for root in allowed_roots]
    if not any(candidate == root or candidate.is_relative_to(root) for root in resolved_roots):
        raise WorkspaceError(
            "Workspace is outside CODEFORGE_ALLOWED_ROOTS. Add its parent directory to .env."
        )
    if candidate == Path(candidate.anchor):
        raise WorkspaceError("The filesystem root cannot be used as a workspace.")
    return candidate


def _is_ignored(relative: Path) -> bool:
    if any(part in IGNORED_DIRS for part in relative.parts):
        return True
    name = relative.name
    if name in IGNORED_FILES or name.startswith(".env."):
        return True
    if relative.suffix.lower() in SECRET_SUFFIXES:
        return True
    return False


def iter_workspace_files(root: Path) -> list[Path]:
    """Return stable, safe, regular-file paths without following symlinks."""
    files: list[Path] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in IGNORED_DIRS and not (current_path / name).is_symlink()
        )
        for filename in sorted(filenames):
            file_path = current_path / filename
            relative = file_path.relative_to(root)
            if _is_ignored(relative) or file_path.is_symlink() or not file_path.is_file():
                continue
            files.append(file_path)
    return sorted(files, key=lambda item: item.relative_to(root).as_posix())


def workspace_fingerprint(root: Path) -> str:
    """Hash file names, executable bits, symlink targets and contents."""
    digest = hashlib.sha256()
    # Include symlinks as metadata so a newly introduced link invalidates approval.
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        relative_current = current_path.relative_to(root)
        for name in sorted([*dirnames, *filenames]):
            target = current_path / name
            relative = (relative_current / name).as_posix()
            if _is_ignored(Path(relative)):
                continue
            if target.is_symlink():
                digest.update(b"SYMLINK\0")
                digest.update(relative.encode("utf-8"))
                digest.update(b"\0")
                digest.update(os.readlink(target).encode("utf-8", errors="replace"))
                digest.update(b"\0")
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in IGNORED_DIRS and not (current_path / name).is_symlink()
        )
    for file_path in iter_workspace_files(root):
        relative = file_path.relative_to(root).as_posix()
        stat = file_path.stat()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(f"{stat.st_mode & 0o777:o}".encode("ascii"))
        digest.update(b"\0")
        with file_path.open("rb") as file_handle:
            for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def copy_workspace(source: Path, destination: Path) -> None:
    """Copy a bounded workspace without VCS, dependency, secret, or symlink content."""
    files = iter_workspace_files(source)
    if len(files) > MAX_SNAPSHOT_FILES:
        raise WorkspaceError(
            f"Workspace has {len(files):,} files; the snapshot limit is {MAX_SNAPSHOT_FILES:,}. "
            "Exclude generated or data folders before running CodeForge."
        )
    total_bytes = sum(path.stat().st_size for path in files)
    if total_bytes > MAX_SNAPSHOT_BYTES:
        raise WorkspaceError(
            f"Workspace snapshot is {total_bytes / (1024 * 1024):.1f} MB; "
            f"the limit is {MAX_SNAPSHOT_BYTES / (1024 * 1024):.0f} MB. "
            "Exclude large datasets, build output, or model files before running CodeForge."
        )
    destination.mkdir(parents=True, exist_ok=True)
    for source_file in files:
        relative = source_file.relative_to(source)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, target, follow_symlinks=False)
    for directory in sorted(
        (path for path in source.rglob("*") if path.is_dir() and not path.is_symlink()),
        key=lambda item: len(item.parts),
    ):
        relative = directory.relative_to(source)
        if _is_ignored(relative) or any(part in IGNORED_DIRS for part in relative.parts):
            continue
        (destination / relative).mkdir(parents=True, exist_ok=True)


def make_candidate_writable(root: Path) -> None:
    """Make only the disposable candidate writable by the sandbox's unprivileged uid."""
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        current_path.chmod(0o777)
        for name in filenames:
            target = current_path / name
            if not target.is_symlink():
                executable_bits = target.stat().st_mode & 0o111
                target.chmod(0o666 | executable_bits)
        for name in dirnames:
            target = current_path / name
            if not target.is_symlink():
                target.chmod(0o777)
