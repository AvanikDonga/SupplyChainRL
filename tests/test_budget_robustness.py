import copy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.budget_policy_eval import ADAPTIVE_NAMES, DEMAND_NAMES, SERVICE_NAMES, from_json
from src.budget_robustness import compare_protocol, validate_protocol

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "examples/budget-robustness.json"
EXAMPLE = ROOT / "examples/budget-policy-comparison.json"


def small_protocol():
    profile = json.loads(EXAMPLE.read_text())
    profile.pop("seeds")
    tight = {**copy.deepcopy(profile), "daily_budget_cents": 10,
             "episode_budget_cents": 20}
    return {"profiles": {"reference": profile, "tight": tight},
            "pools": {"validation": [101, 102], "test": [103, 104]}}


def moments(distribution):
    weights = sum(row["weight"] for row in distribution)
    mean = Fraction(sum(row["value"] * row["weight"] for row in distribution), weights)
    variance = sum(row["weight"] * (row["value"] - mean)**2
                   for row in distribution) / weights
    return mean, variance


class RobustnessTests(unittest.TestCase):
    def test_frozen_protocol_profiles_without_evaluation(self):
        data = json.loads(PROTOCOL.read_text())
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            validate_protocol(data)
            engine.assert_not_called()
        profiles = data["profiles"]
        self.assertEqual(set(profiles), {"reference", "higher_demand", "volatile_demand",
                                         "longer_lead", "tight_budget", "relaxed_budget",
                                         "combined_stress"})
        reference = profiles["reference"]
        old = json.loads((ROOT / "examples/budget-demand-validation.json").read_text())
        old.pop("seeds")
        self.assertEqual(reference, old)
        self.assertEqual(data["pools"]["validation"], list(range(7300000, 7300040)))
        self.assertEqual(data["pools"]["test"], list(range(7400000, 7400040)))
        expected = {"tight_budget": (4500, 84000), "relaxed_budget": (7500, 140000),
                    "combined_stress": (4500, 84000)}
        for name, profile in profiles.items():
            self.assertEqual(profile["targets"], reference["targets"])
            self.assertEqual((profile["daily_budget_cents"], profile["episode_budget_cents"]),
                             expected.get(name, (6000, 112000)))
            for sku, ref in zip(profile["skus"], reference["skus"]):
                self.assertEqual(sku["sku_id"], ref["sku_id"])
                self.assertEqual(sku["config"], ref["config"])
                # Freeze the entire discrete support and relative weights,
                # not just its moments: different tails can change results.
                support = {"A": (3, 6, 10), "B": (1, 4, 7), "C": (0, 2, 5)}
                if name in ("volatile_demand", "combined_stress"):
                    support = {"A": (0, 6, 13), "B": (0, 4, 8), "C": (0, 1, 7)}
                shift = 2 if name in ("higher_demand", "combined_stress") else 0
                self.assertEqual(sku["demand"],
                                 [{"value": v + shift, "weight": w}
                                  for v, w in zip(support[sku["sku_id"]], (1, 2, 1))])
                demand_mean, variance = moments(sku["demand"])
                ref_mean, ref_variance = moments(ref["demand"])
                self.assertEqual(demand_mean, ref_mean + (2 if name in
                                 ("higher_demand", "combined_stress") else 0))
                if name in ("volatile_demand", "combined_stress"):
                    self.assertGreater(variance, ref_variance)
                else:
                    self.assertEqual(variance, ref_variance)
                self.assertEqual(sku["lead_time"],
                                 [{"value": row["value"] + (2 if name in
                                   ("longer_lead", "combined_stress") else 0),
                                   "weight": row["weight"]} for row in ref["lead_time"]])

    def test_service_study_frozen_protocol_without_evaluation(self):
        archived = json.loads(PROTOCOL.read_text())
        service = json.loads((ROOT / "examples/budget-service-robustness.json").read_text())
        self.assertEqual(service["profiles"], archived["profiles"])
        self.assertEqual(service["pools"]["validation"], list(range(8300000, 8300040)))
        self.assertEqual(service["pools"]["test"], list(range(8400000, 8400040)))
        fresh = set(service["pools"]["validation"]) | set(service["pools"]["test"])
        self.assertFalse(fresh & (set(archived["pools"]["validation"]) |
                                  set(archived["pools"]["test"])))
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            validate_protocol(service, include_service=True)
            engine.assert_not_called()

    def test_adaptive_study_frozen_protocol_without_evaluation(self):
        root = ROOT / "examples"
        archived = json.loads((root / "budget-service-robustness.json").read_text())
        data = json.loads((root / "budget-adaptive-robustness.json").read_text())
        self.assertEqual(data["profiles"], archived["profiles"])
        self.assertEqual(data["pools"]["validation"], list(range(9300000, 9300039)))
        self.assertEqual(data["pools"]["test"], list(range(9400000, 9400039)))
        fresh = set(data["pools"]["validation"]) | set(data["pools"]["test"])
        for old in (archived, json.loads(PROTOCOL.read_text())):
            self.assertFalse(fresh & (set(old["pools"]["validation"]) | set(old["pools"]["test"])))
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            validate_protocol(data, include_adaptive=True)
            engine.assert_not_called()

    def test_comparison_matches_standalone_and_does_not_mutate(self):
        data = small_protocol()
        before = copy.deepcopy(data)
        result = compare_protocol(data, pool="validation")
        self.assertEqual(data, before)
        self.assertEqual(result, compare_protocol(data, pool="validation"))
        self.assertEqual(result["kind"], "budget_robustness_comparison")
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["seeds"], [101, 102])
        for name, profile in result["profiles"].items():
            self.assertEqual(profile["configuration"], data["profiles"][name])
            report = profile["comparison"]
            self.assertEqual(report, from_json({**data["profiles"][name], "seeds": [101, 102]},
                                               include_demand=True))
            self.assertEqual(tuple(report["policies"]), DEMAND_NAMES)
            ref = report["policies"]["no_order"]["episodes"]
            for policy in report["policies"].values():
                for row, base in zip(policy["episodes"], ref):
                    self.assertEqual(row["seed"], base["seed"])
                    self.assertEqual(row["demand"], base["demand"])
                    self.assertLessEqual(row["purchase_spend_cents"], report["episode_budget_cents"])
        self.assertEqual(compare_protocol(data, pool="test")["seeds"], [103, 104])
        result["profiles"]["reference"]["configuration"]["targets"]["A"] = 0
        self.assertEqual(data, before)

    def test_reject_invalid_protocols_before_simulation(self):
        data = small_protocol()
        cases = [
            {**data, "extra": True},
            {**data, "pools": {"validation": [1], "test": [1]}},
            {**data, "pools": {"validation": [1, 1], "test": [2]}},
            {**data, "pools": {"validation": [True], "test": [2]}},
            {**data, "pools": {"validation": list(range(41)), "test": [99]}},
            {**data, "pools": {"validation": [], "test": [2]}},
            {**data, "pools": {"validation": [1], "test": [2**53]}},
            {**data, "profiles": {}},
            {**data, "profiles": {str(i): data["profiles"]["reference"] for i in range(9)}},
            {**data, "profiles": {"bad name": data["profiles"]["reference"]}},
            {**data, "profiles": {**data["profiles"], "bad": {**data["profiles"]["reference"],
                                                             "daily_budget_cents": -1}}},
        ]
        mismatch = copy.deepcopy(data)
        for sku in mismatch["profiles"]["tight"]["skus"]:
            sku["config"]["horizon"] += 1
        cases.append(mismatch)
        mismatch = copy.deepcopy(data)
        mismatch["profiles"]["tight"]["skus"][0]["sku_id"] = "Z"
        mismatch["profiles"]["tight"]["targets"]["Z"] = mismatch["profiles"]["tight"]["targets"].pop("A")
        cases.append(mismatch)
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            for bad in cases:
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        compare_protocol(bad, pool="validation")
            with self.assertRaises(ValueError):
                compare_protocol(data, pool="unknown")
            engine.assert_not_called()

    def test_work_guard_checks_both_pools_before_simulation(self):
        data = small_protocol()
        data["pools"]["test"] = list(range(1000, 1040))
        for profile in data["profiles"].values():
            template = profile["skus"][0]
            profile["skus"] = []
            profile["targets"] = {}
            for i in range(6):
                sku = copy.deepcopy(template)
                sku["sku_id"] = str(i)
                sku["config"]["horizon"] = 30
                profile["skus"].append(sku)
                profile["targets"][str(i)] = 5
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            with self.assertRaisesRegex(ValueError, "reference/test exceeds simulation-work budget"):
                compare_protocol(data, pool="validation")
            engine.assert_not_called()

    def test_adaptive_robustness_compatibility_and_both_pool_work_guard(self):
        data = small_protocol()
        previous = compare_protocol(data, pool="validation", include_service=True)
        report = compare_protocol(data, pool="validation", include_adaptive=True)
        self.assertEqual(report["schema_version"], 3)
        for name, entry in report["profiles"].items():
            comparison = entry["comparison"]
            self.assertEqual(comparison["schema_version"], 6)
            self.assertEqual(tuple(comparison["policies"]), ADAPTIVE_NAMES)
            self.assertEqual({k: comparison["policies"][k] for k in SERVICE_NAMES},
                             previous["profiles"][name]["comparison"]["policies"])
        with self.assertRaisesRegex(ValueError, "include_adaptive"):
            validate_protocol(data, include_adaptive=1)
        # Use archived inputs for work preflight only; do not evaluate them.
        frozen = json.loads(PROTOCOL.read_text())
        frozen["pools"]["validation"] = frozen["pools"]["validation"][:39]
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            with self.assertRaisesRegex(ValueError, "reference/test exceeds simulation-work budget"):
                compare_protocol(frozen, pool="validation", include_adaptive=True)
            frozen["pools"]["test"] = frozen["pools"]["test"][:39]
            validate_protocol(frozen, include_adaptive=True)
            engine.assert_not_called()

    def test_service_robustness_opt_in_preserves_previous_format(self):
        data = small_protocol()
        original = compare_protocol(data, pool="validation")
        result = compare_protocol(data, pool="validation", include_service=True)
        self.assertEqual(original["schema_version"], 1)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["seeds"], original["seeds"])
        for name, profile in result["profiles"].items():
            report = profile["comparison"]
            self.assertEqual(report["schema_version"], 5)
            self.assertEqual(tuple(report["policies"]), SERVICE_NAMES)
            self.assertEqual({k: report["policies"][k] for k in DEMAND_NAMES},
                             original["profiles"][name]["comparison"]["policies"])
        with self.assertRaisesRegex(ValueError, "include_service"):
            validate_protocol(data, include_service=1)
        # Preflight only; the archived seed pools are already consumed.
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            validate_protocol(json.loads(PROTOCOL.read_text()), include_service=True)
            engine.assert_not_called()

    def test_service_robustness_preflights_both_pools(self):
        data = small_protocol()
        data["pools"]["test"] = list(range(1000, 1025))
        for profile in data["profiles"].values():
            template = profile["skus"][0]
            profile["skus"] = []
            profile["targets"] = {}
            for i in range(6):
                sku = copy.deepcopy(template)
                sku["sku_id"] = str(i)
                sku["config"]["horizon"] = 30
                profile["skus"].append(sku)
                profile["targets"][str(i)] = 5
        with patch("src.budget_policy_eval.MultiSKUInventory") as engine:
            validate_protocol(data)
            with self.assertRaisesRegex(ValueError, "reference/test exceeds simulation-work budget"):
                compare_protocol(data, pool="validation", include_service=True)
            engine.assert_not_called()

    def test_cli_validate_and_compare(self):
        cmd = [sys.executable, "-m", "src.budget_robustness", "--input"]
        self.assertEqual(json.loads(subprocess.check_output(
            [*cmd, str(PROTOCOL), "--validate-only"], text=True)),
            {"valid": True, "profile_count": 7, "pool_sizes": {"validation": 40, "test": 40}})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "protocol.json"
            data = small_protocol()
            path.write_text(json.dumps(data))
            self.assertEqual(json.loads(subprocess.check_output(
                [*cmd, str(path), "--pool", "validation"], text=True)),
                compare_protocol(data, pool="validation"))
            self.assertEqual(json.loads(subprocess.check_output(
                [*cmd, str(path), "--pool", "validation", "--include-service"], text=True)),
                compare_protocol(data, pool="validation", include_service=True))
            for raw in ("{", '{"profiles": {}, "profiles": {}, "pools": {}}', " " * 1_000_001):
                path.write_text(raw)
                r = subprocess.run([*cmd, str(path), "--validate-only"], capture_output=True, text=True)
                self.assertEqual(r.returncode, 2)
                self.assertFalse(r.stdout)
                self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
