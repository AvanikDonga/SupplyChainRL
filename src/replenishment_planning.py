"""Bridge explicit demand forecasts to bounded aggregate procurement planning."""
from __future__ import annotations

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re

from .demand_forecast import evaluate_series
from .demand_history import MAX_CSV_BYTES, parse_history
from .inventory import bounded
from .procurement import (
    MAX_INPUT_BYTES, MAX_UNITS, decode_procurement_json, from_json as procurement_from_json,
)

MODELS = frozenset(("historical_mean", "trailing_mean", "exponential_smoothing", "seasonal_naive"))
FIELDS = frozenset(("warehouse_id", "sku_id", "model", "horizon", "window", "period", "alpha",
                    "on_hand_units", "confirmed_inbound_units", "buffer_units",
                    "deadline_days", "shortage_cost_cents", "suppliers"))


def _smoothing_total(units: tuple[int, ...], alpha: float, horizon: int) -> tuple[float, int]:
    """Compute the exact aggregate using the decimal representation of alpha."""
    weight = Fraction(str(alpha))
    a, b = weight.numerator, weight.denominator
    q = b - a

    def transform(start: int, end: int) -> tuple[int, int, int]:
        # A block maps a level x to (offset + decay * x) / denominator.
        # Combine balanced blocks to avoid repeatedly growing huge fractions
        # for long histories or very small positive smoothing weights.
        if end - start == 1:
            return a * units[start], q, b
        middle = (start + end) // 2
        left_offset, left_decay, left_den = transform(start, middle)
        right_offset, right_decay, right_den = transform(middle, end)
        return (right_offset * left_den + right_decay * left_offset,
                right_decay * left_decay, left_den * right_den)

    offset, decay, denominator = transform(1, len(units))
    numerator = horizon * (offset + decay * units[0])
    quotient, remainder = divmod(numerator, denominator)
    return numerator / denominator, quotient + bool(remainder)


def plan_replenishment(csv_text: str, config: dict) -> dict:
    """Plan one aggregate net requirement, without promising daily availability.

    On-hand units are usable at the forecast origin. Confirmed inbound units
    are existing receipts expected by the end of the horizon, not new orders.
    """
    if not isinstance(config, dict) or set(config) != FIELDS:
        raise ValueError("invalid replenishment configuration fields")
    for field in ("warehouse_id", "sku_id"):
        value = config[field]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
            raise ValueError("invalid warehouse or SKU identifier")
    model = config["model"]
    if not isinstance(model, str) or model not in MODELS:
        raise ValueError("choose one supported forecast model explicitly")
    for field in ("on_hand_units", "confirmed_inbound_units", "buffer_units", "shortage_cost_cents"):
        bounded(config[field], field)
    # Validate all CSV rows, but only forecast the selected warehouse/SKU.
    selected = next((item for item in parse_history(csv_text)
                     if item.warehouse_id == config["warehouse_id"]
                     and item.sku_id == config["sku_id"]), None)
    if selected is None:
        raise ValueError("selected warehouse/SKU is absent from demand history")
    series = evaluate_series(selected, horizon=config["horizon"], window=config["window"],
                             period=config["period"], alpha=config["alpha"])
    bounded(config["deadline_days"], "procurement deadline", 0, config["horizon"])
    if series["status"] != "evaluated":
        raise ValueError("selected warehouse/SKU has insufficient demand history")
    prediction = series["models"][model]
    # Round exact mean and smoothing aggregates rather than daily floats.
    if model in ("historical_mean", "trailing_mean"):
        units = selected.daily_units if model == "historical_mean" else selected.daily_units[-config["window"]:]
        exact_demand = Fraction(sum(units) * config["horizon"], len(units))
        demand = float(exact_demand)
        rounded_demand = math.ceil(exact_demand)
    elif model == "exponential_smoothing":
        demand, rounded_demand = _smoothing_total(
            selected.daily_units, config["alpha"], config["horizon"])
    else:
        demand = math.fsum(prediction["future_prediction_units"])
        rounded_demand = math.ceil(demand)
    available = config["on_hand_units"] + config["confirmed_inbound_units"]
    target = rounded_demand + config["buffer_units"]
    requirement = max(0, target - available)
    if requirement > MAX_UNITS:
        raise ValueError("net procurement requirement exceeds supported unit limit")
    allocation = procurement_from_json({
        "sku_id": config["sku_id"],
        "required_units": requirement,
        "deadline_days": config["deadline_days"],
        "shortage_cost_cents": config["shortage_cost_cents"],
        "suppliers": config["suppliers"],
    })
    return {
        "schema_version": 1,
        "kind": "forecast_replenishment_procurement",
        "warehouse_id": config["warehouse_id"],
        "sku_id": config["sku_id"],
        "forecast": {
            "model": model,
            "origin_date": series["last_date"],
            "horizon_days": config["horizon"],
            "window": config["window"],
            "period": config["period"],
            "alpha": config["alpha"],
            "training_end": series["training_end"],
            "holdout_metrics": prediction["holdout_metrics"],
            "future_dates": series["future_dates"],
            "future_prediction_units": prediction["future_prediction_units"],
            "point_forecast_total_units": demand,
        },
        "replenishment": {
            "rounded_forecast_units": rounded_demand,
            "buffer_units": config["buffer_units"],
            "target_units": target,
            "on_hand_units": config["on_hand_units"],
            "confirmed_inbound_units": config["confirmed_inbound_units"],
            "available_units": available,
            "net_requirement_units": requirement,
            "target_shortfall_after_orders_units": allocation["unmet_units"],
        },
        "procurement": allocation,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path, help="UTF-8 daily demand CSV")
    parser.add_argument("--input", required=True, type=Path, help="planning configuration JSON")
    args = parser.parse_args()
    try:
        with args.history.open("rb") as file:
            history = file.read(MAX_CSV_BYTES + 1)
        with args.input.open("rb") as file:
            configuration = file.read(MAX_INPUT_BYTES + 1)
        if len(history) > MAX_CSV_BYTES or len(configuration) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds file size limit")
        report = plan_replenishment(history.decode("utf-8-sig"), decode_procurement_json(configuration))
    except (ValueError, OSError, RecursionError):
        parser.error("invalid history, planning configuration or model limits")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
