import copy
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.inventory import LIMIT
from src.multi_period_inventory import ScheduleConfig, Receipt
from src.multi_sku_inventory import BudgetSKU, MultiSKUInventory, MAX_BUDGET, simulate_multi_sku
from src.stochastic_inventory import Distribution, StochasticInventory, MAX_SEED

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/multi-sku-inventory.json"
DEMAND = Distribution(((1, 1), (3, 2)))
LEAD = Distribution(((1, 1), (3, 1)))


def sku(name, **changes):
    config = ScheduleConfig(**{
        "horizon": 4, "initial_stock": 2, "max_order": 6, "holding": 1,
        "shortage": 10, "unit_order": 4, "fixed_order": 2, **changes,
    })
    return BudgetSKU(name, config, DEMAND, LEAD)


def env(skus=None, **changes):
    return MultiSKUInventory(skus if skus is not None else (sku("A"), sku("B")),
                             **{"daily_budget_cents": 20, "episode_budget_cents": 25,
                                "seed": 42, **changes})


class MultiSKUTests(unittest.TestCase):
    def test_budget_exact_boundary_and_episode_exhaustion(self):
        e = env()
        result = e.step({"A": 2, "B": 2})
        self.assertEqual(result.purchase_spend_cents, 20)
        self.assertEqual(result.unused_daily_budget_cents, 0)
        self.assertEqual(result.remaining_episode_budget_cents, 5)
        self.assertEqual(sum(row.purchase_cost_cents + row.fixed_order_cost_cents
                             for _, row in result.items), 20)
        before = e.observation()
        with self.assertRaisesRegex(ValueError, "budget"):
            e.step({"A": 1, "B": 0})  # Costs six cents; only five remain.
        self.assertEqual(e.observation(), before)
        e.step({"A": 0, "B": 0})
        self.assertEqual(e.observation().remaining_episode_budget_cents, 5)

    def test_daily_cap_not_carried_forward(self):
        e = env(episode_budget_cents=100)
        e.step({"A": 0, "B": 0})
        before = e.observation()
        with self.assertRaisesRegex(ValueError, "budget"):
            e.step({"A": 3, "B": 2})  # 24 cents > daily cap.
        self.assertEqual(e.observation(), before)
        self.assertEqual(e.step({"A": 2, "B": 2}).purchase_spend_cents, 20)

    def test_invalid_action_atomicity_including_last_sku(self):
        e = env((sku("A"), sku("B", initial_stock=LIMIT - 1,
                               initial_receipts=(Receipt(1, 1),))))
        before = e.observation()
        for action in [{"A": 1}, {"A": 1, "B": 0, "C": 0}, {"A": 1, "B": True},
                       {"A": 1, "B": -1}, {"A": 1, "B": 7}, {"A": 1, "B": 1}, None]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                e.step(action)
            self.assertEqual(e.observation(), before)
        clean = env((sku("A"), sku("B", initial_stock=LIMIT - 1,
                                   initial_receipts=(Receipt(1, 1),))))
        self.assertEqual(e.step({"A": 1, "B": 0}), clean.step({"A": 1, "B": 0}))

    def test_seed_order_invariance_and_single_sku_parity(self):
        a, b = sku("A"), sku("B")
        left = env((a, b), episode_budget_cents=100)
        right = env((b, a), episode_budget_cents=100)
        alone = env((a,), episode_budget_cents=100)
        seed = int.from_bytes(hashlib.sha256(b"multi-sku-v1:42:A").digest(), "big") & MAX_SEED
        reference = StochasticInventory(a.config, a.demand, a.lead_time, seed=seed)
        self.assertEqual(left.observation(), right.observation())
        self.assertEqual(set(asdict(left.observation())), {
            "next_day", "daily_budget_cents", "remaining_episode_budget_cents", "items"})
        for _ in range(4):
            action = {"A": 1, "B": 0}
            one = left.step(action)
            self.assertEqual(one, right.step(action))
            self.assertEqual(dict(one.items)["A"], dict(alone.step({"A": 1}).items)["A"])
            self.assertEqual(dict(one.items)["A"], reference.step(1))
        self.assertTrue(left.done)
        with self.assertRaises(RuntimeError):
            left.step({"A": 0, "B": 0})
        self.assertEqual(left.reset(), right.reset())
        self.assertEqual(left.reset(43), right.reset(43))
        self.assertEqual(left.step({"A": 1, "B": 0}), right.step({"A": 1, "B": 0}))

    def test_zero_budget_free_orders_and_zero_demand(self):
        free = replace(sku("A", unit_order=0, fixed_order=0), demand=Distribution(((0, 1),)))
        e = env((free,), daily_budget_cents=0, episode_budget_cents=0)
        day = e.step({"A": 5})
        self.assertEqual(day.purchase_spend_cents, 0)
        self.assertEqual(dict(day.items)["A"].ordered, 5)
        paid = env((sku("A"),), daily_budget_cents=0)
        with self.assertRaises(ValueError):
            paid.step({"A": 1})

    def test_invalid_configs(self):
        for changes in [{"daily_budget_cents": -1}, {"episode_budget_cents": True},
                        {"episode_budget_cents": MAX_BUDGET + 1}, {"seed": None},
                        {"seed": MAX_SEED + 1}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                env(**changes)
        for skus in [(), [sku("A")], (sku("A"), sku("A")), (sku("A"), sku("B", horizon=3)),
                     tuple(sku(str(i)) for i in range(13)), (object(),)]:
            with self.subTest(skus=skus), self.assertRaises(ValueError):
                env(skus)
        with self.assertRaises(ValueError):
            sku("bad id")
        with self.assertRaises(ValueError):
            replace(sku("A"), lead_time=Distribution(((0, 1),)))

    def test_example_accounting(self):
        data = json.loads(EXAMPLE.read_text())
        before = copy.deepcopy(data)
        report = simulate_multi_sku(data)
        self.assertEqual(data, before)
        self.assertEqual(report, simulate_multi_sku(data))
        self.assertEqual(report, simulate_multi_sku({**data, "skus": list(reversed(data["skus"]))}))
        self.assertEqual([row["purchase_spend_cents"] for row in report["days"]], [20, 16, 5, 0])
        summary = report["summary"]
        self.assertEqual(summary["purchase_spend_cents"], 41)
        self.assertEqual(summary["remaining_episode_budget_cents"], 0)
        self.assertEqual(summary["purchase_cost_cents"], 35)
        self.assertEqual(summary["fixed_order_cost_cents"], 6)
        self.assertEqual(summary["demand"], summary["served"] + summary["lost"])
        self.assertEqual(summary["fill_rate"], summary["served"] / summary["demand"])
        for row in report["per_sku"].values():
            self.assertEqual(row["initial_stock"] + row["received"], row["served"] + row["terminal_stock"])
            self.assertEqual(row["initial_pending_units"] + row["ordered"],
                             row["received"] + row["terminal_pending_units"])
        for key in ("holding_cost_cents", "shortage_cost_cents", "purchase_cost_cents",
                    "fixed_order_cost_cents", "total_cost_cents"):
            self.assertEqual(summary[key], sum(row[key] for row in report["per_sku"].values()))
        self.assertEqual(summary["total_cost_cents"], sum(summary[key] for key in (
            "holding_cost_cents", "shortage_cost_cents", "purchase_cost_cents", "fixed_order_cost_cents")))

    def test_zero_demand_and_terminal_receipt_report(self):
        data = json.loads(EXAMPLE.read_text())
        for item in data["skus"]:
            item["demand"] = [{"value": 0, "weight": 1}]
            item["lead_time"] = [{"value": 10, "weight": 1}]
        result = simulate_multi_sku(data)
        self.assertIsNone(result["summary"]["fill_rate"])
        self.assertIsNone(result["per_sku"]["A"]["fill_rate"])
        self.assertEqual(result["per_sku"]["A"]["terminal_receipts"],
                         [{"due_day": 11, "units": 4}, {"due_day": 13, "units": 1}])
        self.assertEqual(result["per_sku"]["A"]["terminal_pending_units"], 5)

    def test_json_shapes_and_cli(self):
        raw = json.loads(EXAMPLE.read_text())
        for data in [{**raw, "extra": 0}, {**raw, "orders": []},
                     {**raw, "orders": [{"A": 0}] * 4}, {**raw, "skus": [None]}]:
            with self.assertRaises(ValueError):
                simulate_multi_sku(data)
        cmd = [sys.executable, "-m", "src.multi_sku_inventory", "--input"]
        self.assertEqual(json.loads(subprocess.check_output([*cmd, str(EXAMPLE)], text=True)),
                         simulate_multi_sku(raw))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            for content in ['{"seed": 1, "seed": 2}', " " * 1_000_001, "{"]:
                path.write_text(content)
                result = subprocess.run([*cmd, str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
