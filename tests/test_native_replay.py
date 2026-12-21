import os
from pathlib import Path
import subprocess
import unittest

from src.inventory import Config, Inventory
from src.native_replay import replay_batch, scenario_trace
from src.policy_eval import evaluate_policy, order_up_to
from src.risk_analysis import run_stress_test


class NativeReplayTests(unittest.TestCase):
    def kernel(self):
        path = os.environ.get("INVENTORY_KERNEL")
        if not path:
            if os.environ.get("REQUIRE_INTEGRATIONS") == "1":
                self.fail("INVENTORY_KERNEL missing in required integration run")
            self.skipTest("Rust executable unavailable")
        return Path(path)

    def test_trace_matches_reference_demand(self):
        config = Config(supplier_fill_prob=0.4, max_demand=12)
        trace = scenario_trace(config, 123)
        env = Inventory(config, 123)
        for flag, demand in trace:
            due = env.pipeline[0]
            _, _, _, info = env.step(5)
            self.assertEqual(info["demand"], demand)
            self.assertEqual(info["received"], due if flag else due // 2)

    def test_replay_input_validation_before_native_call(self):
        path = Path("not-a-real-executable")
        for seeds in ([], [1, 1], [True]):
            with self.assertRaises(ValueError):
                replay_batch(path, Config(), 16, seeds)
        with self.assertRaises(ValueError):
            replay_batch(path, Config(), 16, [1], workers=0)
        with self.assertRaises(ValueError):
            run_stress_test(workers=2)

    def test_native_episode_parity_with_multiple_workers(self):
        path = self.kernel()
        seeds = [23, 1, 88, 91, 100, 0, 5]
        for config in (Config(), Config(supplier_fill_prob=0, max_demand=0),
                       Config(supplier_fill_prob=1, lead_time=1),
                       Config(supplier_fill_prob=0.4, max_demand=12)):
            for target in (0, 16, 24):
                expected = evaluate_policy(config, order_up_to(config, target), seeds)["episodes"]
                for workers in (1, 4, 64):
                    self.assertEqual(replay_batch(path, config, target, seeds, workers=workers),
                                     expected)

    def test_complete_risk_report_native_matches_python(self):
        path = self.kernel()
        kwargs = dict(episodes=20, seed=1234, bootstrap_samples=50)
        reference = run_stress_test(**kwargs)
        native = run_stress_test(**kwargs, kernel=path, workers=4)
        self.assertEqual(native["backend"], "rust_replay")
        self.assertEqual(native["workers"], 4)
        self.assertEqual(native["scenarios"], reference["scenarios"])

    def test_native_protocol_rejects_bad_flags(self):
        path = self.kernel()
        result = subprocess.run([str(path.resolve()), "--replay", "2"],
                                input="0 5 3 1 2 10 1 0 5 1 2 3\n",
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
