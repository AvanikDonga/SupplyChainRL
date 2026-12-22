"""Bounded, service-constrained order-up-to target search on synthetic episodes."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import subprocess

from .inventory import Config, bounded
from .native_replay import MAX_PERIODS, replay_batch
from .policy_eval import evaluate_policy, order_up_to
from .risk_analysis import summarize_risk

MAX_CANDIDATES = 500
MAX_EPISODE_STEPS = 5_000_000


def pareto_frontier(candidates: list[dict]) -> list[dict]:
    """Return nondominated tuning candidates, minimizing cost and maximizing fill.

    Equal objective pairs remain distinct targets. Undefined fill cannot be
    compared. The input is the optimizer's bounded, validated candidate list.
    """
    eligible = [row for row in candidates
                if row["metrics"]["aggregate_fill_rate"] is not None]
    # Within a cost group, higher fill comes first; lower target breaks exact
    # objective ties for reproducible ordering without discarding target IDs.
    def sort_key(row: dict) -> tuple:
        return (row["metrics"]["mean_cost_cents"],
                -row["metrics"]["aggregate_fill_rate"], row["target_units"])

    frontier = []
    best_fill = -1.0
    best_cost = None
    for row in sorted(eligible, key=sort_key):
        metrics = row["metrics"]
        fill, cost = metrics["aggregate_fill_rate"], metrics["mean_cost_cents"]
        if fill > best_fill:
            frontier.append(row)
            best_fill, best_cost = fill, cost
        elif fill == best_fill and cost == best_cost:
            frontier.append(row)
    return frontier


def optimize_targets(
    config: Config, targets: list[int], *, service_target: float = 0.95,
    tuning_seed: int = 300_000, test_seed: int = 400_000,
    episodes: int = 100, kernel: str | Path | None = None, workers: int = 1,
) -> dict:
    """Select on tuning seeds only; report held-out performance without reselection."""
    bounded(episodes, "episodes", 2, 10_000)
    bounded(workers, "workers", 1, 64)
    if kernel is None and workers != 1:
        raise ValueError("workers requires native kernel")
    for name, value in (("tuning_seed", tuning_seed), ("test_seed", test_seed)):
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a nonnegative integer")
    if abs(tuning_seed - test_seed) < episodes:
        raise ValueError("tuning and test seed ranges must not overlap")
    # The interval comparison rejects NaN and infinities without converting
    # arbitrary-sized Python integers to floating point.
    if type(service_target) not in (int, float) or not 0 <= service_target <= 1:
        raise ValueError("service_target must be finite and in [0, 1]")
    if not 1 <= len(targets) <= MAX_CANDIDATES:
        raise ValueError(f"provide 1 to {MAX_CANDIDATES} candidates")
    for target in targets:
        bounded(target, "target")
    if len(set(targets)) != len(targets):
        raise ValueError("candidate targets must be unique")
    if (len(targets) + 1) * episodes * config.horizon > MAX_EPISODE_STEPS:
        raise ValueError("search exceeds the episode-step budget; reduce candidates or episodes")
    # Pipeline copying/summing scales with lead time, so also bound that work.
    if (len(targets) + 1) * episodes * config.horizon * config.lead_time > MAX_EPISODE_STEPS:
        raise ValueError("search exceeds the pipeline-work budget; reduce candidates or episodes")

    def assess(target: int, start: int) -> dict:
        if kernel is None:
            rows = evaluate_policy(config, order_up_to(config, target),
                                   range(start, start + episodes))["episodes"]
        else:
            # Keep each native invocation within its protocol period limit;
            # summarize the combined individual episodes, not batch averages.
            batch_size = MAX_PERIODS // config.horizon
            rows = []
            for offset in range(start, start + episodes, batch_size):
                rows.extend(replay_batch(kernel, config, target,
                            range(offset, min(offset + batch_size, start + episodes)),
                            workers=workers))
        metrics = summarize_risk(rows, service_target)
        fill = metrics["aggregate_fill_rate"]
        return {"target_units": target, "metrics": metrics,
                "meets_aggregate_fill_target": fill is not None and fill >= service_target}

    candidates = [assess(target, tuning_seed) for target in sorted(targets)]
    feasible = [row for row in candidates if row["meets_aggregate_fill_target"]]
    selected = min(feasible, key=lambda row: (row["metrics"]["mean_cost_cents"],
                                               row["target_units"])) if feasible else None
    return {
        "scope": "synthetic order-up-to grid search; not calibrated or a production recommendation",
        "config": asdict(config),
        "backend": "python" if kernel is None else "rust_replay",
        "workers": workers,
        "service_target": service_target,
        "episodes_per_evaluation": episodes,
        "tuning_seed_start": tuning_seed,
        "test_seed_start": test_seed,
        "selection_rule": "minimum tuning mean cost subject to aggregate fill target; ties use lower target",
        "candidates": candidates,
        "pareto_frontier_tuning": pareto_frontier(candidates),
        "selected_tuning": selected,
        "held_out": assess(selected["target_units"], test_seed) if selected is not None else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-min", type=int, default=0)
    parser.add_argument("--target-max", type=int, default=50)
    parser.add_argument("--target-step", type=int, default=2)
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--tuning-seed", type=int, default=300_000)
    parser.add_argument("--test-seed", type=int, default=400_000)
    parser.add_argument("--service-target", type=float, default=0.95)
    parser.add_argument("--kernel", type=Path, help="optional native replay executable")
    parser.add_argument("--workers", type=int, default=1)
    defaults = Config()
    for name, value in asdict(defaults).items():
        parser.add_argument("--" + name.replace("_", "-"), type=type(value), default=value)
    args = parser.parse_args()
    try:
        bounded(args.target_min, "target_min")
        bounded(args.target_max, "target_max")
        bounded(args.target_step, "target_step", 1)
        if args.target_max < args.target_min:
            raise ValueError("target_max must be at least target_min")
        grid = range(args.target_min, args.target_max + 1, args.target_step)
        if len(grid) > MAX_CANDIDATES:
            raise ValueError(f"provide no more than {MAX_CANDIDATES} candidates")
        config = Config(**{name: getattr(args, name) for name in asdict(defaults)})
        report = optimize_targets(config, list(grid), service_target=args.service_target,
                                  tuning_seed=args.tuning_seed, test_seed=args.test_seed,
                                  episodes=args.episodes, kernel=args.kernel, workers=args.workers)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
