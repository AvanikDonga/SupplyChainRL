"""Verify the compact, fixed historical experiment archive."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean, stdev
import unittest

from src.budget_rl import action_catalog, project_action
from src.multi_sku_inventory import MultiSKUInventory, skus_from_json

ROOT = Path(__file__).resolve().parents[1] / "docs/benchmarks/2026-12-28-budget"


class BudgetStudyArchiveTests(unittest.TestCase):
    def setUp(self):
        self.archive = json.loads((ROOT / "results.json").read_text())
        self.data = self.archive["input"]
        with (ROOT / "episodes.csv").open(newline="", encoding="utf-8") as file:
            self.rows = list(csv.DictReader(file))

    def test_provenance_and_exact_scenario(self):
        encoded = json.dumps(self.data, sort_keys=True, separators=(",", ":"), allow_nan=False)
        self.assertEqual(hashlib.sha256(encoded.encode()).hexdigest(), self.archive["input_sha256"])
        for file, key in (("episodes.csv", "episodes_csv_sha256"),
                          ("dependencies.txt", "dependencies_sha256")):
            self.assertEqual(hashlib.sha256((ROOT / file).read_bytes()).hexdigest(), self.archive[key])
        self.assertFalse(set(self.data["train_seeds"]) & set(self.data["eval_seeds"]))
        self.assertEqual(len(self.rows), 680)
        skus = skus_from_json(self.data["skus"])
        catalog = action_catalog(skus, self.data["actions"])
        state = MultiSKUInventory(skus, daily_budget_cents=self.data["daily_budget_cents"],
                                  episode_budget_cents=self.data["episode_budget_cents"],
                                  seed=self.data["train_seeds"][0]).observation()
        projected = [tuple(project_action(skus, state, request).values()) for request in catalog]
        self.assertEqual((len(catalog), sum(a == b for a, b in zip(catalog, projected)),
                          len(set(projected))), (27, 11, 17))

    def test_episode_metrics_reproduce_archived_aggregates(self):
        groups = {}
        for row in self.rows:
            key = row["profile"], row["policy"], row["agent_seed"]
            groups.setdefault(key, []).append(row)
            self.assertLessEqual(int(row["purchase_spend_cents"]), self.data["episode_budget_cents"])
            self.assertLessEqual(int(row["served"]), int(row["demand"]))
        expected = set()
        demands = {}

        def check(key, record, learned):
            expected.add(key)
            rows = groups[key]
            self.assertEqual([int(r["scenario_seed"]) for r in rows], self.data["eval_seeds"])
            for r in rows:
                seed, demand = int(r["scenario_seed"]), int(r["demand"])
                self.assertEqual(demands.setdefault(seed, demand), demand)
            self.assertAlmostEqual(mean(int(r["total_cost_cents"]) for r in rows), record["mean_cost_cents"])
            self.assertAlmostEqual(mean(int(r["purchase_spend_cents"]) for r in rows),
                                   record["mean_purchase_spend_cents"])
            self.assertAlmostEqual(sum(int(r["served"]) for r in rows) /
                                   sum(int(r["demand"]) for r in rows), record["unit_fill_rate"])
            if learned:
                self.assertTrue(all(0 <= int(r["projected_steps"]) <= 30 for r in rows))
                self.assertAlmostEqual(mean(int(r["projected_steps"]) for r in rows),
                                       record["mean_projected_steps"])

        for name, record in self.archive["baselines"].items():
            check(("shared", name, ""), record, False)
        for profile, details in self.archive["profiles"].items():
            total_steps = 0
            for algorithm, summary in details["algorithms"].items():
                self.assertEqual([r["agent_seed"] for r in summary["runs"]], details["agent_seeds"])
                for run in summary["runs"]:
                    check((profile, algorithm, str(run["agent_seed"])), run, True)
                    total_steps += run["actual_timesteps"]
                for field in ("mean_cost_cents", "mean_purchase_spend_cents",
                              "unit_fill_rate", "mean_projected_steps"):
                    values = [r[field] for r in summary["runs"]]
                    self.assertAlmostEqual(mean(values), summary[field]["mean"])
                    self.assertAlmostEqual(stdev(values), summary[field]["sample_std"])
            self.assertEqual(total_steps, details["actual_total_timesteps"])
        self.assertEqual(expected, set(groups))
