"""Run a bounded multi-seed training and held-out robustness study."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from statistics import mean, stdev

from .learned_stress import run_checkpoints
from .checkpoint_selection import MODES, validate_mode
from .multi_seed import benchmark
from .training_variants import REWARD_DIVISORS, observation_encoding, reward_divisor

# Fixed budgets avoid accidental unbounded cloud jobs.
PROFILES = {
    "smoke": (2, 128, 2, 3, 10),
    "preview": (2, 2_048, 20, 30, 100),
    "research": (5, 50_000, 100, 200, 1_000),
}
TRAIN_SEEDS = (11, 22, 33, 44, 55)
EVAL_START = 100_000
STRESS_START = 200_000
EVALUATION_SETS = {"original": (EVAL_START, STRESS_START), "fresh": (400_000, 500_000),
                   "checkpoint_test": (600_000, 700_000),
                   "normalization_test": (900_000, 1_000_000)}
VALIDATION_STARTS = {"checkpoint_test": 800_000, "normalization_test": 1_100_000}
SCENARIOS = ("nominal", "supplier_disruption", "demand_surge",
             "initial_stock_shortage", "combined_stress")
POLICIES = ("dqn", "ppo", "no_order", "nominal_target", "buffered_target")
METRICS = ("mean_cost_cents", "aggregate_fill_rate", "service_failure_probability",
           "worst_5pct_mean_cost_cents")


def summarize_stress(reports: dict[int, dict]) -> list[dict]:
    """Aggregate per-checkpoint metrics across training seeds, not pooled episodes."""
    if len(reports) < 2:
        raise ValueError("at least two training seed reports required")
    rows = []
    for scenario in SCENARIOS:
        for policy in POLICIES:
            for metric in METRICS:
                values = [report["scenarios"][scenario]["policies"][policy][metric]
                          for report in reports.values()]
                defined = [value for value in values if value is not None]
                heuristic = policy not in ("dqn", "ppo")
                # Fixed baselines are identical across checkpoints. Report one
                # baseline result, rather than pretending repetitions are independent.
                if heuristic:
                    if any(value != values[0] for value in values):
                        raise ValueError("matched baseline results differ across training seeds")
                    defined = defined[:1]
                rows.append({
                    "scenario": scenario, "policy": policy, "metric": metric,
                    "defined_runs": len(defined),
                    "mean": mean(defined) if defined else None,
                    "sample_std": stdev(defined) if len(defined) > 1 else None,
                })
    return rows


def run_study(output_dir: Path, profile: str = "preview", *,
              training_variant: str = "baseline", evaluation_set: str = "original",
              checkpoint_mode: str = "last") -> dict:
    if profile not in PROFILES:
        raise ValueError("unknown study profile")
    divisor = reward_divisor(training_variant)
    if evaluation_set not in EVALUATION_SETS:
        raise ValueError("unknown evaluation set")
    eval_start, stress_start = EVALUATION_SETS[evaluation_set]
    count, timesteps, eval_episodes, stress_episodes, bootstrap = PROFILES[profile]
    seeds = list(TRAIN_SEEDS[:count])
    diagnostic_interval = {"smoke": 64, "preview": 512, "research": 5_000}[profile]
    validate_mode(checkpoint_mode, diagnostic_interval)
    validation_start = VALIDATION_STARTS.get(evaluation_set, 300_000)
    validation_episodes = 2 if profile == "smoke" else 20
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=False)
    training = benchmark(root / "training", train_seeds=seeds,
                         diagnostic_interval=diagnostic_interval,
                         validation_start=validation_start, checkpoint_mode=checkpoint_mode,
                         validation_episodes=validation_episodes, training_variant=training_variant,
                         timesteps=timesteps, eval_start=eval_start, episodes=eval_episodes)
    stress_dir = root / "stress"
    stress_dir.mkdir()
    reports = {}
    for seed in seeds:
        report = run_checkpoints({a: root / "training" / a / str(seed) for a in ("dqn", "ppo")},
                                 episodes=stress_episodes, seed=stress_start,
                                 bootstrap_samples=bootstrap)
        reports[seed] = report
        (stress_dir / f"{seed}.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    rows = summarize_stress(reports)
    with (root / "stress-summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    study = {
        "schema_version": 1, "profile": profile, "train_seeds": seeds,
        "training_variant": training_variant, "reward_divisor": divisor,
        "observation_encoding": observation_encoding(training_variant),
        "evaluation_set": evaluation_set, "checkpoint_mode": checkpoint_mode,
        "requested_timesteps_per_model": timesteps,
        "training_eval_seed_start": eval_start, "training_eval_episodes": eval_episodes,
        "stress_seed_start": stress_start, "stress_episodes": stress_episodes,
        "bootstrap_samples": bootstrap,
        "validation_seed_start": validation_start,
        "validation_episodes": validation_episodes,
        "diagnostic_interval": diagnostic_interval,
        "training_summary": "training/summary.json",
        "stress_reports": [f"stress/{seed}.json" for seed in seeds],
        "stress_summary_csv": "stress-summary.csv",
        "stress_metrics": rows,
        "model_count": sum(len(a["runs"]) for a in training["algorithms"].values()),
        "scope": ("Synthetic fixed-config experiment; sample standard deviations describe "
                  "training-seed variability on common test scenarios, not confidence "
                  "intervals or production performance. Heuristic baselines are reported once."),
    }
    # Existence of study.json marks successful completion of all phases.
    (root / "study.json").write_text(json.dumps(study, indent=2, allow_nan=False) + "\n",
                                   encoding="utf-8")
    return study


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--profile", choices=PROFILES, default="preview")
    parser.add_argument("--training-variant", choices=REWARD_DIVISORS, default="baseline")
    parser.add_argument("--evaluation-set", choices=EVALUATION_SETS, default="original")
    parser.add_argument("--checkpoint-mode", choices=MODES, default="last")
    args = parser.parse_args()
    try:
        study = run_study(args.output_dir, args.profile, training_variant=args.training_variant,
                          evaluation_set=args.evaluation_set, checkpoint_mode=args.checkpoint_mode)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: value for key, value in study.items() if key != "stress_metrics"},
                     indent=2))


if __name__ == "__main__":
    main()
