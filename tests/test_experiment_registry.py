from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.experiment_registry import list_runs, load_report, policy_metrics, save_report
from src.inventory import Config
from src.policy_eval import baseline_policies, compare, no_order
from src.risk_analysis import run_stress_test


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "experiments.sqlite3"
        self.report = run_stress_test(episodes=8, bootstrap_samples=10)

    def test_round_trip_and_query(self):
        run_id = save_report(self.path, self.report)
        self.assertEqual(load_report(self.path, run_id), self.report)
        rows = policy_metrics(self.path, run_id, scenario="combined_stress")
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["mean_cost_cents"] for r in rows],
                         sorted(r["mean_cost_cents"] for r in rows))
        for row in rows:
            expected = self.report["scenarios"]["combined_stress"]["policies"][row["policy"]]
            self.assertEqual(row["mean_cost_cents"], expected["mean_cost_cents"])
            self.assertEqual(row["unit_fill_rate"], expected["aggregate_fill_rate"])
            self.assertEqual(row["service_failure_probability"], expected["service_failure_probability"])
        self.assertEqual(len(policy_metrics(self.path, run_id)), 12)
        self.assertEqual(list_runs(self.path, kind="risk")[0]["run_id"], run_id)
        self.assertEqual(list_runs(self.path, kind="training"), [])

    def test_idempotent_concurrent_import(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = list(executor.map(lambda _: save_report(self.path, self.report), range(4)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(list_runs(self.path)), 1)
        self.assertEqual(len(policy_metrics(self.path, ids[0])), 12)

    def test_changed_report_creates_distinct_run(self):
        first = save_report(self.path, self.report)
        second = save_report(self.path, run_stress_test(episodes=8, seed=99, bootstrap_samples=10))
        self.assertNotEqual(first, second)
        self.assertEqual(len(list_runs(self.path, limit=1)), 1)
        self.assertEqual(len(list_runs(self.path)), 2)

    def test_training_report_contract_and_null_risk_metrics(self):
        # A schema fixture using actual reference-policy episode metrics, not a trained model.
        seeds = [100, 101]
        evaluation = compare(Config(), {**baseline_policies(Config()), "dqn": no_order}, seeds)
        fixture = {"algorithm": "dqn", "eval_seeds": seeds, "evaluation": evaluation}
        run_id = save_report(self.path, fixture)
        self.assertEqual(list_runs(self.path, kind="training")[0]["algorithm"], "dqn")
        self.assertEqual(load_report(self.path, run_id), fixture)
        for row in policy_metrics(self.path, run_id):
            self.assertIsNone(row["p95_cost_cents"])
            self.assertIsNone(row["service_failure_probability"])
        fixture["evaluation"]["dqn"]["unit_fill_rate"] = 1.1
        with self.assertRaises(ValueError):
            save_report(self.path, fixture)

    def test_bad_report_rejected_before_database_creation(self):
        malformed = copy.deepcopy(self.report)
        malformed["scenarios"]["nominal"]["policies"]["no_order"]["mean_cost_cents"] = float("nan")
        with self.assertRaises(ValueError):
            save_report(self.path, malformed)
        self.assertFalse(self.path.exists())

    def test_failed_metric_insert_rolls_back_entire_run(self):
        existing = save_report(self.path, self.report)
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TRIGGER reject_metrics BEFORE INSERT ON policy_metrics
                          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            save_report(self.path, run_stress_test(episodes=4, seed=88, bootstrap_samples=5))
        self.assertEqual([r["run_id"] for r in list_runs(self.path)], [existing])

    def test_unrelated_database_and_missing_read(self):
        with self.assertRaises(sqlite3.OperationalError):
            list_runs(self.path)
        self.assertFalse(self.path.exists())
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE unrelated (value INTEGER)")
        with self.assertRaises(ValueError):
            save_report(self.path, self.report)

    def test_parameterized_query_and_unknown_scenario(self):
        run_id = save_report(self.path, self.report)
        with self.assertRaises(ValueError):
            policy_metrics(self.path, run_id, scenario="' OR 1=1 --")
        with self.assertRaises(ValueError):
            load_report(self.path, "unknown")
        self.assertEqual(len(policy_metrics(self.path, run_id)), 12)


if __name__ == "__main__":
    unittest.main()
