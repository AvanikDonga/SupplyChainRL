from datetime import date, timedelta
import json
from pathlib import Path
import subprocess
import sys
import unittest

from src.demand_forecast import evaluate_history

HEADER = "date,warehouse_id,sku_id,demand_units\n"
FIXTURE = Path(__file__).resolve().parents[1] / "examples/demand-seasonal.csv"


def history(values, warehouse="A", start=date(2026, 1, 1)):
    return HEADER + "".join(f"{start + timedelta(days=i)},{warehouse},X,{v}\n"
                            for i, v in enumerate(values))


class DemandForecastTests(unittest.TestCase):
    def test_known_models_and_metrics(self):
        report = evaluate_history(history([2, 4, 6, 8, 10, 12]),
                                  horizon=2, window=2, period=2, alpha=0.5)
        item = report["series"][0]
        self.assertEqual(item["training_end"], "2026-01-04")
        self.assertEqual(item["holdout_dates"], ["2026-01-05", "2026-01-06"])
        self.assertEqual(item["future_dates"], ["2026-01-07", "2026-01-08"])
        self.assertEqual(item["holdout_actual_units"], [10, 12])
        models = item["models"]
        self.assertEqual(models["historical_mean"]["holdout_prediction_units"], [5, 5])
        self.assertEqual(models["trailing_mean"]["holdout_prediction_units"], [7, 7])
        self.assertEqual(models["exponential_smoothing"]["holdout_prediction_units"], [6.25, 6.25])
        self.assertEqual(models["seasonal_naive"]["holdout_prediction_units"], [6, 8])
        self.assertEqual(models["trailing_mean"]["holdout_metrics"]["mae"], 4)
        self.assertAlmostEqual(models["trailing_mean"]["holdout_metrics"]["rmse"], 17 ** 0.5)
        self.assertAlmostEqual(models["trailing_mean"]["holdout_metrics"]["wape"], 8/22)
        self.assertEqual(models["trailing_mean"]["holdout_metrics"]["mean_error"], -4)
        self.assertEqual(models["trailing_mean"]["future_prediction_units"], [11, 11])

    def test_no_holdout_leakage(self):
        def run(tail):
            return evaluate_history(history([1, 2, 3, 4] + tail),
                                    horizon=2, window=2, period=2)["series"][0]["models"]
        first, second = run([5, 6]), run([500, 600])
        for model in first:
            self.assertEqual(first[model]["holdout_prediction_units"],
                             second[model]["holdout_prediction_units"])
            self.assertNotEqual(first[model]["future_prediction_units"],
                                second[model]["future_prediction_units"])

    def test_seasonal_fixture(self):
        report = evaluate_history(FIXTURE.read_text())
        self.assertEqual(report["evaluated_series_count"], 2)
        for item in report["series"]:
            self.assertEqual(item["training_observations"], 21)
            self.assertEqual(item["models"]["seasonal_naive"]["holdout_metrics"],
                             {"mae": 0, "rmse": 0, "wape": 0, "mean_error": 0})

    def test_multiple_seasonal_cycles_and_zero_denominator(self):
        report = evaluate_history(history([1, 3, 1, 3, 0, 0, 0, 0, 0]),
                                  horizon=5, window=2, period=2)
        item = report["series"][0]["models"]["seasonal_naive"]
        self.assertEqual(item["holdout_prediction_units"], [1, 3, 1, 3, 1])
        self.assertIsNone(item["holdout_metrics"]["wape"])
        self.assertEqual(item["future_prediction_units"], [0] * 5)

    def test_insufficient_history_retained(self):
        text = history([1] * 14) + history([2] * 3, "B").split("\n", 1)[1]
        result = evaluate_history(text)
        self.assertEqual(result["insufficient_history_count"], 1)
        self.assertEqual(result["evaluated_series_count"], 1)
        self.assertEqual(result["series"][1]["required_observations"], 14)
        self.assertNotIn("models", result["series"][1])

    def test_invalid_settings(self):
        for kwargs in ({"horizon": 0}, {"horizon": True}, {"horizon": 91}, {"window": 366},
                       {"period": -1}, {"alpha": 0}, {"alpha": float("nan")},
                       {"alpha": float("inf")}, {"alpha": True}, {"alpha": 1.1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                evaluate_history(history([1] * 20), **kwargs)

    def test_future_calendar_overflow(self):
        with self.assertRaisesRegex(ValueError, "calendar range"):
            evaluate_history(history([1] * 3, start=date(9999, 12, 29)),
                             horizon=1, window=1, period=1)

    def test_cli_fixture(self):
        output = subprocess.check_output([sys.executable, "-m", "src.demand_forecast",
                                          "--input", str(FIXTURE)], text=True)
        self.assertEqual(json.loads(output), evaluate_history(FIXTURE.read_text()))
