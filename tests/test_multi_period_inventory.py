import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.inventory import Config, Inventory, LIMIT
from src.multi_period_inventory import (
    MAX_HORIZON, MAX_LEAD_TIME, MultiPeriodInventory, Receipt, ScheduleConfig,
    simulate_schedule,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/multi-period-inventory.json"


def config(**changes):
    return ScheduleConfig(**{
        "horizon": 5, "initial_stock": 4, "max_order": 10,
        "holding": 2, "shortage": 15, "unit_order": 4, "fixed_order": 3,
        **changes,
    })


class ScheduleTests(unittest.TestCase):
    def test_example_and_conservation(self):
        data = json.loads(EXAMPLE.read_text())
        original = copy.deepcopy(data)
        report = simulate_schedule(data)
        self.assertEqual(data, original)
        self.assertEqual(report, simulate_schedule(data))
        self.assertEqual([d["received"] for d in report["days"]], [0, 0, 12, 0, 0])
        self.assertEqual([d["lost"] for d in report["days"]], [0, 3, 0, 0, 1])
        summary = report["summary"]
        self.assertEqual(summary["fill_rate"], 0.8)
        self.assertEqual(summary["total_cost_cents"], 139)
        self.assertEqual(summary["holding_cost_cents"], 22)
        self.assertEqual(summary["shortage_cost_cents"], 60)
        self.assertEqual(summary["purchase_cost_cents"], 48)
        self.assertEqual(summary["fixed_order_cost_cents"], 9)
        self.assertEqual(summary["total_cost_cents"], sum(summary[key] for key in (
            "holding_cost_cents", "shortage_cost_cents", "purchase_cost_cents",
            "fixed_order_cost_cents")))
        self.assertEqual(summary["initial_stock"] + summary["received"],
                         summary["served"] + summary["terminal_stock"])
        self.assertEqual(summary["initial_pending_units"] + summary["ordered"],
                         summary["received"] + summary["terminal_pending_units"])
        self.assertEqual(summary["served"] + summary["lost"], summary["demand"])
        self.assertEqual(report["terminal_receipts"], [{"due_day": 7, "units": 5}])
        for day in report["days"]:
            self.assertEqual(day["opening_stock"] + day["received"],
                             day["served"] + day["closing_stock"])

    def test_fixed_lead_full_fill_parity(self):
        baseline = Inventory(Config(horizon=5, initial_stock=4, max_order=10,
                                    max_demand=10, lead_time=2, holding=2,
                                    shortage=15, unit_order=4, fixed_order=3))
        env = MultiPeriodInventory(config())
        for order, demand in [(5, 3), (4, 4), (0, 6), (3, 2), (0, 5)]:
            obs, reward, done, info = baseline.step_with_outcome(order, full=True, demand=demand)
            actual = env.step(order, lead_time=2, demand=demand)
            self.assertEqual((actual.received, actual.served, actual.lost,
                              actual.closing_stock, actual.total_cost_cents),
                             (info["received"], info["served"], info["lost"], obs[1], -reward))
            self.assertEqual(actual.pending_units, sum(obs[3:]))
            self.assertEqual(env.done, done)

    def test_due_on_first_day_and_after_horizon(self):
        env = MultiPeriodInventory(config(horizon=1, initial_stock=0,
                                          initial_receipts=(Receipt(1, 3), Receipt(1, 2))))
        self.assertEqual(env.observation().pending, (Receipt(1, 5),))
        original = env.observation()
        result = env.step(1, lead_time=MAX_LEAD_TIME, demand=5)
        self.assertEqual((result.received, result.served, result.closing_stock), (5, 5, 0))
        self.assertEqual(result.order_due_day, 366)
        self.assertEqual(result.total_cost_cents, 7)
        self.assertEqual(env.observation().pending, (Receipt(366, 1),))
        self.assertTrue(env.done)
        with self.assertRaises(RuntimeError):
            env.step(0, lead_time=1, demand=0)
        self.assertEqual(env.reset(), original)

    def test_zero_demand_and_no_order(self):
        data = json.loads(EXAMPLE.read_text())
        for row in data["schedule"]:
            row.update(order_units=0, demand=0)
        report = simulate_schedule(data)
        self.assertIsNone(report["summary"]["fill_rate"])
        self.assertEqual(report["summary"]["purchase_cost_cents"], 0)
        self.assertEqual(report["summary"]["fixed_order_cost_cents"], 0)
        self.assertTrue(all(d["order_due_day"] is None for d in report["days"]))

    def test_invalid_configuration(self):
        for changes in [
            {"horizon": 0}, {"horizon": MAX_HORIZON + 1}, {"horizon": True},
            {"max_order": -1}, {"holding": 1.0}, {"initial_stock": LIMIT + 1},
            {"initial_receipts": []}, {"initial_receipts": (object(),)},
            {"initial_receipts": (Receipt(371, 1),)},
            {"initial_stock": LIMIT, "initial_receipts": (Receipt(1, 1),)},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                config(**changes)
        for due, units in [(0, 1), (1, 0), (True, 1), (1, False), (732, 1)]:
            with self.subTest(due=due, units=units), self.assertRaises(ValueError):
                Receipt(due, units)

    def test_invalid_step_does_not_consume_receipt(self):
        env = MultiPeriodInventory(config(initial_stock=LIMIT - 1,
                                          initial_receipts=(Receipt(1, 1),)))
        before = env.observation()
        for order, lead, demand in [(1, 1, 1), (True, 1, 1), (-1, 1, 1),
                                    (11, 1, 1), (0, 0, 1), (0, 366, 1),
                                    (0, True, 1), (0, 1, -1), (0, 1, LIMIT + 1)]:
            with self.subTest(order=order, lead=lead, demand=demand):
                with self.assertRaises(ValueError):
                    env.step(order, lead_time=lead, demand=demand)
                self.assertEqual(env.observation(), before)
        self.assertEqual(env.step(0, lead_time=1, demand=LIMIT).received, 1)

    def test_invalid_json_shapes(self):
        for change in [
            lambda d: d.update(extra=1),
            lambda d: d["config"].pop("holding"),
            lambda d: d["config"].update(initial_receipts=[{"due_day": 1}]),
            lambda d: d["schedule"].pop(),
            lambda d: d["schedule"][0].update(extra=1),
            lambda d: d["schedule"].__setitem__(0, None),
        ]:
            data = json.loads(EXAMPLE.read_text())
            change(data)
            with self.assertRaises(ValueError):
                simulate_schedule(data)
        with self.assertRaises(ValueError):
            simulate_schedule(None)

    def test_maximum_horizon_and_lead_time(self):
        env = MultiPeriodInventory(config(horizon=MAX_HORIZON))
        for _ in range(MAX_HORIZON):
            outcome = env.step(1, lead_time=MAX_LEAD_TIME, demand=0)
        self.assertEqual(outcome.order_due_day, MAX_HORIZON + MAX_LEAD_TIME)
        self.assertEqual(outcome.received, 1)
        self.assertEqual(outcome.pending_units, MAX_LEAD_TIME)
        self.assertTrue(env.done)

    def test_cli_parity_and_invalid_input(self):
        cmd = [sys.executable, "-m", "src.multi_period_inventory", "--input"]
        raw = subprocess.check_output([*cmd, str(EXAMPLE)], text=True)
        self.assertEqual(json.loads(raw), simulate_schedule(json.loads(EXAMPLE.read_text())))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            for content in ['{"config": {}, "config": {}}', " " * 1_000_001, "{"]:
                path.write_text(content)
                result = subprocess.run([*cmd, str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
