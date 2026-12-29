"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _expand_path(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(value))).resolve()


def _parse_roots(value: str | None) -> tuple[Path, ...]:
    if value:
        roots = tuple(_expand_path(part.strip()) for part in value.split(",") if part.strip())
        if roots:
            return roots
    return (
        (Path.home() / "Developer").resolve(),
        (Path.home() / "Projects").resolve(),
        Path.cwd().resolve(),
    )


@dataclass(frozen=True, slots=True)
class Settings:
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    ollama_timeout_seconds: float = 240.0
    allowed_roots: tuple[Path, ...] = ()
    home: Path = Path.home() / ".codeforge"
    sandbox_image: str = "codeforge-sandbox:py311"
    max_file_count: int = 80
    max_context_chars: int = 24_000
    max_patch_bytes: int = 262_144
    max_repair_attempts: int = 3

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(override=False)
        return cls(
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
            ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "240")),
            allowed_roots=_parse_roots(os.getenv("CODEFORGE_ALLOWED_ROOTS")),
            home=_expand_path(os.getenv("CODEFORGE_HOME", "~/.codeforge")),
            sandbox_image=os.getenv("CODEFORGE_SANDBOX_IMAGE", "codeforge-sandbox:py311"),
            max_file_count=int(os.getenv("CODEFORGE_MAX_FILE_COUNT", "80")),
            max_context_chars=int(os.getenv("CODEFORGE_MAX_CONTEXT_CHARS", "24000")),
            max_patch_bytes=int(os.getenv("CODEFORGE_MAX_PATCH_BYTES", "262144")),
        )
