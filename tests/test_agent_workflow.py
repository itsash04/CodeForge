from __future__ import annotations

from pathlib import Path

from codeforge.agent import CodeForgeAgent
from codeforge.sandbox import SandboxResult
from tests.conftest import make_patch


class SequenceModel:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def generate_patch(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.responses.pop(0)


class SequenceRunner:
    def __init__(self, results: list[SandboxResult]) -> None:
        self.results = results
        self.calls = 0

    def run(self, _candidate: Path) -> SandboxResult:
        self.calls += 1
        return self.results.pop(0)


def test_agent_repairs_once_then_returns_reviewable_patch(project: Path, tmp_path: Path) -> None:
    valid_patch = make_patch(
        project,
        "pricing.py",
        "def calculate_discount(price: float, percent: float) -> float:\n"
        "    if price < 0 or not 0 <= percent <= 100:\n"
        "        raise ValueError('invalid price or discount')\n"
        "    return price * (1 - percent / 100)\n",
    )
    model = SequenceModel([valid_patch, valid_patch])
    runner = SequenceRunner(
        [
            SandboxResult(1, "", "first candidate did not pass", 0.01),
            SandboxResult(0, "2 passed", "", 0.02),
        ]
    )
    agent = CodeForgeAgent(model, runner)
    result = agent.run(
        run_id="test-run",
        workspace=project,
        run_dir=tmp_path / "run",
        objective="Fix percentage discount calculation and reject invalid values.",
        max_attempts=2,
    )
    assert result["status"] == "ready_for_review"
    assert len(result["attempt_log"]) == 2
    assert result["test_result"]["passed"] is True
    assert "Validation failed" in model.prompts[1]
    assert (project / "pricing.py").read_text(encoding="utf-8").endswith("return price - percent\n")


def test_agent_stops_retries_when_docker_is_unavailable(project: Path, tmp_path: Path) -> None:
    valid_patch = make_patch(
        project,
        "pricing.py",
        "def calculate_discount(price: float, percent: float) -> float:\n"
        "    return price * (1 - percent / 100)\n",
    )
    model = SequenceModel([valid_patch, valid_patch, valid_patch])
    runner = SequenceRunner(
        [SandboxResult(127, "", "Docker was not found", 0.0)]
    )
    result = CodeForgeAgent(model, runner).run(
        run_id="docker-unavailable",
        workspace=project,
        run_dir=tmp_path / "docker-run",
        objective="Fix discount calculation.",
        max_attempts=3,
    )
    assert result["status"] == "failed"
    assert result["fatal_error"] == "Docker was not found"
    assert len(model.prompts) == 1
