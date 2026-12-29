"""FastAPI application and HTTP endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from codeforge.config import Settings
from codeforge.run_store import RunNotFoundError
from codeforge.service import ApprovalError, CodeForgeService
from codeforge.workspace import WorkspaceError


class WorkspaceRequest(BaseModel):
    path: str = Field(min_length=1, max_length=2_000)


class CreateRunRequest(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=2_000)
    objective: str = Field(min_length=5, max_length=2_000)
    max_attempts: int = Field(default=3, ge=1, le=3)


class ApproveRequest(BaseModel):
    patch_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def create_app(
    settings: Settings | None = None,
    model: Any | None = None,
    runner: Any | None = None,
) -> FastAPI:
    active_settings = settings or Settings.from_env()
    service = CodeForgeService(active_settings, model=model, runner=runner)
    app = FastAPI(
        title="CodeForge",
        version="1.0.0",
        description="Local-first coding agent with human-approved patches.",
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.state.codeforge = service

    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "CodeForge", "version": "1.0.0"}

    @app.post("/api/workspaces/validate")
    def validate_workspace(request: WorkspaceRequest) -> dict[str, str]:
        try:
            return service.validate_workspace(request.path)
        except WorkspaceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/runs")
    def create_run(request: CreateRunRequest) -> dict[str, Any]:
        try:
            return service.create_run(
                request.workspace_path,
                request.objective,
                request.max_attempts,
            )
        except WorkspaceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        try:
            return service.get_run(run_id)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Run not found.") from exc

    @app.post("/api/runs/{run_id}/approve")
    def approve_run(run_id: str, request: ApproveRequest) -> dict[str, Any]:
        try:
            return service.approve(run_id, request.patch_sha256)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Run not found.") from exc
        except (ApprovalError, WorkspaceError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/runs/{run_id}/rollback")
    def rollback_run(run_id: str) -> dict[str, Any]:
        try:
            return service.rollback(run_id)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Run not found.") from exc
        except (ApprovalError, WorkspaceError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return app


app = create_app()
