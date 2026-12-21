"""Train SB3 DQN/PPO, persist a checkpoint and evaluate against fixed baselines."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import platform
import time

from .inventory import Config
from .checkpoint_selection import CheckpointSelector, MODES, SERVICE_TARGET, validate_mode
from .policy_eval import baseline_policies, compare
from .training_diagnostics import diagnose_policy, validation_seeds
from .training_variants import REWARD_DIVISORS, observation_encoding, reward_divisor


def train_and_evaluate(algorithm: str, output_dir: Path, *,
                       seed: int = 42, timesteps: int = 10_000,
                       eval_start: int = 100_000, episodes: int = 20,
                       config: Config = Config(), diagnostic_interval: int = 0,
                       validation_start: int = 300_000,
                       validation_episodes: int = 20,
                       training_variant: str = "baseline", checkpoint_mode: str = "last") -> dict:
    if algorithm not in ("dqn", "ppo"):
        raise ValueError("algorithm must be dqn or ppo")
    if not 0 <= seed < 2**32 or timesteps < 128 or episodes < 1 or eval_start < 0:
        raise ValueError("invalid seed, minimum timesteps (128), or evaluation settings")
    seeds = list(range(eval_start, eval_start + episodes))
    if seed in seeds:
        raise ValueError("training seed must be distinct from evaluation seeds")

    divisor = reward_divisor(training_variant)
    validate_mode(checkpoint_mode, diagnostic_interval)
    validation = validation_seeds(train_seeds=[seed], eval_start=eval_start,
                                  episodes=episodes, validation_start=validation_start,
                                  validation_episodes=validation_episodes,
                                  diagnostic_interval=diagnostic_interval)

    import gymnasium
    import numpy as np
    import stable_baselines3 as sb3
    import torch
    from .gym_inventory import InventoryEnv

    # A run directory is immutable by default, preventing silent result replacement.
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    env = InventoryEnv(config, training_variant=training_variant)
    try:
        shared = dict(seed=seed, device="cpu", verbose=0,
                      policy_kwargs={"net_arch": [64, 64]})
        hyperparameters = (
            dict(buffer_size=10_000, learning_starts=64, batch_size=32,
                 train_freq=4, gradient_steps=1, target_update_interval=128)
            if algorithm == "dqn" else dict(n_steps=128, batch_size=32, n_epochs=4)
        )
        cls = sb3.DQN if algorithm == "dqn" else sb3.PPO
        model = cls("MlpPolicy", env, **shared, **hyperparameters)
        def learned(obs):
            action, _ = model.predict(env.encode(obs), deterministic=True)
            return int(action.item())

        curve = []
        selector = CheckpointSelector() if checkpoint_mode == "validation_best" else None
        candidate_path = output_dir / "candidate.zip"
        callback = None
        if validation:
            from stable_baselines3.common.callbacks import BaseCallback

            def record(step: int, phase: str) -> None:
                # Separate simulator instances; no reset or step on the training env.
                point = {"timesteps": step, "phase": phase,
                         **diagnose_policy(config, learned, validation)}
                curve.append(point)
                # Never select the untrained initialization.
                if selector is not None and step > 0 and selector.consider(point):
                    model.save(str(candidate_path))

            class ValidationCallback(BaseCallback):
                def _on_step(self) -> bool:
                    step = self.num_timesteps
                    if step % diagnostic_interval == 0 and step < timesteps:
                        record(step, "during_training")
                    return True

            record(0, "initial")
            callback = ValidationCallback()

        started = time.perf_counter()
        model.learn(total_timesteps=timesteps, callback=callback)
        elapsed = time.perf_counter() - started
        actual_timesteps = model.num_timesteps
        if validation:
            record(actual_timesteps, "final")
        selection = {"mode": checkpoint_mode, "checkpoint_timesteps": actual_timesteps,
                     "phase": "final"}
        if selector is not None:
            # Retain the final checkpoint locally; model.zip is the selected
            # checkpoint that all downstream evaluations must use.
            model.save(str(output_dir / "last_model.zip"))
            candidate_path.replace(output_dir / "model.zip")
            point = selector.best
            if point is None:
                raise RuntimeError("no trained validation checkpoint recorded")
            selection = {
                "mode": checkpoint_mode, "checkpoint_timesteps": point["timesteps"],
                "phase": point["phase"], "candidates": selector.candidates,
                "validation_service_target": SERVICE_TARGET,
                "validation_mean_cost_cents": point["mean_episode_cost_cents"],
                "validation_fill_rate": point["unit_fill_rate"],
            }
            model = cls.load(str(output_dir / "model.zip"), device="cpu")
            if model.num_timesteps != selection["checkpoint_timesteps"]:
                raise RuntimeError("selected checkpoint timestep mismatch")
        else:
            model.save(str(output_dir / "model"))

        policies = {**baseline_policies(config), algorithm: learned}
        result = {
            "algorithm": algorithm, "train_seed": seed, "eval_seeds": seeds,
            "requested_timesteps": timesteps, "actual_timesteps": actual_timesteps,
            "checkpoint_selection": selection,
            "train_seconds": elapsed, "config": asdict(config),
            "hyperparameters": hyperparameters, "device": "cpu",
            "training_variant": training_variant, "reward_divisor": divisor,
            "observation_encoding": observation_encoding(training_variant),
            "versions": {"python": platform.python_version(), "torch": str(torch.__version__),
                         "numpy": np.__version__, "gymnasium": gymnasium.__version__,
                         "stable_baselines3": sb3.__version__},
            "evaluation": compare(config, policies, seeds),
            "scope": "synthetic inventory simulator; not calibrated real-world performance",
        }
        if validation:
            result["diagnostics"] = {
                "validation_seeds": validation,
                "interval": diagnostic_interval,
                "curve": curve,
                "baselines": {name: diagnose_policy(config, policy, validation)
                              for name, policy in baseline_policies(config).items()},
                "scope": ("Validation used for checkpoint selection; final evaluation is separate."
                          if selector is not None else "Validation only; not used for model selection in this run."),
            }
        (output_dir / "results.json").write_text(json.dumps(result, indent=2,
                                                            allow_nan=False) + "\n", encoding="utf-8")
        return result
    finally:
        env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--algorithm", choices=("dqn", "ppo"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--timesteps", type=int, default=10_000)
    parser.add_argument("--eval-start", type=int, default=100_000)
    parser.add_argument("--episodes", type=int, default=20)
    parser.add_argument("--diagnostic-interval", type=int, default=0)
    parser.add_argument("--validation-start", type=int, default=300_000)
    parser.add_argument("--validation-episodes", type=int, default=20)
    parser.add_argument("--training-variant", choices=REWARD_DIVISORS, default="baseline")
    parser.add_argument("--checkpoint-mode", choices=MODES, default="last")
    a = parser.parse_args()
    try:
        result = train_and_evaluate(a.algorithm, a.output_dir, seed=a.seed,
                                    timesteps=a.timesteps, eval_start=a.eval_start,
                                    episodes=a.episodes, diagnostic_interval=a.diagnostic_interval,
                                    validation_start=a.validation_start,
                                    validation_episodes=a.validation_episodes,
                                    training_variant=a.training_variant, checkpoint_mode=a.checkpoint_mode)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))
    print(json.dumps({k: {m: v for m, v in stats.items() if m != "episodes"}
                      for k, stats in result["evaluation"].items()}, indent=2))


if __name__ == "__main__":
    main()
