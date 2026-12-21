"""Benchmark independent DQN/PPO training runs on shared evaluation scenarios."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from statistics import mean, stdev

from .inventory import Config
from .checkpoint_selection import MODES, validate_mode
from .train_rl import train_and_evaluate
from .training_diagnostics import validation_seeds
from .training_variants import REWARD_DIVISORS, observation_encoding, reward_divisor

ALGORITHMS = ("dqn", "ppo")


def _stats(values: list[float]) -> dict:
    return {"mean": mean(values), "sample_std": stdev(values) if len(values) > 1 else None}


def benchmark(output_dir: Path, *, train_seeds: list[int],
              algorithms: tuple[str, ...] = ALGORITHMS, timesteps: int = 10_000,
              eval_start: int = 100_000, episodes: int = 20,
              config: Config = Config(), diagnostic_interval: int = 0,
              validation_start: int = 300_000, validation_episodes: int = 20,
              training_variant: str = "baseline", checkpoint_mode: str = "last") -> dict:
    """Summarize variability across training runs, conditional on shared test seeds."""
    train_seeds = list(train_seeds)
    algorithms = tuple(algorithms)
    if (len(train_seeds) < 2 or any(type(s) is not int or not 0 <= s < 2**32
                                    for s in train_seeds)
            or len(set(train_seeds)) != len(train_seeds)):
        raise ValueError("at least two distinct unsigned 32-bit training seeds required")
    if (not algorithms or any(a not in ALGORITHMS for a in algorithms)
            or len(set(algorithms)) != len(algorithms)):
        raise ValueError("choose distinct supported algorithms")
    if (type(timesteps) is not int or timesteps < 128
            or type(episodes) is not int or episodes < 1
            or type(eval_start) is not int or eval_start < 0
            or eval_start + episodes > 2**32):
        raise ValueError("invalid training or evaluation settings")
    if any(eval_start <= s < eval_start + episodes for s in train_seeds):
        raise ValueError("training and evaluation seeds must be disjoint")

    divisor = reward_divisor(training_variant)
    validate_mode(checkpoint_mode, diagnostic_interval)
    validation = validation_seeds(train_seeds=train_seeds, eval_start=eval_start,
                                  episodes=episodes, validation_start=validation_start,
                                  validation_episodes=validation_episodes,
                                  diagnostic_interval=diagnostic_interval)
    diagnostic_kwargs = (dict(diagnostic_interval=diagnostic_interval,
                              validation_start=validation_start,
                              validation_episodes=validation_episodes)
                         if validation else {})

    if training_variant != "baseline":
        diagnostic_kwargs["training_variant"] = training_variant

    if checkpoint_mode != "last":
        diagnostic_kwargs["checkpoint_mode"] = checkpoint_mode

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    eval_seeds = list(range(eval_start, eval_start + episodes))
    summaries = {}
    for algorithm in algorithms:
        rows = []
        for seed in train_seeds:
            relative_path = Path(algorithm) / str(seed)
            result = train_and_evaluate(
                algorithm, output_dir / relative_path, seed=seed,
                timesteps=timesteps, eval_start=eval_start, episodes=episodes, config=config, **diagnostic_kwargs)
            learned = result["evaluation"][algorithm]
            reference = result["evaluation"]["order_up_to"]
            rows.append({
                "train_seed": seed,
                "report": (relative_path / "results.json").as_posix(),
                "actual_timesteps": result["actual_timesteps"],
                "checkpoint_timesteps": result.get("checkpoint_selection", {}).get(
                    "checkpoint_timesteps", result["actual_timesteps"]),
                "mean_cost_cents": learned["mean_cost_cents"],
                "unit_fill_rate": learned["unit_fill_rate"],
                "cost_delta_vs_order_up_to_cents":
                    learned["mean_cost_cents"] - reference["mean_cost_cents"],
                "order_up_to_mean_cost_cents": reference["mean_cost_cents"],
            })
        fill_rates = [r["unit_fill_rate"] for r in rows if r["unit_fill_rate"] is not None]
        summaries[algorithm] = {
            "runs": rows,
            "mean_cost_cents": _stats([r["mean_cost_cents"] for r in rows]),
            "cost_delta_vs_order_up_to_cents": _stats(
                [r["cost_delta_vs_order_up_to_cents"] for r in rows]),
            "unit_fill_rate": {
                **(_stats(fill_rates) if fill_rates else {"mean": None, "sample_std": None}),
                "defined_runs": len(fill_rates),
            },
        }
    report = {
        "schema_version": 1,
        "training_variant": training_variant, "reward_divisor": divisor,
        "observation_encoding": observation_encoding(training_variant),
        "checkpoint_mode": checkpoint_mode,
        "train_seeds": train_seeds,
        "eval_seeds": eval_seeds,
        "requested_timesteps": timesteps,
        "config": asdict(config),
        "algorithms": summaries,
        "scope": ("Synthetic simulator; standard deviations describe training-seed "
                  "variability on a fixed evaluation set, not confidence intervals "
                  "or evidence of real-world performance."),
    }
    if validation:
        report["validation_seeds"] = validation
        report["diagnostic_interval"] = diagnostic_interval
    (output_dir / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--train-seeds", nargs="+", type=int, default=[11, 22, 33, 44, 55])
    parser.add_argument("--algorithms", nargs="+", choices=ALGORITHMS, default=ALGORITHMS)
    parser.add_argument("--timesteps", type=int, default=10_000)
    parser.add_argument("--eval-start", type=int, default=100_000)
    parser.add_argument("--episodes", type=int, default=20)
    parser.add_argument("--diagnostic-interval", type=int, default=0)
    parser.add_argument("--validation-start", type=int, default=300_000)
    parser.add_argument("--validation-episodes", type=int, default=20)
    parser.add_argument("--training-variant", choices=REWARD_DIVISORS, default="baseline")
    parser.add_argument("--checkpoint-mode", choices=MODES, default="last")
    args = parser.parse_args()
    try:
        report = benchmark(**vars(args))
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
