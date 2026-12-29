from __future__ import annotations

from pathlib import Path

from codeforge.sandbox import SandboxResult
from evaluation.run_benchmark import OracleBenchmarkRunner, _load_tasks


class RecordingRunner:
    def __init__(self) -> None:
        self.test_files: list[list[str]] = []

    def run(self, candidate: Path) -> SandboxResult:
        self.test_files.append(sorted(path.name for path in (candidate / "tests").glob("test_*.py")))
        return SandboxResult(0, "1 passed", "", 0.01)


def test_benchmark_has_four_tasks_with_separate_oracle_suites() -> None:
    root = Path(__file__).resolve().parents[1]
    tasks = _load_tasks(root / "evaluation" / "tasks")
    assert {metadata["id"] for metadata, _ in tasks} == {
        "clamp", "slugify", "safe_divide", "parse_retry_after"
    }
    for _metadata, task_dir in tasks:
        assert list((task_dir / "workspace" / "tests").glob("test_*.py"))
        assert list((task_dir / "oracle_tests").glob("test_*.py"))


def test_oracle_runner_does_not_inject_private_tests_until_after_public_pass(
    tmp_path: Path,
) -> None:
    candidate = tmp_path / "candidate"
    (candidate / "tests").mkdir(parents=True)
    (candidate / "tests" / "test_public.py").write_text("def test_public(): pass\n", encoding="utf-8")
    oracle = tmp_path / "oracle"
    oracle.mkdir()
    (oracle / "test_private.py").write_text("def test_private(): pass\n", encoding="utf-8")
    base_runner = RecordingRunner()

    result = OracleBenchmarkRunner(base_runner, oracle).run(candidate)

    assert result.passed
    assert base_runner.test_files == [["test_public.py"], ["test_private.py"]]
    assert "VISIBLE SUITE" in result.stdout
    assert "ORACLE SUITE" in result.stdout
