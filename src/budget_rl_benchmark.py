"""Repeat budget-aware DQN/PPO training on a fixed held-out scenario set."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean, stdev

from .budget_policy_eval import NAMES
from .budget_rl import MAX_TIMESTEPS, train_and_evaluate
from .inventory import bounded
from .procurement import MAX_INPUT_BYTES, decode_procurement_json

ALGORITHMS = ("dqn", "ppo")
MAX_RUNS_PER_ALGORITHM = 5
MAX_TOTAL_STEPS = 500_000


def _stats(values):
    defined = [value for value in values if value is not None]
    return {"mean": mean(defined) if defined else None,
            "sample_std": stdev(defined) if len(defined) > 1 else None,
            "defined_runs": len(defined)}


def benchmark(data: object, output_dir: Path, *, agent_seeds: tuple[int, ...],
              timesteps: int = 1024) -> dict:
    """Train both algorithms with each agent seed; compare the same evaluation episodes."""
    if type(agent_seeds) is not tuple or not 2 <= len(agent_seeds) <= MAX_RUNS_PER_ALGORITHM:
        raise ValueError("provide 2–5 agent seeds as a tuple")
    for seed in agent_seeds:
        bounded(seed, "agent seed", 0, 2**32 - 1)
    if len(set(agent_seeds)) != len(agent_seeds):
        raise ValueError("agent seeds must be unique")
    bounded(timesteps, "timesteps", 128, MAX_TIMESTEPS)
    # PPO rounds up to full rollouts; DQN collects four steps per iteration.
    if len(agent_seeds) * (((timesteps + 127) // 128) * 128
                           + ((timesteps + 3) // 4) * 4) > MAX_TOTAL_STEPS:
        raise ValueError("benchmark exceeds total training-step budget")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    summaries = {}
    baseline = None
    for algorithm in ALGORITHMS:
        runs = []
        for seed in agent_seeds:
            relative = Path(algorithm) / str(seed)
            result = train_and_evaluate(data, output_dir / relative,
                                        algorithm=algorithm, timesteps=timesteps, agent_seed=seed)
            evaluation = result["evaluation"]
            references = {name: evaluation[name] for name in NAMES}
            if baseline is None:
                baseline = references
                eval_seeds = result["eval_seeds"]
                train_seeds = result["train_seeds"]
            elif references != baseline or result["eval_seeds"] != eval_seeds or result["train_seeds"] != train_seeds:
                raise RuntimeError("scenario or baseline mismatch across training runs")
            learned = evaluation[algorithm]
            episodes = learned["episodes"]
            if [row["seed"] for row in episodes] != eval_seeds:
                raise RuntimeError("learned evaluation scenarios do not match baselines")
            deltas = {}
            for name, reference in baseline.items():
                if [(row["seed"], row["demand"]) for row in episodes] != [
                    (row["seed"], row["demand"]) for row in reference["episodes"]
                ]:
                    raise RuntimeError("baseline demand or scenario mismatch")
                deltas[name] = mean(row["total_cost_cents"] - base["total_cost_cents"]
                                    for row, base in zip(episodes, reference["episodes"]))
            runs.append({
                "agent_seed": seed, "report": (relative / "results.json").as_posix(),
                "actual_timesteps": result["actual_timesteps"],
                "mean_cost_cents": learned["mean_cost_cents"],
                "mean_purchase_spend_cents": learned["mean_purchase_spend_cents"],
                "unit_fill_rate": learned["unit_fill_rate"],
                "mean_projected_steps": mean(row["projected_steps"] for row in episodes),
                "paired_cost_delta_vs_baselines_cents": deltas,
            })
        summaries[algorithm] = {
            "runs": runs,
            **{field: _stats([run[field] for run in runs]) for field in
               ("mean_cost_cents", "mean_purchase_spend_cents", "unit_fill_rate", "mean_projected_steps")},
            "paired_cost_delta_vs_baselines_cents": {
                name: _stats([run["paired_cost_delta_vs_baselines_cents"][name] for run in runs])
                for name in NAMES},
        }
    paired = [dict(agent_seed=dqn["agent_seed"],
                   ppo_minus_dqn_mean_cost_cents=ppo["mean_cost_cents"] - dqn["mean_cost_cents"])
              for dqn, ppo in zip(summaries["dqn"]["runs"], summaries["ppo"]["runs"])]
    report = {
        "schema_version": 1, "kind": "budget_inventory_benchmark", "input": data,
        "agent_seeds": list(agent_seeds), "train_seeds": train_seeds, "eval_seeds": eval_seeds,
        "requested_timesteps_per_run": timesteps, "baselines": baseline,
        "algorithms": summaries, "paired_agent_seed_cost_comparison": {
            "runs": paired,
            "ppo_minus_dqn_mean_cost_cents": _stats([r["ppo_minus_dqn_mean_cost_cents"] for r in paired]),
        },
        "scope": ("Synthetic fixed evaluation scenarios; sample standard deviations describe "
                  "agent-seed variability, not confidence intervals or real-world performance."),
    }
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                              encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--agent-seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--timesteps", type=int, default=1024)
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = benchmark(decode_procurement_json(raw), args.output,
                           agent_seeds=tuple(args.agent_seeds), timesteps=args.timesteps)
    except (ValueError, OSError, RecursionError, ImportError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
