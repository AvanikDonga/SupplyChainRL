import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.checkpoint_selection import CheckpointSelector, selection_key
from src.multi_seed import benchmark
from src.research_study import run_study
from src.learned_stress import evaluate_stress
from src.inventory import Config


def point(step, cost, fill):
    return {"timesteps": step, "mean_episode_cost_cents": cost, "unit_fill_rate": fill}


class CheckpointTests(unittest.TestCase):
    def test_feasibility_then_cost_then_time(self):
        selector = CheckpointSelector()
        self.assertTrue(selector.consider(point(100, 10, .9)))
        self.assertTrue(selector.consider(point(200, 100, .95)))
        self.assertFalse(selector.consider(point(300, 120, .99)))
        self.assertTrue(selector.consider(point(400, 90, .96)))
        self.assertFalse(selector.consider(point(500, 90, 1.0)))
        self.assertEqual(selector.best["timesteps"], 400)
        self.assertEqual(selector.candidates, 5)

    def test_infeasible_and_no_demand(self):
        self.assertLess(selection_key(point(2, 100, .8)), selection_key(point(1, 1, .7)))
        self.assertLess(selection_key(point(1, 7, None)), selection_key(point(2, 8, None)))
        with self.assertRaises(ValueError):
            selection_key(point(0, 5, .99))

    def test_selection_requires_validation(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "runs"
            with self.assertRaises(ValueError):
                benchmark(path, train_seeds=[1, 2], checkpoint_mode="validation_best")
            self.assertFalse(path.exists())

    def test_fresh_study_orchestration(self):
        def train(path, **kwargs):
            self.assertEqual(kwargs["checkpoint_mode"], "validation_best")
            self.assertEqual(kwargs["validation_start"], 800_000)
            self.assertEqual(kwargs["eval_start"], 600_000)
            return {"algorithms": {a: {"runs": [11, 22]} for a in ("dqn", "ppo")}}

        def stress(paths, **kwargs):
            self.assertEqual(kwargs["seed"], 700_000)
            return evaluate_stress(Config(), {"dqn": lambda _: 0, "ppo": lambda _: 1}, **kwargs)

        with TemporaryDirectory() as temp, \
             patch("src.research_study.benchmark", side_effect=train), \
             patch("src.research_study.run_checkpoints", side_effect=stress):
            result = run_study(Path(temp) / "runs", "smoke", evaluation_set="checkpoint_test",
                               checkpoint_mode="validation_best")
        self.assertEqual(result["checkpoint_mode"], "validation_best")
        self.assertEqual(result["validation_seed_start"], 800_000)
        self.assertEqual(result["stress_seed_start"], 700_000)
