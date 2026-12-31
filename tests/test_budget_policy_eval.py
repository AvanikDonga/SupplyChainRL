import copy
from fractions import Fraction
import random
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.budget_policy_eval import (
    ADAPTIVE_NAMES, BALANCED_NAMES, DEMAND_NAMES, NAMES, PACED_NAMES, SERVICE_NAMES, baseline_policies, compare_baselines, from_json,
)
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

    def test_balanced_coverage_shares_budget_and_charges_fee_once(self):
        skus = (sku("B", shortage=20), sku("A"))
        targets = {"A": 5, "B": 5}
        policies = baseline_policies(skus, targets, include_balanced=True)
        self.assertEqual(tuple(policies), BALANCED_NAMES)
        env = MultiSKUInventory(skus, daily_budget_cents=19, episode_budget_cents=19, seed=42)
        obs = env.observation()
        self.assertEqual(policies["order_up_to"](obs), {"A": 5, "B": 0})
        self.assertEqual(policies["balanced_coverage"](obs), {"A": 2, "B": 3})
        self.assertEqual(policies["balanced_coverage"](obs),
                         baseline_policies(tuple(reversed(skus)), targets, include_balanced=True)
                         ["balanced_coverage"](obs))
        self.assertEqual(env.step(policies["balanced_coverage"](obs)).purchase_spend_cents, 19)
        self.assertEqual(policies["balanced_coverage"](env.observation()), {"A": 0, "B": 0})

    def test_balanced_relative_coverage_and_tie_break(self):
        skus = (sku("B"), sku("A"))
        env = MultiSKUInventory(skus, daily_budget_cents=22, episode_budget_cents=22, seed=42)
        policy = baseline_policies(skus, {"A": 4, "B": 8},
                                   include_balanced=True)["balanced_coverage"]
        self.assertEqual(policy(env.observation()), {"A": 2, "B": 4})
        env = MultiSKUInventory(skus, daily_budget_cents=19, episode_budget_cents=19, seed=42)
        policy = baseline_policies(skus, {"A": 5, "B": 5},
                                   include_balanced=True)["balanced_coverage"]
        self.assertEqual(policy(env.observation()), {"A": 3, "B": 2})

    def test_balanced_pending_free_zero_target_and_order_cap(self):
        skus = (sku("A", initial_stock=1, initial_receipts=(Receipt(2, 3),)),
                sku("B"), sku("C", unit_order=0, fixed_order=0, max_order=3),
                sku("D", unit_order=0, fixed_order=0))
        targets = {"A": 6, "B": 6, "C": 6, "D": 0}
        policy = baseline_policies(skus, targets, include_balanced=True)["balanced_coverage"]
        env = MultiSKUInventory(skus, daily_budget_cents=100, episode_budget_cents=14, seed=42)
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 4, "C": 3, "D": 0})
        self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 14)
        for bad in (1, None, "yes"):
            with self.assertRaises(ValueError):
                baseline_policies(skus, targets, include_balanced=bad)

    def test_balanced_large_quantities_and_unaffordable_fee(self):
        skus = (sku("A", fixed_order=100, unit_order=0, max_order=1_000_000),
                sku("B", fixed_order=0, unit_order=0, max_order=1_000_000))
        targets = {"A": 1_000_000, "B": 1_000_000}
        env = MultiSKUInventory(skus, daily_budget_cents=1, episode_budget_cents=1, seed=1)
        policy = baseline_policies(skus, targets, include_balanced=True)["balanced_coverage"]
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 1_000_000})
        self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 0)

    def test_balanced_rounds_threshold_up_for_disparate_targets(self):
        skus = (sku("A", max_order=1_000_000, unit_order=1, fixed_order=0),
                sku("B", unit_order=1, fixed_order=0))
        targets = {"A": 1_000_000, "B": 2}
        env = MultiSKUInventory(skus, daily_budget_cents=500_003,
                                episode_budget_cents=500_003, seed=1)
        policy = baseline_policies(skus, targets, include_balanced=True)["balanced_coverage"]
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 500_001, "B": 2})
        self.assertEqual(env.step(orders).purchase_spend_cents, 500_003)

    def test_balanced_recomputes_after_unaffordable_threshold_increment(self):
        # All next units initially cost <= budget, but not jointly. The
        # expensive SKU blocks the first threshold; remaining funds must
        # still be distributed across the other SKUs rather than first-fit.
        skus = (sku("A", unit_order=8, fixed_order=0, shortage=30),
                sku("B", unit_order=1, fixed_order=0, max_order=10),
                sku("C", unit_order=1, fixed_order=0, max_order=10))
        targets = {"A": 2, "B": 10, "C": 10}
        env = MultiSKUInventory(skus, daily_budget_cents=11,
                                episode_budget_cents=11, seed=1)
        policy = baseline_policies(skus, targets, include_balanced=True)["balanced_coverage"]
        self.assertEqual(policy(env.observation()), {"A": 1, "B": 2, "C": 1})
        # If A's first unit is entirely unaffordable, B and C still share.
        env = MultiSKUInventory(skus, daily_budget_cents=6,
                                episode_budget_cents=6, seed=1)
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 0, "B": 3, "C": 3})
        self.assertEqual(env.step(orders).purchase_spend_cents, 6)

    def test_balanced_no_affordable_unfilled_gap_after_allocation(self):
        skus = (sku("A", fixed_order=7, unit_order=2, max_order=8),
                sku("B", fixed_order=3, unit_order=0, max_order=8),
                sku("C", fixed_order=0, unit_order=5, max_order=5))
        targets = {"A": 8, "B": 6, "C": 7}
        policy = baseline_policies(skus, targets, include_balanced=True)["balanced_coverage"]
        for budget in range(40):
            env = MultiSKUInventory(skus, daily_budget_cents=budget,
                                    episode_budget_cents=budget, seed=1)
            orders = policy(env.observation())
            day = env.step(orders)
            for item in skus:
                key, c = item.sku_id, item.config
                if orders[key] < min(targets[key], c.max_order):
                    cost = c.unit_order + (0 if orders[key] else c.fixed_order)
                    self.assertGreater(cost, day.unused_daily_budget_cents)

    def test_balanced_opt_in_report_preserves_legacy_and_matches_seeds(self):
        data = json.loads(EXAMPLE.read_text())
        before = copy.deepcopy(data)
        legacy = from_json(data)
        report = from_json(data, include_balanced=True)
        self.assertEqual(data, before)
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(tuple(report["policies"]), BALANCED_NAMES)
        self.assertEqual(report, from_json(data, include_balanced=True))
        keys = ("per_sku_fill_rates", "minimum_sku_fill_rate",
                "macro_sku_fill_rate", "sku_fill_rate_gap")
        for name, result in report["policies"].items():
            if name in NAMES:
                self.assertEqual({k: v for k, v in result.items() if k not in keys},
                                 legacy["policies"][name])
            rates = result["per_sku_fill_rates"]
            for key, rate in rates.items():
                served = sum(row["per_sku"][key]["served"] for row in result["episodes"])
                demand = sum(row["per_sku"][key]["demand"] for row in result["episodes"])
                self.assertEqual(rate, served / demand if demand else None)
            defined = [v for v in rates.values() if v is not None]
            self.assertEqual(result["minimum_sku_fill_rate"], min(defined))
            self.assertAlmostEqual(result["macro_sku_fill_rate"], sum(defined) / len(defined))
            self.assertEqual(result["sku_fill_rate_gap"], max(defined) - min(defined))
            for row, ref in zip(result["episodes"], legacy["policies"]["no_order"]["episodes"]):
                self.assertEqual(row["seed"], ref["seed"])
                self.assertEqual(row["demand"], ref["demand"])
                self.assertLessEqual(row["purchase_spend_cents"], data["episode_budget_cents"])
                self.assertEqual({k: v["demand"] for k, v in row["per_sku"].items()},
                                 {k: v["demand"] for k, v in ref["per_sku"].items()})
        self.assertEqual(from_json(data), legacy)
        cmd = [sys.executable, "-m", "src.budget_policy_eval", "--input", str(EXAMPLE),
               "--include-balanced"]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), report)

    def test_balanced_daily_budget_and_undefined_service(self):
        data = json.loads(EXAMPLE.read_text())
        skus = skus_from_json(data["skus"])
        policy = baseline_policies(skus, data["targets"], include_balanced=True)["balanced_coverage"]
        for seed in range(10):
            env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=41, seed=seed)
            while not env.done:
                day = env.step(policy(env.observation()))
                self.assertLessEqual(day.purchase_spend_cents, 20)
                self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)
        data["skus"][0]["demand"] = [{"value": 0, "weight": 1}]
        undefined = data["skus"][0]["sku_id"]
        for result in from_json(data, include_balanced=True)["policies"].values():
            self.assertIsNone(result["per_sku_fill_rates"][undefined])
            defined = [v for v in result["per_sku_fill_rates"].values() if v is not None]
            self.assertEqual(result["minimum_sku_fill_rate"], min(defined))
            self.assertAlmostEqual(result["macro_sku_fill_rate"], sum(defined) / len(defined))
        for row in data["skus"]:
            row["demand"] = [{"value": 0, "weight": 1}]
        for result in from_json(data, include_balanced=True)["policies"].values():
            self.assertTrue(all(v is None for v in result["per_sku_fill_rates"].values()))
            self.assertIsNone(result["minimum_sku_fill_rate"])
            self.assertIsNone(result["macro_sku_fill_rate"])
            self.assertIsNone(result["sku_fill_rate_gap"])

    def test_paced_daily_allowance_recomputes_and_stops_late_orders(self):
        skus = (sku("A", unit_order=1, fixed_order=0, max_order=8),)
        targets = {"A": 8}
        policies = baseline_policies(skus, targets, include_paced=True)
        env = MultiSKUInventory(skus, daily_budget_cents=10, episode_budget_cents=9, seed=42)
        self.assertEqual(tuple(policies), PACED_NAMES)
        policy = policies["paced_coverage"]
        self.assertEqual(policies["balanced_coverage"](env.observation()), {"A": 8})
        self.assertEqual(policy(env.observation()), {"A": 3})
        # Unspent funds are carried in the episode balance, not the daily cap.
        env.step({"A": 0})
        self.assertEqual(policy(env.observation()), {"A": 5})
        env.step({"A": 0})
        self.assertEqual(policy(env.observation()), {"A": 8})
        env.step({"A": 0})
        self.assertEqual(policy(env.observation()), {"A": 0})

    def test_paced_respects_per_sku_order_deadline_and_free_orders(self):
        fast = sku("A", unit_order=0, fixed_order=0, max_order=3)
        slow = BudgetSKU("B", fast.config, D, Distribution(((3, 1),)))
        skus = (slow, fast)
        targets = {"A": 8, "B": 8}
        policy = baseline_policies(skus, targets, include_paced=True)["paced_coverage"]
        env = MultiSKUInventory(skus, daily_budget_cents=0, episode_budget_cents=0, seed=42)
        self.assertEqual(policy(env.observation()), {"A": 3, "B": 3})
        env.step({"A": 0, "B": 0})
        self.assertEqual(policy(env.observation()), {"A": 3, "B": 0})
        self.assertEqual(policy(env.observation()),
                         baseline_policies(tuple(reversed(skus)), targets, include_paced=True)
                         ["paced_coverage"](env.observation()))

    def test_paced_fee_rounding_and_no_possible_arrival(self):
        skus = (sku("A", unit_order=0, fixed_order=2),)
        policy = baseline_policies(skus, {"A": 5}, include_paced=True)["paced_coverage"]
        env = MultiSKUInventory(skus, daily_budget_cents=9, episode_budget_cents=4, seed=42)
        self.assertEqual(policy(env.observation()), {"A": 5})  # ceil(4 / 3) covers fee
        self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 2)
        one_day = (sku("A", horizon=1, unit_order=0, fixed_order=0),)
        env = MultiSKUInventory(one_day, daily_budget_cents=9, episode_budget_cents=4, seed=42)
        self.assertEqual(baseline_policies(one_day, {"A": 5}, include_paced=True)
                         ["paced_coverage"](env.observation()), {"A": 0})

    def test_paced_actionable_deadline_and_urgent_priority(self):
        # B must order today to arrive at all; A has a later deadline.
        urgent = BudgetSKU("B", sku("B", unit_order=0, fixed_order=5).config,
                           D, Distribution(((3, 1),)))
        for stock in (5, 0):
            with self.subTest(later_stock=stock):
                later = sku("A", initial_stock=stock, unit_order=0, fixed_order=5)
                skus = (later, urgent)
                policy = baseline_policies(skus, {"A": 5, "B": 5},
                                           include_paced=True)["paced_coverage"]
                env = MultiSKUInventory(skus, daily_budget_cents=5, episode_budget_cents=5, seed=42)
                self.assertEqual(policy(env.observation()), {"A": 0, "B": 5})
                self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 5)

        # A fully covered early-deadline SKU must not accelerate spending
        # for later gaps; neither may an unaffordable early-deadline SKU.
        for stock, fee in ((5, 0), (0, 10)):
            with self.subTest(early_stock=stock, early_fee=fee):
                early = BudgetSKU("B", sku("B", initial_stock=stock, unit_order=0,
                                           fixed_order=fee).config, D, Distribution(((3, 1),)))
                later = sku("A", fixed_order=0, unit_order=1)
                skus = (early, later)
                env = MultiSKUInventory(skus, daily_budget_cents=6, episode_budget_cents=6, seed=42)
                policy = baseline_policies(skus, {"A": 5, "B": 5},
                                           include_paced=True)["paced_coverage"]
                self.assertEqual(policy(env.observation()), {"A": 2, "B": 0})

    def test_paced_residual_allowance_after_urgent_order(self):
        # B expires today and has a two-unit gap: 2*2 + 1 = 5 cents.
        # A has a later deadline and a larger gap; the remaining eight
        # cents pay its two-unit order and one fixed fee (2*3 + 2).
        urgent = BudgetSKU("B", sku("B", unit_order=2, fixed_order=1).config,
                           D, Distribution(((3, 1),)))
        later = sku("A", unit_order=3, fixed_order=2)
        skus = (later, urgent)
        env = MultiSKUInventory(skus, daily_budget_cents=13, episode_budget_cents=30, seed=42)
        policy = baseline_policies(skus, {"A": 8, "B": 2},
                                   include_paced=True)["paced_coverage"]
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 2, "B": 2})
        day = env.step(orders)
        self.assertEqual(day.purchase_spend_cents, 13)
        self.assertEqual(day.remaining_episode_budget_cents, 17)

    def test_paced_work_limit_counts_both_progressive_policies(self):
        skus = tuple(sku(str(i), horizon=30) for i in range(6))
        targets = {item.sku_id: 5 for item in skus}
        # v3 estimate: 134,280 per episode; 37 fits, 38 exceeds the
        # 5,000,000 limit. v2 still fits at 38. Stop before simulation.
        with patch("src.budget_policy_eval.MultiSKUInventory",
                   side_effect=RuntimeError("simulation started")) as engine:
            with self.assertRaisesRegex(ValueError, "work budget"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(38)), include_paced=True)
            engine.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(37)), include_paced=True)
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(38)), include_balanced=True)

    def test_paced_report_preserves_existing_and_caps(self):
        data = json.loads(EXAMPLE.read_text())
        old = from_json(data, include_balanced=True)
        report = from_json(data, include_paced=True)
        self.assertEqual(report["schema_version"], 3)
        self.assertEqual(tuple(report["policies"]), PACED_NAMES)
        for key, value in old["policies"].items():
            self.assertEqual(report["policies"][key], value)
        self.assertEqual(report, from_json(data, include_balanced=True, include_paced=True))
        paced = report["policies"]["paced_coverage"]
        for row, ref in zip(paced["episodes"], old["policies"]["no_order"]["episodes"]):
            self.assertEqual(row["seed"], ref["seed"])
            self.assertEqual({k: v["demand"] for k, v in row["per_sku"].items()},
                             {k: v["demand"] for k, v in ref["per_sku"].items()})
        skus = skus_from_json(data["skus"])
        policy = baseline_policies(skus, data["targets"], include_paced=True)["paced_coverage"]
        for seed in range(10):
            env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=41, seed=seed)
            while not env.done:
                day = env.step(policy(env.observation()))
                self.assertLessEqual(day.purchase_spend_cents, 20)
                self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)
        for invalid in (None, 1, "yes"):
            with self.assertRaisesRegex(ValueError, "include_paced"):
                from_json(data, include_paced=invalid)
        cmd = [sys.executable, "-m", "src.budget_policy_eval", "--input", str(EXAMPLE),
               "--include-paced"]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), report)

    def test_demand_lead_distribution_and_cost_priority(self):
        # B's rare timely arrival cannot justify the purchase despite
        # its higher shortage penalty; A has a guaranteed timely arrival.
        fast = BudgetSKU("A", sku("A", unit_order=2, fixed_order=0).config,
                         Distribution(((3, 1),)), Distribution(((1, 1),)))
        slow = BudgetSKU("B", sku("B", shortage=20, unit_order=2, fixed_order=0).config,
                         Distribution(((3, 1),)), Distribution(((1, 1), (4, 99))))
        skus = (slow, fast)
        targets = {"A": 6, "B": 6}
        env = MultiSKUInventory(skus, daily_budget_cents=12, episode_budget_cents=12, seed=1)
        policy = baseline_policies(skus, targets, include_demand=True)["demand_aware"]
        self.assertEqual(policy(env.observation()), {"A": 6, "B": 0})
        self.assertEqual(policy(env.observation()),
                         baseline_policies(tuple(reversed(skus)), targets, include_demand=True)
                         ["demand_aware"](env.observation()))

    def test_demand_fractional_marginal_and_terminal_arrival(self):
        # Mean demand is 1.5 units; at day 3 a lead-1 order can only
        # serve day 4. The second unit's margin is 0.5*10 - 6 < 0.
        item = BudgetSKU("A", sku("A", unit_order=6, fixed_order=0).config,
                         Distribution(((1, 1), (2, 1))), Distribution(((1, 1),)))
        env = MultiSKUInventory((item,), daily_budget_cents=100,
                                episode_budget_cents=100, seed=1)
        policy = baseline_policies((item,), {"A": 8}, include_demand=True)["demand_aware"]
        for _ in range(2):
            env.step({"A": 0})
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 1})
        env.step(orders)
        self.assertEqual(policy(env.observation()), {"A": 0})

    def test_demand_dated_receipts_and_zero_demand(self):
        # The same five committed units have different value if they
        # arrive early versus after the horizon. Both leave a gap of 3.
        for due, expected in ((2, 1), (5, 3)):
            with self.subTest(due=due):
                item = BudgetSKU("A", sku("A", initial_receipts=(Receipt(due, 5),),
                                           unit_order=1, fixed_order=0).config,
                                 Distribution(((2, 1),)), Distribution(((1, 1),)))
                env = MultiSKUInventory((item,), daily_budget_cents=100,
                                        episode_budget_cents=100, seed=1)
                policy = baseline_policies((item,), {"A": 8}, include_demand=True)["demand_aware"]
                self.assertEqual(policy(env.observation()), {"A": expected})
        item = BudgetSKU("A", sku("A", unit_order=0, fixed_order=0).config,
                         Distribution(((0, 1),)), L)
        env = MultiSKUInventory((item,), daily_budget_cents=0, episode_budget_cents=0, seed=1)
        self.assertEqual(baseline_policies((item,), {"A": 8}, include_demand=True)
                         ["demand_aware"](env.observation()), {"A": 0})

    def test_demand_rescores_fixed_fee_and_free_orders(self):
        # A has highest value/cost and takes 6 cents. B's remaining
        # affordable single unit cannot cover its fixed fee; C is free.
        a = sku("A", shortage=30, unit_order=3, fixed_order=0)
        b = sku("B", shortage=3, unit_order=1, fixed_order=3)
        c = sku("C", unit_order=0, fixed_order=0)
        skus = (b, c, a)
        targets = {"A": 2, "B": 4, "C": 3}
        env = MultiSKUInventory(skus, daily_budget_cents=10, episode_budget_cents=10, seed=1)
        policy = baseline_policies(skus, targets, include_demand=True)["demand_aware"]
        self.assertEqual(policy(env.observation()), {"A": 2, "B": 0, "C": 3})
        self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 6)

    def test_demand_large_quantities_and_inventory_cap(self):
        config = sku("A", horizon=2, initial_stock=2, max_order=1_000_000,
                     unit_order=0, fixed_order=0).config
        item = BudgetSKU("A", config, Distribution(((1_000_000, 1),)),
                         Distribution(((1, 1),)))
        env = MultiSKUInventory((item,), daily_budget_cents=0, episode_budget_cents=0, seed=1)
        policy = baseline_policies((item,), {"A": 1_000_000}, include_demand=True)["demand_aware"]
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 999_998})
        self.assertEqual(env.step(orders).purchase_spend_cents, 0)

    def test_demand_single_sku_matches_exhaustive_fluid_oracle(self):
        # Independently replay each affordable quantity and lead outcome
        # rather than relying on the suffix-loss formula or binary search.
        rng = random.Random(20261230)
        for case in range(60):
            c = ScheduleConfig(horizon=5, initial_stock=rng.randrange(5),
                               max_order=8, holding=1, shortage=rng.randrange(1, 12),
                               unit_order=rng.randrange(6), fixed_order=rng.randrange(5),
                               initial_receipts=(Receipt(rng.randrange(1, 7), rng.randrange(1, 5)),))
            d = Distribution(((1, rng.randrange(1, 5)), (4, rng.randrange(1, 5))))
            l = Distribution(((1, rng.randrange(1, 5)), (3, rng.randrange(1, 5)), (5, 1)))
            item = BudgetSKU("A", c, d, l)
            target, budget = rng.randrange(12), rng.randrange(25)
            env = MultiSKUInventory((item,), daily_budget_cents=budget,
                                    episode_budget_cents=budget, seed=case)
            obs = env.observation()
            state = dict(obs.items)["A"]
            mean_demand = Fraction(sum(v*w for v, w in d.outcomes),
                                   sum(w for _, w in d.outcomes))

            def served(q, lead):
                stock, total = Fraction(state.on_hand), Fraction(0)
                for day in range(state.next_day, c.horizon + 1):
                    stock += sum(r.units for r in state.pending if r.due_day == day)
                    if day == state.next_day + lead:
                        stock += q
                    fill = min(stock, mean_demand)
                    total += fill
                    stock -= fill
                return total

            gap = min(c.max_order, max(0, target - state.on_hand
                                       - sum(r.units for r in state.pending)))
            best, best_net = 0, Fraction(0)
            for q in range(1, gap + 1):
                cost = c.fixed_order + q*c.unit_order
                if cost > budget:
                    continue
                gain = sum(w*(served(q, lead) - served(0, lead)) for lead, w in l.outcomes)
                net = gain*c.shortage/sum(w for _, w in l.outcomes) - cost
                if net > best_net:
                    best, best_net = q, net
            policy = baseline_policies((item,), {"A": target},
                                       include_demand=True)["demand_aware"]
            self.assertEqual(policy(obs), {"A": best}, case)

    def test_demand_report_preserves_earlier_modes_and_matches_seeds(self):
        data = json.loads(EXAMPLE.read_text())
        old = from_json(data, include_paced=True)
        report = from_json(data, include_demand=True)
        self.assertEqual(report["schema_version"], 4)
        self.assertEqual(tuple(report["policies"]), DEMAND_NAMES)
        self.assertEqual({k: report["policies"][k] for k in PACED_NAMES}, old["policies"])
        self.assertEqual(report, from_json(data, include_demand=True, include_paced=True,
                                           include_balanced=True))
        self.assertEqual(report, from_json({**data, "skus": list(reversed(data["skus"]))},
                                           include_demand=True))
        for row, ref in zip(report["policies"]["demand_aware"]["episodes"],
                            old["policies"]["no_order"]["episodes"]):
            self.assertEqual(row["seed"], ref["seed"])
            self.assertEqual({k: v["demand"] for k, v in row["per_sku"].items()},
                             {k: v["demand"] for k, v in ref["per_sku"].items()})
        skus = skus_from_json(data["skus"])
        policy = baseline_policies(skus, data["targets"], include_demand=True)["demand_aware"]
        for seed in range(10):
            env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=41, seed=seed)
            while not env.done:
                day = env.step(policy(env.observation()))
                self.assertLessEqual(day.purchase_spend_cents, 20)
                self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)
        for bad in (1, None, "yes"):
            with self.assertRaisesRegex(ValueError, "include_demand"):
                from_json(data, include_demand=bad)
        cmd = [sys.executable, "-m", "src.budget_policy_eval", "--input", str(EXAMPLE),
               "--include-demand"]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), report)

    def test_demand_work_limit_includes_projection_and_search(self):
        skus = tuple(sku(str(i), horizon=30) for i in range(6))
        targets = {item.sku_id: 5 for item in skus}
        with patch("src.budget_policy_eval.MultiSKUInventory",
                   side_effect=RuntimeError("simulation started")) as engine:
            with self.assertRaisesRegex(ValueError, "work budget"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(37)), include_demand=True)
            engine.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(25)), include_demand=True)

    def test_adaptive_switches_at_projected_episode_need(self):
        # Expected demand is 3 per day, four days, two SKUs at 2 cents.
        # Daily funds are the same; only remaining episode funds change.
        skus = (sku("A", unit_order=2, fixed_order=0),
                sku("B", unit_order=2, fixed_order=0, shortage=30))
        targets = {"A": 5, "B": 5}
        policies = baseline_policies(skus, targets, include_adaptive=True)
        self.assertEqual(tuple(policies), ADAPTIVE_NAMES)
        for episode_budget, expected in ((47, {"A": 2, "B": 3}),
                                         (48, {"A": 0, "B": 5})):
            env = MultiSKUInventory(skus, daily_budget_cents=10,
                                    episode_budget_cents=episode_budget, seed=1)
            obs = env.observation()
            self.assertEqual(policies["budget_adaptive"](obs), expected)
            self.assertEqual(policies["budget_adaptive"](obs),
                             baseline_policies(tuple(reversed(skus)), targets,
                                               include_adaptive=True)["budget_adaptive"](obs))
            self.assertEqual(env.step(expected).purchase_spend_cents, 10)

    def test_adaptive_pressure_accounts_for_receipts_and_fee(self):
        # A timely receipt saves 8 cents of need; a post-horizon receipt
        # saves nothing. Each SKU still needs a positive order and fee.
        b = sku("B", unit_order=2, fixed_order=1, shortage=30)
        targets = {"A": 9, "B": 5}
        # Timely receipt: 40 cents variable cost plus two 1-cent fees.
        # The 41-cent case would incorrectly choose demand-aware if the
        # pressure proxy omitted either fixed fee.
        for day, budget, mode in ((2, 42, "demand_aware"),
                                  (2, 41, "balanced_coverage"),
                                  (5, 42, "balanced_coverage")):
            with self.subTest(day=day, budget=budget, mode=mode):
                a = sku("A", unit_order=2, fixed_order=1, initial_receipts=(Receipt(day, 4),))
                skus = (a, b)
                policies = baseline_policies(skus, targets, include_adaptive=True)
                env = MultiSKUInventory(skus, daily_budget_cents=11, episode_budget_cents=budget, seed=1)
                obs = env.observation()
                self.assertNotEqual(policies["demand_aware"](obs), policies["balanced_coverage"](obs))
                self.assertEqual(policies["budget_adaptive"](obs), policies[mode](obs))

    def test_adaptive_scarcity_skips_zero_demand_and_too_late(self):
        a = BudgetSKU("A", sku("A", unit_order=1, fixed_order=0).config,
                      Distribution(((0, 1),)), L)
        b = BudgetSKU("B", sku("B", unit_order=1, fixed_order=0).config,
                      D, Distribution(((4, 1),)))
        c = sku("C", unit_order=1, fixed_order=0)
        skus = (a, b, c)
        env = MultiSKUInventory(skus, daily_budget_cents=3, episode_budget_cents=3, seed=1)
        policy = baseline_policies(skus, {"A": 5, "B": 5, "C": 5},
                                   include_adaptive=True)["budget_adaptive"]
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 0, "C": 3})
        env.step(policy(env.observation()))
        while not env.done:
            self.assertEqual(policy(env.observation()), {"A": 0, "B": 0, "C": 0})
            env.step(policy(env.observation()))

    def test_adaptive_direct_work_guard_before_engine_construction(self):
        # Use the archived reference configuration only to test preflight;
        # patch construction to ensure no evaluation of any seed occurs.
        frozen = json.loads((EXAMPLE.parent / "budget-service-robustness.json").read_text())
        profile = frozen["profiles"]["reference"]
        data = {**profile, "seeds": list(range(40))}
        with patch("src.budget_policy_eval.MultiSKUInventory",
                   side_effect=RuntimeError("simulation started")) as engine:
            with self.assertRaisesRegex(ValueError, "comparison exceeds simulation-work budget"):
                from_json(data, include_adaptive=True)
            engine.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                from_json(data, include_service=True)
            engine.assert_called_once()
            engine.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                from_json({**data, "seeds": data["seeds"][:39]}, include_adaptive=True)
            engine.assert_called_once()

    def test_adaptive_opt_in_report_compatibility_and_caps(self):
        data = json.loads(EXAMPLE.read_text())
        previous = from_json(data, include_service=True)
        report = from_json(data, include_adaptive=True)
        self.assertEqual(report["schema_version"], 6)
        self.assertEqual(tuple(report["policies"]), ADAPTIVE_NAMES)
        self.assertEqual({k: report["policies"][k] for k in SERVICE_NAMES}, previous["policies"])
        self.assertEqual(report, from_json(data, include_service=True, include_adaptive=True))
        self.assertEqual(report, json.loads(subprocess.check_output(
            [sys.executable, "-m", "src.budget_policy_eval", "--input", str(EXAMPLE),
             "--include-adaptive"], text=True)))
        for bad in (1, None, "yes"):
            with self.assertRaisesRegex(ValueError, "include_adaptive"):
                from_json(data, include_adaptive=bad)
        skus = skus_from_json(data["skus"])
        policy = baseline_policies(skus, data["targets"], include_adaptive=True)["budget_adaptive"]
        for budget in (0, 21, 400):
            for seed in range(5):
                env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=budget, seed=seed)
                while not env.done:
                    day = env.step(policy(env.observation()))
                    self.assertLessEqual(day.purchase_spend_cents, 20)
                    self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)

    def test_service_reserves_and_shares_under_scarce_budget(self):
        a = sku("A", unit_order=2, fixed_order=0)
        b = sku("B", unit_order=2, fixed_order=0, shortage=30)
        targets = {"A": 5, "B": 5}
        policies = baseline_policies((b, a), targets, include_service=True)
        env = MultiSKUInventory((a, b), daily_budget_cents=10, episode_budget_cents=10, seed=1)
        obs = env.observation()
        self.assertEqual(policies["demand_aware"](obs), {"A": 0, "B": 5})
        service = policies["service_aware"](obs)
        self.assertEqual(service, {"A": 2, "B": 3})
        self.assertEqual(service, baseline_policies((a, b), targets, include_service=True)
                         ["service_aware"](obs))
        self.assertEqual(env.step(service).purchase_spend_cents, 10)

    def test_service_reservation_prioritizes_lowest_forecast_fill(self):
        a = sku("A", initial_stock=5, shortage=30, unit_order=2, fixed_order=0)
        b = sku("B", unit_order=2, fixed_order=0)
        skus = (a, b)
        targets = {"A": 8, "B": 8}
        policy = baseline_policies(skus, targets, include_service=True)["service_aware"]
        for seed in (1, 7):
            env = MultiSKUInventory(skus, daily_budget_cents=2, episode_budget_cents=2, seed=seed)
            self.assertEqual(policy(env.observation()), {"A": 0, "B": 1})

    def test_service_fee_minimum_and_no_double_charging(self):
        # A single unit is not worthwhile after a ten-cent fixed fee;
        # the two-unit batch is. Reserve it first at equal projected fill.
        a = sku("A", unit_order=1, fixed_order=10)
        b = sku("B", unit_order=1, fixed_order=0)
        skus = (a, b)
        policy = baseline_policies(skus, {"A": 5, "B": 5},
                                   include_service=True)["service_aware"]
        env = MultiSKUInventory(skus, daily_budget_cents=12, episode_budget_cents=12, seed=1)
        self.assertEqual(policy(env.observation()), {"A": 2, "B": 0})
        self.assertEqual(env.step(policy(env.observation())).purchase_spend_cents, 12)
        env = MultiSKUInventory(skus, daily_budget_cents=11, episode_budget_cents=11, seed=1)
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 5})

        skus = (sku("A", unit_order=2, fixed_order=3), sku("B", unit_order=2, fixed_order=3))
        policy = baseline_policies(skus, {"A": 5, "B": 5},
                                   include_service=True)["service_aware"]
        env = MultiSKUInventory(skus, daily_budget_cents=17, episode_budget_cents=17, seed=1)
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 2, "B": 3})
        self.assertEqual(env.step(orders).purchase_spend_cents, 16)
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 0})

    def test_service_uses_dated_receipts_and_residual_funds(self):
        # Equal inventory positions, but B's commitment arrives after
        # the horizon. The sole affordable unit should go to B.
        a = BudgetSKU("A", sku("A", initial_receipts=(Receipt(2, 5),),
                              unit_order=1, fixed_order=0).config,
                      Distribution(((2, 1),)), Distribution(((1, 1),)))
        b = BudgetSKU("B", sku("B", initial_receipts=(Receipt(5, 5),),
                              unit_order=1, fixed_order=0).config, a.demand, a.lead_time)
        env = MultiSKUInventory((a, b), daily_budget_cents=1, episode_budget_cents=1, seed=1)
        policy = baseline_policies((a, b), {"A": 8, "B": 8},
                                   include_service=True)["service_aware"]
        self.assertEqual(policy(env.observation()), {"A": 0, "B": 1})

        # After two minimum batches and sharing, B's next unit is
        # unaffordable, but the residual buys another A unit.
        skus = (sku("A", unit_order=3, fixed_order=0),
                sku("B", unit_order=5, fixed_order=0))
        env = MultiSKUInventory(skus, daily_budget_cents=15, episode_budget_cents=15, seed=1)
        policy = baseline_policies(skus, {"A": 5, "B": 5},
                                   include_service=True)["service_aware"]
        orders = policy(env.observation())
        self.assertEqual(orders, {"A": 3, "B": 1})
        self.assertEqual(env.step(orders).purchase_spend_cents, 14)

    def test_service_free_orders_zero_demand_late_arrivals_and_caps(self):
        a = sku("A", unit_order=0, fixed_order=0)
        b = sku("B", unit_order=0, fixed_order=1)
        c = BudgetSKU("C", a.config, Distribution(((0, 1),)), L)
        d = BudgetSKU("D", a.config, D, Distribution(((5, 1),)))
        e = sku("E", shortage=0, unit_order=0, fixed_order=0)
        f = sku("F", shortage=1, unit_order=10, fixed_order=0)
        skus = (a, b, c, d, e, f)
        policy = baseline_policies(skus, {item.sku_id: 5 for item in skus},
                                   include_service=True)["service_aware"]
        for budget in (0, 1):
            env = MultiSKUInventory(skus, daily_budget_cents=budget,
                                    episode_budget_cents=budget, seed=1)
            orders = policy(env.observation())
            self.assertEqual(orders, {"A": 5, "B": 5 if budget else 0,
                                      "C": 0, "D": 0, "E": 0, "F": 0})
            self.assertEqual(env.step(orders).purchase_spend_cents, budget)

        item = BudgetSKU("A", sku("A", horizon=2, initial_stock=2,
                                   max_order=1_000_000, unit_order=0, fixed_order=0).config,
                         Distribution(((1_000_000, 1),)), Distribution(((1, 1),)))
        env = MultiSKUInventory((item,), daily_budget_cents=0, episode_budget_cents=0, seed=1)
        self.assertEqual(baseline_policies((item,), {"A": 1_000_000}, include_service=True)
                         ["service_aware"](env.observation()), {"A": 999_998})

    def test_service_report_compatibility_budget_and_cli(self):
        data = json.loads(EXAMPLE.read_text())
        old = from_json(data, include_demand=True)
        report = from_json(data, include_service=True)
        self.assertEqual(report["schema_version"], 5)
        self.assertEqual(tuple(report["policies"]), SERVICE_NAMES)
        self.assertEqual({k: report["policies"][k] for k in DEMAND_NAMES}, old["policies"])
        self.assertEqual(report, from_json(data, include_balanced=True, include_paced=True,
                                           include_demand=True, include_service=True))
        self.assertEqual(report, from_json({**data, "skus": list(reversed(data["skus"]))},
                                           include_service=True))
        skus = skus_from_json(data["skus"])
        policy = baseline_policies(skus, data["targets"], include_service=True)["service_aware"]
        for seed in range(10):
            for daily, episode in ((0, 0), (5, 20), (20, 41)):
                env = MultiSKUInventory(skus, daily_budget_cents=daily,
                                        episode_budget_cents=episode, seed=seed)
                while not env.done:
                    day = env.step(policy(env.observation()))
                    self.assertLessEqual(day.purchase_spend_cents, daily)
                    self.assertGreaterEqual(day.remaining_episode_budget_cents, 0)
        for bad in (1, None, "yes"):
            with self.assertRaisesRegex(ValueError, "include_service"):
                from_json(data, include_service=bad)
        cmd = [sys.executable, "-m", "src.budget_policy_eval", "--input", str(EXAMPLE),
               "--include-service"]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True)), report)

    def test_service_work_limit_counts_separate_projection(self):
        skus = tuple(sku(str(i), horizon=30) for i in range(6))
        targets = {item.sku_id: 5 for item in skus}
        with patch("src.budget_policy_eval.MultiSKUInventory",
                   side_effect=RuntimeError("simulation started")) as engine:
            with self.assertRaisesRegex(ValueError, "work budget"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(25)), include_service=True)
            engine.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "simulation started"):
                compare_baselines(skus, targets, daily_budget_cents=20, episode_budget_cents=50,
                                  seeds=tuple(range(25)), include_demand=True)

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
