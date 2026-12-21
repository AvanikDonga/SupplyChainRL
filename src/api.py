"""Local HTTP interface for the synthetic simulator and experiment registry."""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
from threading import Lock
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path as PathParam, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .experiment_registry import (
    RegistryNotFound, initialize_registry, list_runs, load_report, policy_metrics, save_report,
)
from .risk_analysis import run_stress_test

LOG = logging.getLogger(__name__)
RunId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{64}$")]


class RiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    episodes: int = Field(default=200, ge=2, le=500)
    seed: int = Field(default=200_000, ge=0, le=2**32 - 1)
    service_target: float = Field(default=0.95, ge=0, le=1, allow_inf_nan=False)
    bootstrap_samples: int = Field(default=200, ge=1, le=500)
    backend: Literal["python", "rust"] = "python"
    workers: int = Field(default=1, ge=1, le=8)

    @model_validator(mode="after")
    def check_workers(self):
        if self.backend == "python" and self.workers != 1:
            raise ValueError("multiple workers require the Rust backend")
        return self


def create_app(db_path: Path, *, kernel: Path | None = None) -> FastAPI:
    """Configure server-owned paths; request bodies cannot choose paths."""
    db_path = db_path.resolve()
    kernel = kernel.resolve() if kernel is not None else None
    simulation_lock = Lock()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_registry(db_path)
        yield

    app = FastAPI(
        title="SupplyChainRL",
        version="0.1.0-dev",
        description="Local synthetic inventory experiments; not production forecasting.",
        lifespan=lifespan,
    )

    def native_available() -> bool:
        return kernel is not None and kernel.is_file() and os.access(kernel, os.X_OK)

    def database_error(exc: Exception) -> HTTPException:
        LOG.error("Experiment storage operation failed", exc_info=exc)
        return HTTPException(status_code=503, detail="Experiment storage unavailable.")

    @app.get("/api/v1/health")
    def health():
        # Execute a real, lightweight registry read rather than just a static ping.
        try:
            list_runs(db_path, limit=1)
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise database_error(exc) from exc
        return {"status": "ok", "storage": "sqlite", "native_backend": native_available()}

    @app.post("/api/v1/risk-runs")
    def create_risk_run(request: RiskRequest):
        if request.backend == "rust" and not native_available():
            raise HTTPException(status_code=503, detail="Rust backend is not configured.")
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = run_stress_test(
                    episodes=request.episodes, seed=request.seed,
                    service_target=request.service_target,
                    bootstrap_samples=request.bootstrap_samples,
                    kernel=kernel if request.backend == "rust" else None,
                    workers=request.workers,
                )
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                LOG.error("Simulation failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Simulation failed.") from exc
            try:
                run_id = save_report(db_path, report)
            except (sqlite3.Error, OSError, ValueError) as exc:
                raise database_error(exc) from exc
            return {"run_id": run_id, "report": report}
        finally:
            simulation_lock.release()

    @app.get("/api/v1/runs")
    def runs(kind: Literal["risk", "training"] | None = None,
             limit: Annotated[int, Query(ge=1, le=100)] = 50):
        try:
            return list_runs(db_path, kind=kind, limit=limit)
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise database_error(exc) from exc

    @app.get("/api/v1/runs/{run_id}")
    def run(run_id: RunId):
        try:
            return {"run_id": run_id, "report": load_report(db_path, run_id)}
        except RegistryNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise database_error(exc) from exc

    @app.get("/api/v1/runs/{run_id}/metrics")
    def metrics(run_id: RunId,
                scenario: Annotated[str | None, Query(
                    max_length=128, pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,127}$")] = None):
        try:
            return policy_metrics(db_path, run_id, scenario=scenario)
        except RegistryNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise database_error(exc) from exc

    return app


def app_from_env() -> FastAPI:
    db_path = Path(os.environ.get("RL_EXPERIMENT_DB", "experiments.sqlite3"))
    executable = os.environ.get("RL_INVENTORY_KERNEL")
    return create_app(db_path, kernel=Path(executable) if executable else None)
