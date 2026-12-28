"""Check forecast, stock netting and exact procurement composition."""
from datetime import date, timedelta
from fractions import Fraction
import math
import random
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.demand_forecast import evaluate_history
from src.procurement import from_json as procurement_from_json
from src.replenishment_planning import _smoothing_total, plan_replenishment

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "examples/replenishment.json").read_text())
HISTORY = (ROOT / "examples/demand-seasonal.csv").read_text()


class ReplenishmentTests(unittest.TestCase):
    def test_demo_composes_core_outputs(self):
        report = plan_replenishment(HISTORY, CONFIG)
        expected = evaluate_history(HISTORY)["series"][0]["models"]["seasonal_naive"]
        self.assertEqual(report["forecast"]["future_prediction_units"], expected["future_prediction_units"])
        self.assertEqual(report["forecast"]["holdout_metrics"], expected["holdout_metrics"])
        self.assertEqual(report["forecast"]["origin_date"], "2026-01-28")
        self.assertEqual(report["replenishment"], {
            "rounded_forecast_units": 95, "buffer_units": 15, "target_units": 110,
            "on_hand_units": 20, "confirmed_inbound_units": 10, "available_units": 30,
            "net_requirement_units": 80, "target_shortfall_after_orders_units": 0,
        })
        self.assertEqual(report["procurement"], procurement_from_json({
            "sku_id": CONFIG["sku_id"], "required_units": 80, "deadline_days": 5,
            "shortage_cost_cents": 20, "suppliers": CONFIG["suppliers"],
        }))
        self.assertEqual(report["procurement"]["purchase_cost_cents"], 620)

    def test_explicit_model_and_round_once(self):
        history = "date,warehouse_id,sku_id,demand_units\n" + "".join(
            f"2026-01-{day:02d},North,Widget-A,{[1, 1, 2][(day-1)%3]}\n" for day in range(1, 7))
        config = {**CONFIG, "model": "historical_mean", "horizon": 2, "window": 2, "period": 2,
                  "deadline_days": 2, "on_hand_units": 0, "confirmed_inbound_units": 0, "buffer_units": 0}
        result = plan_replenishment(history, config)
        self.assertAlmostEqual(result["forecast"]["point_forecast_total_units"], 8/3)
        self.assertEqual(result["replenishment"]["rounded_forecast_units"], 3)
        self.assertEqual(result["replenishment"]["net_requirement_units"], 3)

    def test_mean_rounding_preserves_exact_integer_and_unit_limit(self):
        cases = [
            ("historical_mean", [1] * 14 + [0] * 36, 25, 1, 7),
            ("trailing_mean", [0] * 25 + [1] * 14 + [0] * 36, 25, 50, 7),
            ("historical_mean", [133] * 29 + [143], 15, 1, 2000),
        ]
        for model, units, horizon, window, expected in cases:
            with self.subTest(model=model, expected=expected):
                history = "date,warehouse_id,sku_id,demand_units\n" + "".join(
                    f"{date(2026, 1, 1) + timedelta(days=i)},North,Widget-A,{units[i]}\n"
                    for i in range(len(units)))
                config = {**CONFIG, "model": model, "horizon": horizon, "window": window,
                          "period": 1, "deadline_days": 5,
                          "on_hand_units": 0, "confirmed_inbound_units": 0, "buffer_units": 0}
                report = plan_replenishment(history, config)
                self.assertEqual(report["forecast"]["point_forecast_total_units"], expected)
                self.assertEqual(report["replenishment"]["rounded_forecast_units"], expected)
                self.assertEqual(report["procurement"]["required_units"], expected)

    def test_smoothing_rounding_preserves_integer_and_fractional_demand(self):
        cases = [
            ([1, 1, 41], 0.1, 1, 5.0, 5),
            ([1, 1, 42], 0.1, 1, 5.1, 6),
            ([0, 0, 1], 5e-324, 1, 5e-324, 1),
            ([1, 1, 41, 2], 1, 2, 4.0, 4),
            ([1, 1, 41, 1, 1], 0.1, 3, 12.72, 13),
            ([1000, 1000, 11000], 0.1, 1, 2000.0, 2000),
        ]
        for units, alpha, horizon, total, rounded in cases:
            with self.subTest(units=units, alpha=alpha, horizon=horizon):
                history = "date,warehouse_id,sku_id,demand_units\n" + "".join(
                    f"{date(2026, 1, 1) + timedelta(days=i)},North,Widget-A,{unit}\n"
                    for i, unit in enumerate(units))
                config = {**CONFIG, "model": "exponential_smoothing", "horizon": horizon,
                          "window": 1, "period": 1, "alpha": alpha, "deadline_days": 1,
                          "on_hand_units": 0, "confirmed_inbound_units": 0, "buffer_units": 0}
                report = plan_replenishment(history, config)
                self.assertEqual(report["forecast"]["point_forecast_total_units"], total)
                self.assertEqual(report["replenishment"]["rounded_forecast_units"], rounded)
                self.assertEqual(report["procurement"]["required_units"], rounded)

    def test_smoothing_precision_against_exact_reference(self):
        rng = random.Random(124)
        for _ in range(100):
            units = tuple(rng.randrange(100) for _ in range(rng.randrange(3, 20)))
            alpha = rng.choice((0.1, 0.3, 0.9999999999999999, 5e-324, 1, 0.001))
            horizon = rng.randrange(1, 91)
            weight = Fraction(str(alpha))
            level = Fraction(units[0])
            for observation in units[1:]:
                level = weight * observation + (1 - weight) * level
            expected = horizon * level
            self.assertEqual(_smoothing_total(units, alpha, horizon),
                             (float(expected), math.ceil(expected)))

    def test_smoothing_extreme_precision_and_history_limit(self):
        # The first two orders cancel: the level is 3 + alpha**3.
        # Its float is exactly 3, but its upward integer total is 4.
        self.assertEqual(_smoothing_total((3, 4, 1, 4), 5e-324, 1), (3.0, 4))
        self.assertEqual(_smoothing_total((1, 2) * 5000, 5e-324, 90), (90.0, 91))
        self.assertEqual(_smoothing_total((2,) * 10000, 5e-324, 90), (180.0, 180))

    def test_unrelated_calendar_boundary_does_not_block_selected_forecast(self):
        history = HISTORY.rstrip() + "\n" + "".join(
            f"{date.max - timedelta(days=14-i)},Other,Widget-A,1\n" for i in range(15))
        self.assertEqual(plan_replenishment(history, CONFIG), plan_replenishment(HISTORY, CONFIG))
        with self.assertRaisesRegex(ValueError, "calendar range"):
            plan_replenishment(history, {**CONFIG, "warehouse_id": "Other"})
        with self.assertRaisesRegex(ValueError, "duplicate daily observation"):
            plan_replenishment(history + "9999-12-31,Other,Widget-A,1\n", CONFIG)

    def test_cli_rejects_duplicate_configuration_keys(self):
        raw = json.dumps(CONFIG)
        variants = [raw.replace('"buffer_units": 15', '"buffer_units": 15, "buffer_units": 0'),
                    raw.replace('"capacity": 60', '"capacity": 60, "capacity": 0')]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for duplicate in variants:
                self.assertNotEqual(duplicate, raw)
                path.write_text(duplicate, encoding="utf-8")
                result = subprocess.run([sys.executable, "-m", "src.replenishment_planning",
                                         "--history", str(ROOT / "examples/demand-seasonal.csv"),
                                         "--input", str(path)], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_no_requirement_when_stock_exceeds_target(self):
        result = plan_replenishment(HISTORY, {**CONFIG, "on_hand_units": 200})
        self.assertEqual(result["replenishment"]["net_requirement_units"], 0)
        self.assertEqual(result["procurement"]["ordered_units"], 0)
        self.assertEqual(result["procurement"]["optimized_cost_cents"], 0)

    def test_unmet_target_when_deadline_or_economics_prevent_order(self):
        for update in ({"deadline_days": 0}, {"shortage_cost_cents": 0}):
            result = plan_replenishment(HISTORY, {**CONFIG, **update})
            self.assertEqual(result["procurement"]["ordered_units"], 0)
            self.assertEqual(result["replenishment"]["target_shortfall_after_orders_units"], 80)

    def test_select_exact_warehouse_and_no_automatic_model_selection(self):
        result = plan_replenishment(HISTORY, {**CONFIG, "warehouse_id": "South",
                                             "model": "historical_mean"})
        self.assertEqual(result["warehouse_id"], "South")
        self.assertEqual(result["forecast"]["model"], "historical_mean")
        self.assertEqual(result["forecast"]["future_prediction_units"],
                         evaluate_history(HISTORY)["series"][1]["models"]["historical_mean"]["future_prediction_units"])
        with self.assertRaises(ValueError):
            plan_replenishment(HISTORY, {**CONFIG, "warehouse_id": "Absent"})

    def test_missing_history_and_invalid_config(self):
        short = "date,warehouse_id,sku_id,demand_units\n2026-01-01,North,Widget-A,2\n"
        with self.assertRaisesRegex(ValueError, "insufficient"):
            plan_replenishment(short, CONFIG)
        for update in ({"model": "auto"}, {"model": []}, {"on_hand_units": True},
                       {"confirmed_inbound_units": -1}, {"deadline_days": 8},
                       {"buffer_units": 2001}, {"sku_id": "invalid id"}, {"extra": 0},
                       {"suppliers": []}, {"alpha": True}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                plan_replenishment(HISTORY, {**CONFIG, **update})
        invalid = dict(CONFIG)
        del invalid["model"]
        with self.assertRaises(ValueError):
            plan_replenishment(HISTORY, invalid)

    def test_exact_cli_parity(self):
        output = subprocess.check_output([sys.executable, "-m", "src.replenishment_planning",
                                          "--history", str(ROOT / "examples/demand-seasonal.csv"),
                                          "--input", str(ROOT / "examples/replenishment.json")],
                                         cwd=ROOT, text=True)
        self.assertEqual(json.loads(output), plan_replenishment(HISTORY, CONFIG))


if __name__ == "__main__":
    unittest.main()
