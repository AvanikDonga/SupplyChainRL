"""Monte Carlo supplier stress tests and paired policy-risk comparisons."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import json
import math
from pathlib import Path
import subprocess
import random
from statistics import mean

from .inventory import Config, bounded
from .native_replay import replay_batch
from .policy_eval import compare, no_order, order_up_to


def nearest_rank(values: list[float], probability: float) -> float:
    if not values or not 0 < probability <= 1:
        raise ValueError("nonempty sample and probability in (0, 1] required")
    return sorted(values)[math.ceil(probability * len(values)) - 1]


def summarize_risk(episodes: list[dict], service_target: float) -> dict:
    """Report empirical tail cost and probability of missing a service target."""
    if not episodes or not 0 <= service_target <= 1:
        raise ValueError("nonempty episodes and service target in [0, 1] required")
    costs = sorted(e["cost_cents"] for e in episodes)
    # Average the worst ceil(5% * n) observations; not a fitted population CVaR.
    tail_count = max(1, math.ceil(len(costs) * 0.05))
    fill_rates = [e["served"] / e["demand"] for e in episodes if e["demand"] > 0]
    return {
        "mean_cost_cents": mean(costs),
        "p95_cost_cents": nearest_rank(costs, 0.95),
        "worst_5pct_mean_cost_cents": mean(costs[-tail_count:]),
        "tail_episode_count": tail_count,
        "aggregate_fill_rate": sum(e["served"] for e in episodes)
        / sum(e["demand"] for e in episodes) if fill_rates else None,
        "service_failure_probability": (
            sum(rate < service_target for rate in fill_rates) / len(fill_rates)
            if fill_rates else None
        ),
        "service_eligible_episodes": len(fill_rates),
        "total_lost_units": sum(e["lost"] for e in episodes),
    }


def paired_cost_delta(reference: list[dict], candidate: list[dict], *,
                      bootstrap_samples: int, seed: int) -> dict:
    """Candidate minus reference cost; resample complete matched episode pairs."""
    ref = {e["seed"]: e["cost_cents"] for e in reference}
    alt = {e["seed"]: e["cost_cents"] for e in candidate}
    if (not ref or len(ref) != len(reference) or len(alt) != len(candidate)
            or ref.keys() != alt.keys() or bootstrap_samples < 1):
        raise ValueError("unique matched episode seeds and positive resample count required")
    deltas = [alt[k] - ref[k] for k in sorted(ref)]
    rng = random.Random(seed)
    estimates = sorted(mean(rng.choices(deltas, k=len(deltas)))
                       for _ in range(bootstrap_samples))
    return {
        "mean_candidate_minus_reference_cents": mean(deltas),
        "bootstrap_95pct_interval_cents": [
            nearest_rank(estimates, 0.025), nearest_rank(estimates, 0.975)],
        "candidate_cheaper_fraction": sum(d < 0 for d in deltas) / len(deltas),
        "matched_episodes": len(deltas),
    }


def run_stress_test(*, episodes: int = 200, seed: int = 200_000,
                    service_target: float = 0.95,
                    bootstrap_samples: int = 1_000,
                    kernel: Path | None = None, workers: int = 1) -> dict:
    if (type(episodes) is not int or episodes < 2 or type(seed) is not int
            or seed < 0 or not 0 <= service_target <= 1
            or type(bootstrap_samples) is not int or bootstrap_samples < 1):
        raise ValueError("at least two episodes, nonnegative seed, valid service target "
                         "and positive bootstrap count required")
    bounded(workers, "workers", 1, 64)
    if kernel is None and workers != 1:
        raise ValueError("workers requires native kernel")
    nominal = Config()
    target = (nominal.max_demand * (nominal.lead_time + 2) + 1) // 2
    buffered_target = target + nominal.max_demand
    scenarios = {
        "nominal": nominal,
        "supplier_disruption": replace(nominal, supplier_fill_prob=0.4),
        "demand_surge": replace(nominal, max_demand=12),
        "combined_stress": replace(nominal, supplier_fill_prob=0.4, max_demand=12),
    }
    results = {}
    for name, config in scenarios.items():
        # Fixed targets across all scenarios: no tuning on realized stress outcomes.
        policies = {
            "no_order": no_order,
            "nominal_target": order_up_to(config, target),
            "buffered_target": order_up_to(config, buffered_target),
        }
        seeds = range(seed, seed + episodes)
        if kernel is None:
            evaluation = compare(config, policies, seeds)
            rows = {name: stats["episodes"] for name, stats in evaluation.items()}
        else:
            rows = {policy_name: replay_batch(kernel, config, policy_target, seeds, workers=workers)
                    for policy_name, policy_target in (("no_order", 0),
                        ("nominal_target", target), ("buffered_target", buffered_target))}
        results[name] = {
            "config": asdict(config),
            "policies": {name: summarize_risk(items, service_target)
                         for name, items in rows.items()},
            "buffered_vs_nominal": paired_cost_delta(
                rows["nominal_target"], rows["buffered_target"],
                bootstrap_samples=bootstrap_samples, seed=seed + episodes),
        }
    return {
        "scope": "synthetic stress scenarios; not calibrated probabilities or learned-policy results",
        "episodes_per_scenario_policy": episodes,
        "seed_start": seed,
        "service_target": service_target,
        "bootstrap_samples": bootstrap_samples,
        "backend": "python" if kernel is None else "rust_replay",
        "workers": workers,
        "policy_targets_units": {"nominal_target": target, "buffered_target": buffered_target},
        "scenarios": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=200)
    parser.add_argument("--seed", type=int, default=200_000)
    parser.add_argument("--service-target", type=float, default=0.95)
    parser.add_argument("--bootstrap-samples", type=int, default=1_000)
    parser.add_argument("--kernel", type=Path, help="optional native replay executable")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    try:
        result = run_stress_test(episodes=args.episodes, seed=args.seed,
                                 service_target=args.service_target,
                                 bootstrap_samples=args.bootstrap_samples,
                                 kernel=args.kernel, workers=args.workers)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
