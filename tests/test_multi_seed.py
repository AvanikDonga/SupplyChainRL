import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.multi_seed import benchmark


class MultiSeedTests(unittest.TestCase):
    def test_invalid_inputs_do_not_create_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "runs"
            for overrides in ({"train_seeds": [1]}, {"train_seeds": [1, 1]},
                              {"train_seeds": [-1, 2]}, {"train_seeds": [1, 100000]},
                              {"algorithms": ("dqn", "dqn")}, {"algorithms": ("x",)},
                              {"episodes": 0}, {"timesteps": 127},
                              {"eval_start": 2**32 - 1, "episodes": 2}):
                with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                    benchmark(path, **({"train_seeds": [1, 2]} | overrides))
                self.assertFalse(path.exists())

    def test_aggregation_and_shared_evaluation_inputs(self):
        # A test double checks orchestration and arithmetic, not learning quality.
        def train(algorithm, output_dir, *, seed, timesteps, eval_start, episodes, config):
            self.assertEqual((eval_start, episodes), (100, 3))
            cost = seed * 10 + (5 if algorithm == "ppo" else 0)
            return {"actual_timesteps": timesteps, "evaluation": {
                algorithm: {"mean_cost_cents": cost, "unit_fill_rate": None},
                "order_up_to": {"mean_cost_cents": 15}}}

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "runs"
            with patch("src.multi_seed.train_and_evaluate", side_effect=train) as stub:
                result = benchmark(path, train_seeds=[1, 2], timesteps=128,
                                   eval_start=100, episodes=3)
                self.assertEqual(stub.call_count, 4)
                with self.assertRaises(FileExistsError):
                    benchmark(path, train_seeds=[1, 2])
                self.assertEqual(stub.call_count, 4)
            self.assertEqual(result["eval_seeds"], [100, 101, 102])
            self.assertEqual(result["algorithms"]["dqn"]["mean_cost_cents"]["mean"], 15)
            self.assertAlmostEqual(result["algorithms"]["ppo"]["mean_cost_cents"]["sample_std"],
                                   50**0.5)
            self.assertEqual(result["algorithms"]["ppo"]["cost_delta_vs_order_up_to_cents"]["mean"], 5)
            self.assertEqual(result["algorithms"]["dqn"]["unit_fill_rate"]["defined_runs"], 0)
            self.assertEqual(json.loads((path / "summary.json").read_text()), result)
