"""Compare fixed-origin demand forecasts on a chronological holdout."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
import math
from pathlib import Path

from .demand_history import DemandSeries, MAX_CSV_BYTES, parse_history

MAX_HORIZON = 90
MAX_WINDOW = 365


def _settings(horizon: int, window: int, period: int, alpha: float) -> None:
    for name, value, limit in (("horizon", horizon, MAX_HORIZON),
                               ("window", window, MAX_WINDOW),
                               ("period", period, MAX_WINDOW)):
        if type(value) is not int or not 1 <= value <= limit:
            raise ValueError(f"{name} must be an integer in [1, {limit}]")
    if type(alpha) not in (int, float) or not 0 < alpha <= 1:
        raise ValueError("alpha must be a finite number in (0, 1]")


def _predictions(history: tuple[int, ...], horizon: int, window: int,
                 period: int, alpha: float) -> dict[str, list[float]]:
    level = float(history[0])
    for observed in history[1:]:
        level = alpha * observed + (1 - alpha) * level
    return {
        "historical_mean": [sum(history) / len(history)] * horizon,
        "trailing_mean": [sum(history[-window:]) / window] * horizon,
        "exponential_smoothing": [level] * horizon,
        "seasonal_naive": [float(history[-period + i % period]) for i in range(horizon)],
    }


def _metrics(actual: tuple[int, ...], predicted: list[float]) -> dict:
    errors = [forecast - observed for forecast, observed in zip(predicted, actual)]
    absolute = sum(abs(error) for error in errors)
    return {
        "mae": absolute / len(actual),
        "rmse": math.sqrt(sum(error * error for error in errors) / len(actual)),
        "wape": absolute / sum(actual) if sum(actual) else None,
        "mean_error": sum(errors) / len(actual),
    }


def evaluate_series(series: DemandSeries, *, horizon: int = 7, window: int = 7,
                    period: int = 7, alpha: float = 0.3) -> dict:
    """Evaluate a single parsed, contiguous series with fixed forecast settings."""
    _settings(horizon, window, period, alpha)
    minimum = max(window, period, 2) + horizon
    observations = series.daily_units
    last_date = series.start_date + timedelta(days=len(observations) - 1)
    report = {
        "warehouse_id": series.warehouse_id,
        "sku_id": series.sku_id,
        "observations": len(observations),
        "first_date": series.start_date.isoformat(),
        "last_date": last_date.isoformat(),
    }
    if len(observations) < minimum:
        return {**report, "status": "insufficient_history",
                "required_observations": minimum}
    if (date.max - last_date).days < horizon:
        raise ValueError("future forecast dates exceed the supported calendar range")
    train, actual = observations[:-horizon], observations[-horizon:]
    backtest = _predictions(train, horizon, window, period, alpha)
    future = _predictions(observations, horizon, window, period, alpha)
    return {
        **report,
        "status": "evaluated",
        "training_observations": len(train),
        "training_end": (last_date - timedelta(days=horizon)).isoformat(),
        "holdout_dates": [(last_date - timedelta(days=horizon - i - 1)).isoformat()
                          for i in range(horizon)],
        "holdout_actual_units": list(actual),
        "future_dates": [(last_date + timedelta(days=i + 1)).isoformat()
                         for i in range(horizon)],
        "models": {
            model: {"holdout_prediction_units": predicted,
                    "holdout_metrics": _metrics(actual, predicted),
                    "future_prediction_units": future[model]}
            for model, predicted in backtest.items()
        },
    }


def evaluate_history(text: str, *, horizon: int = 7, window: int = 7,
                     period: int = 7, alpha: float = 0.3) -> dict:
    """Hold out the final horizon in each series; refit all models for future output.

    Parameters are fixed before scoring; no model is selected with held-out data.
    Dates are calendar days, not business-day or holiday calendars.
    """
    _settings(horizon, window, period, alpha)
    reports = [evaluate_series(series, horizon=horizon, window=window, period=period, alpha=alpha)
               for series in parse_history(text)]
    evaluated = sum(item["status"] == "evaluated" for item in reports)
    return {
        "schema_version": 1,
        "kind": "daily_demand_forecast_comparison",
        "horizon_days": horizon,
        "trailing_window_days": window,
        "seasonal_period_days": period,
        "smoothing_alpha": alpha,
        "series_count": len(reports),
        "evaluated_series_count": evaluated,
        "insufficient_history_count": len(reports) - evaluated,
        "series": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="UTF-8 daily demand CSV")
    parser.add_argument("--horizon", type=int, default=7)
    parser.add_argument("--window", type=int, default=7)
    parser.add_argument("--period", type=int, default=7)
    parser.add_argument("--alpha", type=float, default=0.3)
    args = parser.parse_args()
    try:
        with args.input.open("rb") as file:
            data = file.read(MAX_CSV_BYTES + 1)
        if len(data) > MAX_CSV_BYTES:
            raise ValueError("CSV input exceeds 1 MB")
        report = evaluate_history(data.decode("utf-8-sig"), horizon=args.horizon,
                                  window=args.window, period=args.period, alpha=args.alpha)
    except (OSError, UnicodeError):
        parser.error("unable to read UTF-8 CSV input")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
