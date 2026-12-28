import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.budget_policy_eval import baseline_policies, compare_baselines, from_json, NAMES
from src.multi_period_inventory import Receipt, ScheduleConfig
from src.multi_sku_inventory import BudgetSKU, MultiSKUInventory, skus_from_json
from src.stochastic_inventory import Distribution

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/budget-policy-comparison.json"
D = Distribution(((2, 1), (4, 1)))
L = Distribution(((1, 1), (2, 1)))


def sku(name, **kw):
    config = ScheduleConfig(**{"horizon": 4, "initial_stock": 0, "max_order": 8,
                                "holding": 1, "shortage": 10, "unit_order": 3,
                                "fixed_order": 2, **kw})
    return BudgetSKU(name, config, D, L)


class BudgetPolicyTests(unittest.TestCase):
    def test_priority_and_partial_allocation(self):
        skus = (sku("B", shortage=20), sku("A"))
        policies = baseline_policies(skus, {"A": 5, "B": 5})
        env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=50, seed=42)
        obs = env.observation()
        self.assertEqual(policies["no_order"](obs), {"A": 0, "B": 0})
        self.assertEqual(policies["order_up_to"](obs), {"A": 5, "B": 0})
        self.assertEqual(policies["shortage_priority"](obs), {"A": 0, "B": 5})
        env = MultiSKUInventory(skus, daily_budget_cents=11, episode_budget_cents=50, seed=42)
        self.assertEqual(policies["order_up_to"](env.observation()), {"A": 3, "B": 0})
        self.assertEqual(env.step(policies["order_up_to"](env.observation())).purchase_spend_cents, 11)

    def test_pending_caps_free_orders_and_fixed_fee(self):
        skus = (sku("A", initial_stock=4, initial_receipts=(Receipt(3, 3),)),
                sku("B", unit_order=0, fixed_order=2, max_order=3),
                sku("C", unit_order=0, fixed_order=0))
        targets = {"A": 6, "B": 6, "C": 6}
        policies = baseline_policies(skus, targets)
        env = MultiSKUInventory(skus, daily_budget_cents=1, episode_budget_cents=10, seed=42)
        self.assertEqual(policies["order_up_to"](env.observation()), {"A": 0, "B": 0, "C": 6})
        env = MultiSKUInventory(skus, daily_budget_cents=10, episode_budget_cents=2, seed=42)
        self.assertEqual(policies["order_up_to"](env.observation()), {"A": 0, "B": 3, "C": 6})
        env.step(policies["order_up_to"](env.observation()))
        self.assertEqual(env.observation().remaining_episode_budget_cents, 0)

    def test_ties_order_and_target_snapshot(self):
        skus = (sku("B"), sku("A"))
        targets = {"B": 5, "A": 5}
        policies = baseline_policies(skus, targets)
        targets["A"] = 0
        env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=30, seed=42)
        self.assertEqual(policies["shortage_priority"](env.observation()), {"A": 5, "B": 0})
        with self.assertRaises(ValueError):
            policies["order_up_to"](MultiSKUInventory((skus[0],), daily_budget_cents=20,
                                                       episode_budget_cents=30, seed=42).observation())

    def test_feasibility_and_matched_seeds(self):
        data = json.loads(EXAMPLE.read_text())
        before = copy.deepcopy(data)
        result = from_json(data)
        self.assertEqual(data, before)
        self.assertEqual(result, from_json(data))
        self.assertEqual(result, from_json({**data, "skus": list(reversed(data["skus"]))}))
        self.assertEqual(tuple(result["policies"]), NAMES)
        base = result["policies"]["no_order"]["episodes"]
        for name, report in result["policies"].items():
            episodes = report["episodes"]
            self.assertEqual([x["seed"] for x in episodes], data["seeds"])
            self.assertEqual([x["demand"] for x in episodes], [x["demand"] for x in base])
            for row, ref in zip(episodes, base):
                self.assertEqual(row["demand"], row["served"] + row["lost"])
                self.assertLessEqual(row["purchase_spend_cents"], data["episode_budget_cents"])
                self.assertEqual(row["purchase_spend_cents"],
                                 row["purchase_cost_cents"] + row["fixed_order_cost_cents"])
                self.assertEqual(row["demand"], sum(x["demand"] for x in row["per_sku"].values()))
                for key, item in row["per_sku"].items():
                    self.assertEqual(item["demand"], ref["per_sku"][key]["demand"])
            self.assertAlmostEqual(report["mean_paired_cost_delta_vs_no_order_cents"],
                                   report["mean_cost_cents"] - result["policies"]["no_order"]["mean_cost_cents"])
            self.assertEqual(report["unit_fill_rate"], report["total_served"] / report["total_demand"])
        self.assertEqual(result["policies"]["no_order"]["mean_purchase_spend_cents"], 0)

    def test_daily_budget_for_every_policy(self):
        data = json.loads(EXAMPLE.read_text())
        skus = skus_from_json(data["skus"])
        for policy in baseline_policies(skus, data["targets"]).values():
            for seed in range(5):
                env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=41, seed=seed)
                while not env.done:
                    day = env.step(policy(env.observation()))
                    self.assertLessEqual(day.purchase_spend_cents, 20)
                    self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)

    def test_zero_demand_and_zero_budget(self):
        data = json.loads(EXAMPLE.read_text())
        data["daily_budget_cents"] = data["episode_budget_cents"] = 0
        for row in data["skus"]:
            row["demand"] = [{"value": 0, "weight": 1}]
        result = from_json(data)
        for report in result["policies"].values():
            self.assertIsNone(report["unit_fill_rate"])
            self.assertEqual(report["mean_purchase_spend_cents"], 0)

    def test_strict_inputs_and_work_limit(self):
        data = json.loads(EXAMPLE.read_text())
        for invalid in [{**data, "seeds": []}, {**data, "seeds": [1, 1]},
                        {**data, "seeds": [True]}, {**data, "seeds": [1.5]},
                        {**data, "seeds": [2**53]}, {**data, "targets": {"A": 3}},
                        {**data, "targets": {"A": 2, "B": True}},
                        {**data, "episode_budget_cents": -1}, {**data, "unknown": 0}]:
            with self.assertRaises(ValueError):
                from_json(invalid)
        skus = tuple(sku(str(i), horizon=366) for i in range(12))
        with self.assertRaisesRegex(ValueError, "work budget"):
            compare_baselines(skus, {s.sku_id: 5 for s in skus}, daily_budget_cents=10,
                              episode_budget_cents=100, seeds=tuple(range(100)))

    def test_cli(self):
        cmd = [sys.executable, "-m", "src.budget_policy_eval", "--input"]
        self.assertEqual(json.loads(subprocess.check_output([*cmd, str(EXAMPLE)], text=True)),
                         from_json(json.loads(EXAMPLE.read_text())))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            original = EXAMPLE.read_text()
            duplicate = original.replace('"seeds": [', '"seeds": [], "seeds": [', 1)
            self.assertNotEqual(duplicate, original)
            # A permissive decoder would return the original valid scenario.
            self.assertEqual(json.loads(duplicate), json.loads(original))
            for raw, expected in [(duplicate, "duplicate JSON object key"),
                                  (" " * 1_000_001, "input exceeds 1 MB"),
                                  ("{", "Expecting property name")]:
                with self.subTest(expected=expected):
                    path.write_text(raw)
                    result = subprocess.run([*cmd, str(path)], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertFalse(result.stdout)
                    self.assertIn(expected, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
