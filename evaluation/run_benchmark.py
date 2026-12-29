"""Run the four-task local-model benchmark with private oracle tests injected at test time."""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from codeforge.agent import CodeForgeAgent
from codeforge.config import Settings
from codeforge.ollama import OllamaClient
from codeforge.sandbox import DockerSandboxRunner, SandboxResult
from codeforge.workspace import workspace_fingerprint


class OracleBenchmarkRunner:
    """Run visible tests first, then inject and run oracle tests unseen by the model."""

    def __init__(self, docker_runner: DockerSandboxRunner, oracle_dir: Path) -> None:
        self.docker_runner = docker_runner
        self.oracle_dir = oracle_dir

    def run(self, candidate: Path) -> SandboxResult:
        visible = self.docker_runner.run(candidate)
        visible_output = (
            f"VISIBLE SUITE (exit {visible.exit_code})\n{visible.stdout}\n{visible.stderr}"
        )
        if not visible.passed:
            return SandboxResult(
                visible.exit_code,
                visible_output[-16_000:],
                visible.stderr[-16_000:],
                visible.duration_seconds,
                visible.timed_out,
            )

        visible_tests = candidate / "tests"
        if not visible_tests.exists():
            return SandboxResult(
                2,
                visible_output,
                "Benchmark task is missing its visible tests directory.",
                visible.duration_seconds,
            )
        staging = candidate / ".benchmark-visible-tests"
        visible_tests.rename(staging)
        oracle_tests = candidate / "tests"
        shutil.copytree(self.oracle_dir, oracle_tests)
        oracle = self.docker_runner.run(candidate)
        oracle_output = f"ORACLE SUITE (exit {oracle.exit_code})\n{oracle.stdout}\n{oracle.stderr}"
        combined_stdout = f"{visible_output}\n\n{oracle_output}"[-16_000:]
        return SandboxResult(
            oracle.exit_code,
            combined_stdout,
            oracle.stderr[-16_000:],
            round(visible.duration_seconds + oracle.duration_seconds, 3),
            oracle.timed_out,
        )


def _load_tasks(tasks_root: Path) -> list[tuple[dict[str, Any], Path]]:
    tasks: list[tuple[dict[str, Any], Path]] = []
    for task_dir in sorted(path for path in tasks_root.iterdir() if path.is_dir()):
        metadata_path = task_dir / "task.json"
        workspace = task_dir / "workspace"
        oracle_dir = task_dir / "oracle_tests"
        if metadata_path.exists() and workspace.is_dir() and oracle_dir.is_dir():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            tasks.append((metadata, task_dir))
    return tasks


def run_benchmark() -> Path:
    root = Path(__file__).resolve().parents[1]
    settings = Settings.from_env()
    model = OllamaClient(
        settings.ollama_base_url,
        settings.ollama_model,
        settings.ollama_timeout_seconds,
    )
    docker_runner = DockerSandboxRunner(settings.sandbox_image)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = settings.home / "evaluations" / timestamp
    output_dir.mkdir(parents=True, exist_ok=True)

    summaries: list[dict[str, Any]] = []
    for metadata, task_dir in _load_tasks(root / "evaluation" / "tasks"):
        task_id = metadata["id"]
        run_id = str(uuid.uuid4())
        run_dir = output_dir / task_id
        run_dir.mkdir(parents=True, exist_ok=True)
        workspace = task_dir / "workspace"
        runner = OracleBenchmarkRunner(docker_runner, task_dir / "oracle_tests")
        agent = CodeForgeAgent(
            model,
            runner,
            max_patch_bytes=settings.max_patch_bytes,
            max_file_count=settings.max_file_count,
            max_context_chars=settings.max_context_chars,
        )
        base_fingerprint = workspace_fingerprint(workspace)
        try:
            result = agent.run(
                run_id=run_id,
                workspace=workspace,
                run_dir=run_dir,
                objective=metadata["description"],
                max_attempts=3,
            )
        finally:
            for candidate in run_dir.glob("candidate-*"):
                if candidate.is_dir() and not candidate.is_symlink():
                    shutil.rmtree(candidate, ignore_errors=True)

        if workspace_fingerprint(workspace) != base_fingerprint:
            raise RuntimeError(
                f"Benchmark modified the original workspace for task: {task_id}"
            )

        patch = result.get("patch", "")
        if patch:
            (run_dir / "patch.diff").write_text(patch, encoding="utf-8")
        summary = {
            "task_id": task_id,
            "title": metadata["title"],
            "run_id": run_id,
            "status": result.get("status", "failed"),
            "passed_visible_and_oracle": bool(result.get("test_result", {}).get("passed")),
            "attempt_count": result.get("attempts", 0),
            "attempt_diagnostics": result.get("attempt_log", []),
            "patch_sha256": result.get("patch_sha256", ""),
            "test_result": result.get("test_result", {}),
            "error": result.get("fatal_error") or result.get("validation_error", ""),
        }
        (run_dir / "result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        summaries.append(summary)
        verdict = "PASS" if summary["passed_visible_and_oracle"] else "FAIL"
        print(f"{task_id:20} {verdict:4} attempts={summary['attempt_count']}")

    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "model": settings.ollama_model,
        "task_count": len(summaries),
        "passed_count": sum(item["passed_visible_and_oracle"] for item in summaries),
        "tasks": summaries,
    }
    report_path = output_dir / "summary.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nReport: {report_path}")
    print(f"Score: {report['passed_count']}/{report['task_count']}")
    return report_path


if __name__ == "__main__":
    run_benchmark()
