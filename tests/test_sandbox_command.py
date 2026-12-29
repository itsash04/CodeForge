from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from codeforge.sandbox import DockerSandboxRunner


def test_docker_runner_uses_python_module_pytest(
    tmp_path: Path, monkeypatch
) -> None:
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "pricing.py").write_text(
        "def calculate_discount(price, percent):\n    return price * (1 - percent / 100)\n",
        encoding="utf-8",
    )
    (candidate / "tests").mkdir()
    (candidate / "tests" / "test_pricing.py").write_text(
        "from pricing import calculate_discount\n\ndef test_discount():\n    assert calculate_discount(100, 20) == 80\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/docker")
    calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = DockerSandboxRunner().run(candidate)

    assert result.passed
    assert len(calls) == 2  # image inspect, then sandbox execution
    assert calls[1][-1] == (
        "ruff check --output-format concise . && python -m pytest -q"
    )
