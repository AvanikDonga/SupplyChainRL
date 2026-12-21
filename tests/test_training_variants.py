from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.training_variants import observation_encoder, observation_encoding, reward_divisor
from src.research_study import run_study
from src.learned_stress import evaluate_stress, _load_metadata
from src.multi_seed import benchmark
from src.inventory import Config
from dataclasses import asdict
import json


class VariantTests(unittest.TestCase):
    def test_variants_and_unknown_settings(self):
        self.assertEqual(reward_divisor("baseline"), 1)
        self.assertEqual(reward_divisor("scaled_reward"), 100)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "unused"
            for kwargs in ({"training_variant": "bad"}, {"evaluation_set": "bad"}):
                with self.assertRaises(ValueError):
                    run_study(path, "smoke", **kwargs)
                self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                benchmark(path, train_seeds=[1, 2], training_variant="bad")
            self.assertFalse(path.exists())

    def test_frozen_observation_encoding(self):
        config = Config()
        raw = (15, 156, 8, 5, 10)
        self.assertEqual(observation_encoder(config, "baseline")(raw), raw)
        self.assertEqual(observation_encoder(config, "scaled_reward")(raw), raw)
        self.assertEqual(observation_encoding("normalized_observation"), "bounds_v1")
        self.assertEqual(reward_divisor("normalized_observation"), 1)
        encode = observation_encoder(config, "normalized_observation")
        self.assertEqual(encode(raw), (0.5, 0.5, 1, 0.5, 1))
        self.assertEqual(encode((15, 156, 12, 5, 10))[2], 1.5)
        with self.assertRaises(ValueError):
            encode(raw[:-1])
        zero = observation_encoder(Config(max_demand=0), "normalized_observation")
        self.assertEqual(zero((0, 0, 0, 0, 0)), (0, 0, 0, 0, 0))

    def test_normalization_study_uses_fresh_disjoint_seeds(self):
        def train(path, **kwargs):
            self.assertEqual(kwargs["training_variant"], "normalized_observation")
            self.assertEqual(kwargs["eval_start"], 900_000)
            self.assertEqual(kwargs["validation_start"], 1_100_000)
            self.assertEqual(kwargs["checkpoint_mode"], "validation_best")
            return {"algorithms": {a: {"runs": [11, 22]} for a in ("dqn", "ppo")}}

        def stress(paths, **kwargs):
            self.assertEqual(kwargs["seed"], 1_000_000)
            return evaluate_stress(Config(), {"dqn": lambda _: 0, "ppo": lambda _: 1}, **kwargs)

        with tempfile.TemporaryDirectory() as temp:
            with patch("src.research_study.benchmark", side_effect=train), \
                 patch("src.research_study.run_checkpoints", side_effect=stress):
                result = run_study(Path(temp) / "study", "smoke",
                                   training_variant="normalized_observation",
                                   evaluation_set="normalization_test",
                                   checkpoint_mode="validation_best")
            self.assertEqual(result["observation_encoding"], "bounds_v1")

    def test_research_uses_requested_variant_and_fresh_seeds(self):
        def train(path, **kwargs):
            self.assertEqual(kwargs["training_variant"], "scaled_reward")
            self.assertEqual(kwargs["eval_start"], 400_000)
            return {"algorithms": {a: {"runs": [11, 22]} for a in ("dqn", "ppo")}}

        def stress(paths, **kwargs):
            self.assertEqual(kwargs["seed"], 500_000)
            return evaluate_stress(Config(), {"dqn": lambda _: 0, "ppo": lambda _: 1}, **kwargs)

        with tempfile.TemporaryDirectory() as temp:
            with patch("src.research_study.benchmark", side_effect=train), \
                 patch("src.research_study.run_checkpoints", side_effect=stress):
                result = run_study(Path(temp) / "study", "smoke",
                                   training_variant="scaled_reward", evaluation_set="fresh")
            self.assertEqual(result["reward_divisor"], 100)
            self.assertEqual(result["training_eval_seed_start"], 400_000)
            self.assertEqual(result["stress_seed_start"], 500_000)

    def test_checkpoint_provenance_and_validation_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            report = {"algorithm": "dqn", "train_seed": 11, "eval_seeds": [100],
                      "actual_timesteps": 128, "config": asdict(Config()),
                      "diagnostics": {"validation_seeds": [300]},
                      "training_variant": "scaled_reward", "reward_divisor": 100}
            (path / "results.json").write_text(json.dumps(report))
            _, meta = _load_metadata(path, "dqn", 500, 2)
            self.assertEqual(meta["reward_divisor"], 100)
            self.assertEqual(meta["observation_encoding"], "raw_v1")
            with self.assertRaises(ValueError):
                _load_metadata(path, "dqn", 299, 2)
            report["reward_divisor"] = 1
            (path / "results.json").write_text(json.dumps(report))
            with self.assertRaises(ValueError):
                _load_metadata(path, "dqn", 500, 2)

    def test_normalized_checkpoint_requires_explicit_encoding(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            report = {"algorithm": "dqn", "train_seed": 11, "eval_seeds": [100],
                      "actual_timesteps": 128, "config": asdict(Config()),
                      "training_variant": "normalized_observation", "reward_divisor": 1}
            for encoding in (None, "raw_v1", "unknown", "bounds_v1"):
                if encoding is not None:
                    report["observation_encoding"] = encoding
                (path / "results.json").write_text(json.dumps(report))
                if encoding == "bounds_v1":
                    _, meta = _load_metadata(path, "dqn", 500, 2)
                    self.assertEqual(meta["observation_encoding"], encoding)
                else:
                    with self.assertRaises(ValueError):
                        _load_metadata(path, "dqn", 500, 2)
