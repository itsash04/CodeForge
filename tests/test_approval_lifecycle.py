from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeforge.api import create_app
from codeforge.sandbox import SandboxResult
from codeforge.service import ApprovalError, CodeForgeService


class FixedModel:
    def __init__(self, patch: str) -> None:
        self.patch = patch

    def generate_patch(self, _prompt: str) -> str:
        return self.patch


class PassingRunner:
    def run(self, _candidate: Path) -> SandboxResult:
        return SandboxResult(0, "1 passed", "", 0.01)


def patch_for(project: Path) -> str:
    return (
        "--- a/pricing.py\n"
        "+++ b/pricing.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def calculate_discount(price: float, percent: float) -> float:\n"
        "-    return price - percent\n"
        "+    return price * (1 - percent / 100)\n"
    )


def test_approval_applies_and_rollback_restores(project: Path, settings) -> None:
    original = (project / "pricing.py").read_text(encoding="utf-8")
    service = CodeForgeService(settings, model=FixedModel(patch_for(project)), runner=PassingRunner())
    run = service.create_run(str(project), "Fix the discount percentage calculation.", 1)
    assert run["status"] == "ready_for_review"
    approved = service.approve(run["id"], run["patch_sha256"])
    assert approved["status"] == "approved"
    assert "percent / 100" in (project / "pricing.py").read_text(encoding="utf-8")
    rolled_back = service.rollback(run["id"])
    assert rolled_back["status"] == "rolled_back"
    assert (project / "pricing.py").read_text(encoding="utf-8") == original


def test_approval_rejected_when_workspace_changed(project: Path, settings) -> None:
    service = CodeForgeService(settings, model=FixedModel(patch_for(project)), runner=PassingRunner())
    run = service.create_run(str(project), "Fix the discount percentage calculation.", 1)
    (project / "pricing.py").write_text("# user changed this after proposal\n", encoding="utf-8")
    with pytest.raises(ApprovalError, match="Workspace changed"):
        service.approve(run["id"], run["patch_sha256"])


def test_api_health_and_approval_flow(project: Path, settings) -> None:
    app = create_app(settings, model=FixedModel(patch_for(project)), runner=PassingRunner())
    client = TestClient(app)
    assert client.get("/api/health").json()["status"] == "ok"
    validation = client.post("/api/workspaces/validate", json={"path": str(project)})
    assert validation.status_code == 200
    run_response = client.post(
        "/api/runs",
        json={
            "workspace_path": str(project),
            "objective": "Fix the discount percentage calculation.",
            "max_attempts": 1,
        },
    )
    assert run_response.status_code == 200
    run = run_response.json()
    approval = client.post(
        f"/api/runs/{run['id']}/approve",
        json={"patch_sha256": hashlib.sha256(run["patch"].encode()).hexdigest()},
    )
    assert approval.status_code == 200
    assert approval.json()["status"] == "approved"
