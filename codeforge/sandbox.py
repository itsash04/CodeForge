"""Docker-only validation runner for untrusted model-generated code."""

from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from codeforge.workspace import make_candidate_writable


@dataclass(slots=True)
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    timed_out: bool = False

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def to_dict(self) -> dict[str, object]:
        return asdict(self) | {"passed": self.passed}


class DockerSandboxRunner:
    """Run only the fixed Ruff + pytest validation command in a constrained container."""

    def __init__(
        self,
        image: str = "codeforge-sandbox:py311",
        timeout_seconds: int = 180,
    ) -> None:
        self.image = image
        self.timeout_seconds = timeout_seconds

    def run(self, candidate: Path) -> SandboxResult:
        docker = shutil.which("docker")
        if docker is None:
            return SandboxResult(
                exit_code=127,
                stdout="",
                stderr=(
                    "Docker was not found. Install and start Docker Desktop, then build the "
                    "CodeForge sandbox image (see README.md). CodeForge never falls back to "
                    "executing generated code directly on the host."
                ),
                duration_seconds=0.0,
            )

        image_check = subprocess.run(
            [docker, "image", "inspect", self.image],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        if image_check.returncode != 0:
            return SandboxResult(
                exit_code=127,
                stdout="",
                stderr=(
                    f"Sandbox image '{self.image}' is not available locally. Build it first using "
                    "the command in README.md. CodeForge will not pull or substitute an image "
                    "implicitly."
                ),
                duration_seconds=0.0,
            )

        make_candidate_writable(candidate)
        command = [
            docker,
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--memory=1g",
            "--cpus=1",
            "--pids-limit=128",
            "--security-opt=no-new-privileges",
            "--cap-drop=ALL",
            "--user=1000:1000",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
            "--mount",
            f"type=bind,src={candidate.resolve()},dst=/workspace",
            "--workdir=/workspace",
            self.image,
            "sh",
            "-lc",
            "ruff check --output-format concise . && python -m pytest -q",
        ]
        started = time.monotonic()
        try:
            completed = subprocess.run(
                command,
                text=True,
                capture_output=True,
                check=False,
                timeout=self.timeout_seconds,
            )
            return SandboxResult(
                exit_code=completed.returncode,
                stdout=completed.stdout[-16_000:],
                stderr=completed.stderr[-16_000:],
                duration_seconds=round(time.monotonic() - started, 3),
            )
        except subprocess.TimeoutExpired as exc:
            return SandboxResult(
                exit_code=124,
                stdout=(exc.stdout or "")[-16_000:] if isinstance(exc.stdout, str) else "",
                stderr=(exc.stderr or "")[-16_000:] if isinstance(exc.stderr, str) else "",
                duration_seconds=round(time.monotonic() - started, 3),
                timed_out=True,
            )
        except OSError as exc:
            return SandboxResult(
                exit_code=126,
                stdout="",
                stderr=f"Could not start Docker sandbox: {exc}",
                duration_seconds=round(time.monotonic() - started, 3),
            )
