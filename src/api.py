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

from fastapi import APIRouter, FastAPI, HTTPException, Path as PathParam, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from .experiment_registry import (
    RegistryNotFound, initialize_registry, list_runs, load_report, policy_metrics, save_report,
)
from .inventory import Config, LIMIT
from .policy_optimization import optimize_targets
from .portfolio_optimization import MAX_CAPACITY, MAX_CANDIDATES, MAX_SKUS, from_json
from .risk_analysis import run_stress_test
from .network_optimization import from_json as network_from_json
from .stock_transfers import from_json as transfers_from_json
from .echelon_planning import from_json as echelon_from_json
from .echelon_disruption import from_json as disruption_from_json
from .recovery_optimization import from_json as recovery_from_json
from .demand_forecast import MAX_HORIZON, MAX_WINDOW, evaluate_history

from .procurement import (
    MAX_SUPPLIERS, MAX_UNITS, decode_procurement_json, from_json as procurement_from_json,
)
from .replenishment_planning import plan_replenishment
from .budget_policy_eval import MAX_EPISODES as MAX_BUDGET_EPISODES, from_json as budget_policy_from_json
from .multi_sku_inventory import MAX_BUDGET, MAX_SKUS as MAX_BUDGET_SKUS
from .multi_period_inventory import MAX_HORIZON as MAX_SCHEDULE_HORIZON, MAX_LEAD_TIME
from .stochastic_inventory import MAX_OUTCOMES, MAX_SEED

MAX_FORECAST_CSV_BYTES = 10_000
MAX_REPLENISHMENT_BODY_BYTES = 16 * 1024

LOG = logging.getLogger(__name__)
RunId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{64}$")]
RECOVERY_GRID_LIMIT_MESSAGE = "At most 99 uplift-duration combinations (100 policies including the baseline)."


def _budget_policy_schema() -> dict:
    """Document the raw JSON contract; the core remains the validation authority."""
    def integer(minimum=0, maximum=LIMIT):
        return {"type": "integer", "minimum": minimum, "maximum": maximum}

    def record(properties):
        return {"type": "object", "properties": properties,
                "required": list(properties), "additionalProperties": False}

    def items(schema, minimum, maximum):
        return {"type": "array", "items": schema, "minItems": minimum, "maxItems": maximum}

    receipt = record({"due_day": integer(1, MAX_SCHEDULE_HORIZON + MAX_LEAD_TIME),
                      "units": integer(1)})
    schedule = record({
        "horizon": integer(1, MAX_SCHEDULE_HORIZON),
        **{field: integer() for field in ("initial_stock", "max_order", "holding",
                                         "shortage", "unit_order", "fixed_order")},
        "initial_receipts": items(receipt, 0, MAX_SCHEDULE_HORIZON),
    })
    identifier = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"}
    sku = record({
        "sku_id": identifier,
        "config": schedule,
        "demand": items(record({"value": integer(), "weight": integer(1)}), 1, MAX_OUTCOMES),
        "lead_time": items(record({"value": integer(1, MAX_LEAD_TIME),
                                    "weight": integer(1)}), 1, MAX_OUTCOMES),
    })
    return record({
        "skus": items(sku, 1, MAX_BUDGET_SKUS),
        "targets": {"type": "object", "additionalProperties": integer(),
                    "propertyNames": identifier, "minProperties": 1, "maxProperties": MAX_BUDGET_SKUS},
        "daily_budget_cents": integer(0, MAX_BUDGET),
        "episode_budget_cents": integer(0, MAX_BUDGET),
        "seeds": {**items(integer(0, MAX_SEED), 1, MAX_BUDGET_EPISODES), "uniqueItems": True},
    })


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


_INVENTORY_DEFAULTS = Config()


class InventoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    horizon: int = Field(default=_INVENTORY_DEFAULTS.horizon, ge=1, le=LIMIT)
    initial_stock: int = Field(default=_INVENTORY_DEFAULTS.initial_stock, ge=0, le=LIMIT)
    max_order: int = Field(default=_INVENTORY_DEFAULTS.max_order, ge=1, le=LIMIT)
    max_demand: int = Field(default=_INVENTORY_DEFAULTS.max_demand, ge=0, le=LIMIT)
    lead_time: int = Field(default=_INVENTORY_DEFAULTS.lead_time, ge=1, le=LIMIT)
    supplier_fill_prob: float = Field(default=_INVENTORY_DEFAULTS.supplier_fill_prob, ge=0, le=1, allow_inf_nan=False)
    holding: int = Field(default=_INVENTORY_DEFAULTS.holding, ge=0, le=LIMIT)
    shortage: int = Field(default=_INVENTORY_DEFAULTS.shortage, ge=0, le=LIMIT)
    unit_order: int = Field(default=_INVENTORY_DEFAULTS.unit_order, ge=0, le=LIMIT)
    fixed_order: int = Field(default=_INVENTORY_DEFAULTS.fixed_order, ge=0, le=LIMIT)


class OptimizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    targets: list[Annotated[int, Field(ge=0, le=LIMIT)]] = Field(min_length=1, max_length=100)
    config: InventoryRequest = Field(default_factory=InventoryRequest)
    episodes: int = Field(default=100, ge=2, le=500)
    tuning_seed: int = Field(default=300_000, ge=0, le=2**32 - 1)
    test_seed: int = Field(default=400_000, ge=0, le=2**32 - 1)
    service_target: float = Field(default=0.95, ge=0, le=1, allow_inf_nan=False)


class SKURequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    targets: list[Annotated[int, Field(ge=0, le=LIMIT)]] = Field(
        min_length=1, max_length=MAX_CANDIDATES)
    config: InventoryRequest = Field(default_factory=InventoryRequest)
    service_target: float = Field(default=0.9, ge=0, le=1, allow_inf_nan=False)
    space_per_unit: int = Field(default=1, ge=1, le=MAX_CAPACITY)


class PortfolioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    skus: list[SKURequest] = Field(min_length=1, max_length=MAX_SKUS)
    capacity: int = Field(ge=0, le=MAX_CAPACITY)
    episodes: int = Field(default=100, ge=2, le=500)
    tuning_seed: int = Field(default=500_000, ge=0, le=2**32 - 1)
    test_seed: int = Field(default=600_000, ge=0, le=2**32 - 1)


class WarehouseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warehouse_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    capacity: int = Field(ge=0, le=MAX_CAPACITY)
    skus: list[SKURequest] = Field(min_length=1, max_length=MAX_SKUS)


class NetworkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warehouses: list[WarehouseRequest] = Field(min_length=2, max_length=10)
    capacity: int = Field(ge=0, le=MAX_CAPACITY)
    episodes: int = Field(default=100, ge=2, le=500)
    tuning_seed: int = Field(default=1_200_000, ge=0, le=2**32 - 1)
    test_seed: int = Field(default=1_300_000, ge=0, le=2**32 - 1)


class TransferSiteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warehouse_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    stock: int = Field(ge=0, le=10000)
    target: int = Field(ge=0, le=10000)
    shortage_cost_cents: int = Field(ge=0, le=LIMIT)


class TransferLaneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    origin: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    destination: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    capacity: int = Field(ge=0, le=10000)
    unit_cost_cents: int = Field(ge=0, le=LIMIT)


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sites: list[TransferSiteRequest] = Field(min_length=2, max_length=12)
    lanes: list[TransferLaneRequest] = Field(max_length=132)


class DepotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    initial_stock: int = Field(ge=0, le=10000)
    lead_time: int = Field(ge=1, le=30)
    max_order: int = Field(ge=0, le=10000)
    holding_cents: int = Field(ge=0, le=LIMIT)
    purchase_cents: int = Field(ge=0, le=LIMIT)
    shipment_cents: int = Field(ge=0, le=LIMIT)


class RetailerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    retailer_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    initial_stock: int = Field(ge=0, le=10000)
    target: int = Field(ge=0, le=10000)
    max_demand: int = Field(ge=0, le=10000)
    lead_time: int = Field(ge=1, le=30)
    holding_cents: int = Field(ge=0, le=LIMIT)
    shortage_cents: int = Field(ge=0, le=LIMIT)
    service_target: float = Field(default=0.8, ge=0, le=1, allow_inf_nan=False)


class EchelonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    depot: DepotRequest
    retailers: list[RetailerRequest] = Field(min_length=1, max_length=10)
    targets: list[Annotated[int, Field(ge=0, le=10000)]] = Field(min_length=1, max_length=100)
    horizon: int = Field(default=30, ge=1, le=365)
    episodes: int = Field(default=40, ge=2, le=500)
    tuning_seed: int = Field(default=1400000, ge=0, le=2**32 - 1)
    test_seed: int = Field(default=1500000, ge=0, le=2**32 - 1)


class DisruptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    depot: DepotRequest
    retailers: list[RetailerRequest] = Field(min_length=1, max_length=10)
    target: int = Field(ge=0, le=10000)
    outage_start: int = Field(ge=1, le=365)
    outage_duration: int = Field(ge=1, le=365)
    outage_cap: int = Field(ge=0, le=10000)
    horizon: int = Field(default=30, ge=1, le=365)
    episodes: int = Field(default=40, ge=2, le=500)
    seed: int = Field(default=1600000, ge=0, le=2**32 - 1)


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    depot: DepotRequest
    retailers: list[RetailerRequest] = Field(min_length=1, max_length=10)
    target: int = Field(ge=0, le=10000)
    outage_start: int = Field(ge=1, le=365)
    outage_duration: int = Field(ge=1, le=365)
    outage_cap: int = Field(ge=0, le=10000)
    boosts: list[Annotated[int, Field(ge=1, le=10000)]] = Field(min_length=1, max_length=99)
    recovery_periods: list[Annotated[int, Field(ge=1, le=365)]] = Field(min_length=1, max_length=99)
    horizon: int = Field(default=30, ge=2, le=365)
    episodes: int = Field(default=40, ge=2, le=500)
    tuning_seed: int = Field(default=1700000, ge=0, le=2**32 - 1)
    test_seed: int = Field(default=1800000, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def check_policy_grid(self):
        if len(self.boosts) * len(self.recovery_periods) > 99:
            raise PydanticCustomError("recovery_policy_grid_limit", RECOVERY_GRID_LIMIT_MESSAGE)
        return self


class ProcurementSupplierRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    supplier_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    capacity: int = Field(ge=0, le=MAX_UNITS)
    unit_cost_cents: int = Field(ge=0, le=LIMIT)
    fixed_order_cost_cents: int = Field(ge=0, le=LIMIT)
    lead_time_days: int = Field(ge=0, le=365)


class ProcurementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    required_units: int = Field(ge=0, le=MAX_UNITS)
    deadline_days: int = Field(ge=0, le=365)
    shortage_cost_cents: int = Field(ge=0, le=LIMIT)
    suppliers: list[ProcurementSupplierRequest] = Field(min_length=1, max_length=MAX_SUPPLIERS)


class ProcurementJSONRoute(APIRoute):
    """Validate the raw procurement document before FastAPI decodes its body."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validate_then_handle(request: Request):
            # Request.body() is cached on this request. Keep the typed route's
            # normal model validation and OpenAPI schema after the strict check.
            try:
                decode_procurement_json(await request.body())
            except (ValueError, RecursionError) as exc:
                raise HTTPException(status_code=422, detail=[{
                    "loc": ["body"], "msg": "Invalid or ambiguous procurement JSON.", "type": "json_invalid",
                }]) from exc
            return await handler(request)

        return validate_then_handle


class ReplenishmentJSONRoute(APIRoute):
    """Bound and validate the encoded request before typed model parsing."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validate_then_handle(request: Request):
            buffer = bytearray()
            async for chunk in request.stream():
                if len(buffer) + len(chunk) > MAX_REPLENISHMENT_BODY_BYTES:
                    raise HTTPException(status_code=413, detail="Request body exceeds 16 KiB.")
                buffer.extend(chunk)
            body = bytes(buffer)
            try:
                decode_procurement_json(body)
            except (ValueError, RecursionError) as exc:
                raise HTTPException(status_code=422, detail=[{
                    "loc": ["body"], "msg": "Invalid or ambiguous replenishment JSON.", "type": "json_invalid",
                }]) from exc

            # The original receive stream has been consumed. Replay only the
            # bounded, checked body through a fresh public Starlette Request,
            # so FastAPI still performs strict typed validation and documents it.
            sent = False

            async def receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await request.receive()

            return await handler(Request(request.scope, receive=receive))

        return validate_then_handle


class ReplenishmentConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warehouse_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    sku_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    model: Literal["historical_mean", "trailing_mean", "exponential_smoothing", "seasonal_naive"]
    horizon: int = Field(ge=1, le=MAX_HORIZON)
    window: int = Field(ge=1, le=MAX_WINDOW)
    period: int = Field(ge=1, le=MAX_WINDOW)
    alpha: float = Field(gt=0, le=1, allow_inf_nan=False)
    on_hand_units: int = Field(ge=0, le=LIMIT)
    confirmed_inbound_units: int = Field(ge=0, le=LIMIT)
    buffer_units: int = Field(ge=0, le=LIMIT)
    deadline_days: int = Field(ge=0, le=MAX_HORIZON)
    shortage_cost_cents: int = Field(ge=0, le=LIMIT)
    suppliers: list[ProcurementSupplierRequest] = Field(min_length=1, max_length=MAX_SUPPLIERS)


class ReplenishmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    csv_text: str = Field(min_length=1, max_length=MAX_FORECAST_CSV_BYTES)
    config: ReplenishmentConfigRequest


class DemandForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    csv_text: str = Field(min_length=1, max_length=MAX_FORECAST_CSV_BYTES)
    horizon: int = Field(default=7, ge=1, le=MAX_HORIZON)
    window: int = Field(default=7, ge=1, le=MAX_WINDOW)
    period: int = Field(default=7, ge=1, le=MAX_WINDOW)
    alpha: float = Field(default=0.3, gt=0, le=1, allow_inf_nan=False)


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
        version="0.4.0",
        description="Local synthetic inventory experiments; not production forecasting.",
        lifespan=lifespan,
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # The default handler includes raw input and context; non-finite inputs
        # cannot be encoded as JSON and can otherwise convert a 422 into a 500.
        # Preserve documented error locations/types without echoing raw values.
        # Only explicitly allowlisted, constant messages are safe to expose.
        detail = [{"loc": list(error["loc"]),
                   "msg": (RECOVERY_GRID_LIMIT_MESSAGE
                           if error["type"] == "recovery_policy_grid_limit"
                           else "Invalid request value."),
                   "type": error["type"]} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": detail})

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

    @app.post("/api/v1/optimize")
    def optimize(request: OptimizationRequest):
        """Run a bounded, non-persisted synthetic inventory target search."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                config = Config(**request.config.model_dump())
                report = optimize_targets(
                    config, request.targets, episodes=request.episodes,
                    tuning_seed=request.tuning_seed, test_seed=request.test_seed,
                    service_target=request.service_target,
                )
            except ValueError as exc:
                # Core validation covers cross-field, seed and workload constraints.
                # Do not expose exception text from the implementation to clients.
                raise HTTPException(
                    status_code=422, detail="Invalid optimization configuration or search limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            # Optimization reports have a distinct schema. Do not mix them with
            # the risk/training registry until it explicitly supports that kind.
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/portfolio-optimize")
    def portfolio_optimize(request: PortfolioRequest):
        """Select SKU targets under a shared weighted planning budget."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid portfolio configuration or search limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Portfolio optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/network-optimize")
    def network_optimize(request: NetworkRequest):
        """Select location-SKU targets under local and shared planning budgets."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = network_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid network configuration or search limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Network optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/stock-transfers")
    def stock_transfers(request: TransferRequest):
        """Compute a bounded recommendation without executing shipments."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = transfers_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid stock transfer configuration or search limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Stock transfer optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/echelon-optimize")
    def echelon_optimize(request: EchelonRequest):
        """Evaluate central replenishment targets with fixed downstream targets."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = echelon_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid echelon configuration or search limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Echelon optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/echelon-disruption")
    def echelon_disruption(request: DisruptionRequest):
        """Compare a fixed policy under matched demand with and without an event."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = disruption_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid disruption configuration or simulation limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Disruption simulation failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Simulation failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    @app.post("/api/v1/recovery-optimize")
    def recovery_optimize(request: RecoveryRequest):
        """Tune a temporary buffer, then evaluate the chosen policy independently."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = recovery_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="Invalid recovery configuration or simulation limits."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Recovery optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    procurement_router = APIRouter(route_class=ProcurementJSONRoute)

    @procurement_router.post("/api/v1/procurement-optimize")
    def procurement_optimize(request: ProcurementRequest):
        """Recommend bounded single-deadline orders without executing or saving them."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                report = procurement_from_json(request.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail=[{
                        "loc": ["body"], "msg": "Invalid procurement configuration or search limits.",
                        "type": "procurement_configuration_invalid",
                    }]
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Procurement optimization failed", exc_info=exc)
                raise HTTPException(status_code=503, detail="Optimization failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    app.include_router(procurement_router)

    replenishment_router = APIRouter(route_class=ReplenishmentJSONRoute)

    @replenishment_router.post("/api/v1/replenishment-plan")
    def replenishment_plan(request: ReplenishmentRequest):
        """Connect a validated demand history to a non-persisting aggregate plan."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                if len(request.csv_text.encode("utf-8")) > MAX_FORECAST_CSV_BYTES:
                    raise ValueError("CSV too large")
                report = plan_replenishment(request.csv_text, request.config.model_dump())
            except ValueError as exc:
                raise HTTPException(
                    status_code=422,
                    detail="Invalid replenishment history, configuration or search limits. Check selected series, history length and net requirement."
                ) from exc
            except (RuntimeError, OSError) as exc:
                LOG.error("Replenishment planning failed")
                raise HTTPException(status_code=503, detail="Planning failed.") from exc
            return {"report": report}
        finally:
            simulation_lock.release()

    app.include_router(replenishment_router)

    @app.post("/api/v1/budget-policy-comparison", openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {
            "schema": _budget_policy_schema()}}},
    })
    async def budget_policy_comparison(request: Request):
        """Compare three fixed policies using a bounded strict JSON request."""
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise HTTPException(status_code=415, detail="Content-Type must be application/json.")
        buffer = bytearray()
        async for chunk in request.stream():
            if len(buffer) + len(chunk) > MAX_REPLENISHMENT_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Request body exceeds 16 KiB.")
            buffer.extend(chunk)
        try:
            data = decode_procurement_json(bytes(buffer))
        except (ValueError, RecursionError) as exc:
            raise HTTPException(status_code=422, detail="Invalid or ambiguous budget policy JSON.") from exc

        def compare():
            if not simulation_lock.acquire(blocking=False):
                raise HTTPException(status_code=429, detail="Another simulation is running.")
            try:
                try:
                    return {"report": budget_policy_from_json(data)}
                except (ValueError, RecursionError) as exc:
                    raise HTTPException(status_code=422, detail="Invalid budget policy configuration or simulation limits.") from exc
                except (RuntimeError, OSError) as exc:
                    LOG.error("Budget policy comparison failed")
                    raise HTTPException(status_code=503, detail="Comparison failed.") from exc
            finally:
                simulation_lock.release()

        return await run_in_threadpool(compare)

    @app.post("/api/v1/demand-forecast")
    def demand_forecast(request: DemandForecastRequest):
        """Evaluate bounded CSV histories without persisting or logging data."""
        if not simulation_lock.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Another simulation is running.")
        try:
            try:
                if len(request.csv_text.encode("utf-8")) > MAX_FORECAST_CSV_BYTES:
                    raise ValueError("CSV too large")
                report = evaluate_history(request.csv_text, horizon=request.horizon,
                                          window=request.window, period=request.period,
                                          alpha=request.alpha)
            except ValueError as exc:
                raise HTTPException(
                    status_code=422,
                    detail="Invalid daily demand CSV or forecasting settings. Check dates, duplicate/missing days, quantities and the 10 KB CSV limit.",
                ) from exc
            return {"report": report}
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
