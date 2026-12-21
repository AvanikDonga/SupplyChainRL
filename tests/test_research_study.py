import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.research_study import run_study, summarize_stress
from src.learned_stress import evaluate_stress
from src.inventory import Config


class ResearchStudyTests(unittest.TestCase):
    def test_aggregation(self):
        # Test doubles produce deterministic policies, not actual learned models.
        reports = {seed: evaluate_stress(Config(), {"dqn": lambda _: 0, "ppo": lambda _: 1},
                                        episodes=3, bootstrap_samples=10)
                   for seed in (11, 22)}
        rows = summarize_stress(reports)
        self.assertEqual(len(rows), 100)
        learned = [r for r in rows if r["policy"] == "dqn"]
        self.assertTrue(all(r["defined_runs"] == 2 and r["sample_std"] == 0 for r in learned))
        baseline = [r for r in rows if r["policy"] == "nominal_target"]
        self.assertTrue(all(r["defined_runs"] == 1 and r["sample_std"] is None for r in baseline))
        reports[22]["scenarios"]["nominal"]["policies"]["nominal_target"]["mean_cost_cents"] += 1
        with self.assertRaises(ValueError):
            summarize_stress(reports)

    def test_orchestration(self):
        def train(path, **kwargs):
            path.mkdir()
            self.assertEqual(kwargs["train_seeds"], [11, 22])
            self.assertEqual(kwargs["eval_start"], 100_000)
            return {"algorithms": {a: {"runs": [11, 22]} for a in ("dqn", "ppo")}}

        def stress(paths, **kwargs):
            self.assertEqual(kwargs["seed"], 200_000)
            self.assertEqual(paths["dqn"].name, paths["ppo"].name)
            return evaluate_stress(Config(), {"dqn": lambda _: 0, "ppo": lambda _: 1}, **kwargs)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "study"
            with patch("src.research_study.benchmark", side_effect=train), \
                 patch("src.research_study.run_checkpoints", side_effect=stress) as mock:
                result = run_study(path, "smoke")
                self.assertEqual(mock.call_count, 2)
                with self.assertRaises(FileExistsError):
                    run_study(path, "smoke")
            self.assertEqual(result["model_count"], 4)
            self.assertEqual(json.loads((path / "study.json").read_text()), result)
            self.assertTrue(all((path / name).is_file() for name in result["stress_reports"]))
            with (path / "stress-summary.csv").open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 100)

    def test_unknown_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "study"
            with self.assertRaises(ValueError):
                run_study(path, "invalid")
            self.assertFalse(path.exists())
