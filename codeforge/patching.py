"""Validation and application of unified diffs."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

from codeforge.workspace import IGNORED_DIRS, IGNORED_FILES, SECRET_SUFFIXES


class PatchError(ValueError):
    """Raised for malformed or unsafe patches."""


PATH_HEADER = re.compile(r"^(?:---|\+\+\+)\s+([^\t\n]+)", re.MULTILINE)
DIFF_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)
RENAME_HEADER = re.compile(r"^(?:rename from|rename to|copy from|copy to) (.+)$", re.MULTILINE)


def _normalize_patch_path(raw_path: str) -> str | None:
    raw_path = raw_path.strip().split("\t", 1)[0]
    if raw_path.startswith('"') or raw_path.endswith('"') or "'" in raw_path:
        raise PatchError("Quoted patch paths are not supported.")
    if raw_path == "/dev/null":
        return None
    if raw_path.startswith(("a/", "b/")):
        raw_path = raw_path[2:]
    path = PurePosixPath(raw_path)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise PatchError(f"Unsafe patch path: {raw_path}")
    if "\\" in raw_path or ":" in path.parts[0]:
        raise PatchError(f"Unsafe patch path: {raw_path}")
    if any(part in IGNORED_DIRS or part in {".ssh", ".aws"} for part in path.parts):
        raise PatchError(f"Patch targets a protected directory: {raw_path}")
    filename = path.name
    if filename == ".env" or filename.startswith(".env.") or filename in IGNORED_FILES:
        raise PatchError(f"Patch targets a protected file: {raw_path}")
    if path.suffix.lower() in SECRET_SUFFIXES:
        raise PatchError(f"Patch targets a protected file: {raw_path}")
    return path.as_posix()


def validate_patch(patch: str, max_bytes: int = 262_144) -> tuple[str, ...]:
    encoded = patch.encode("utf-8")
    if not encoded.strip():
        raise PatchError("The model returned an empty patch.")
    if len(encoded) > max_bytes:
        raise PatchError(f"Patch exceeds the {max_bytes:,}-byte limit.")
    if "GIT binary patch" in patch or "Binary files " in patch:
        raise PatchError("Binary patches are not supported.")

    paths: set[str] = set()
    for match in DIFF_HEADER.finditer(patch):
        old_path = _normalize_patch_path(match.group(1))
        new_path = _normalize_patch_path(match.group(2))
        if old_path:
            paths.add(old_path)
        if new_path:
            paths.add(new_path)

    # Validate every path-bearing header independently; never trust only diff --git lines.
    for header_pattern in (PATH_HEADER, RENAME_HEADER):
        for match in header_pattern.finditer(patch):
            path = _normalize_patch_path(match.group(1))
            if path:
                paths.add(path)

    for mode_line in re.findall(r"^(?:new file mode|old mode|new mode) (\d+)$", patch, re.MULTILINE):
        if mode_line not in {"100644", "100755"}:
            raise PatchError("Only regular-file mode changes are supported; symlink and submodule changes are blocked.")
    if not paths:
        raise PatchError("No changed file paths were found in the unified diff.")
    return tuple(sorted(paths))


def apply_patch(root: Path, patch: str, max_bytes: int = 262_144) -> tuple[str, ...]:
    """Validate paths, check applicability, then apply with Git (never through a shell)."""
    changed_paths = validate_patch(patch, max_bytes=max_bytes)
    for relative in changed_paths:
        target = root / relative
        # Reject symlink components, even when they would resolve within the workspace.
        current = root
        for component in Path(relative).parts[:-1]:
            current = current / component
            if current.is_symlink():
                raise PatchError(f"Patch cannot traverse symlinks: {relative}")
        parent = target.parent.resolve()
        if parent != root.resolve() and not parent.is_relative_to(root.resolve()):
            raise PatchError(f"Patch path escapes workspace: {relative}")
        if target.is_symlink():
            raise PatchError(f"Patch cannot modify symlinks: {relative}")

    check = subprocess.run(
        ["git", "apply", "--check", "--whitespace=nowarn", "-"],
        input=patch,
        text=True,
        capture_output=True,
        cwd=root,
        check=False,
        timeout=20,
    )
    if check.returncode != 0:
        detail = (check.stderr or check.stdout).strip() or "git apply --check rejected the patch"
        raise PatchError(detail[-3000:])

    applied = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        input=patch,
        text=True,
        capture_output=True,
        cwd=root,
        check=False,
        timeout=20,
    )
    if applied.returncode != 0:
        detail = (applied.stderr or applied.stdout).strip() or "git apply failed"
        raise PatchError(detail[-3000:])
    return changed_paths
