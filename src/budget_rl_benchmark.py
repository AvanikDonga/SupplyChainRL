"""Repeat budget-aware policy training on a fixed held-out scenario set."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean, stdev

from .budget_policy_eval import BALANCED_NAMES, NAMES, compare_baselines, sku_service_metrics
from .budget_rl import MAX_TIMESTEPS, _seeds, action_catalog, train_and_evaluate
from .inventory import bounded
from .multi_period_inventory import _object
from .multi_sku_inventory import skus_from_json
from .procurement import MAX_INPUT_BYTES, decode_procurement_json

ALGORITHMS = ("dqn", "ppo")
MASKED_ALGORITHMS = (*ALGORITHMS, "maskable_ppo")
MAX_RUNS_PER_ALGORITHM = 5
MAX_TOTAL_STEPS = 500_000


def _stats(values):
    defined = [value for value in values if value is not None]
    return {"mean": mean(defined) if defined else None,
            "sample_std": stdev(defined) if len(defined) > 1 else None,
            "defined_runs": len(defined)}


def benchmark(data: object, output_dir: Path, *, agent_seeds: tuple[int, ...],
              timesteps: int = 1024, include_maskable_ppo: bool = False) -> dict:
    """Train matched agent seeds; optionally compare Maskable PPO on the same input.

    Arbitrary valid catalogs are accepted here. The controlled three-algorithm
    research protocol enforces the full 27-action catalog in the study wrapper.
    """
    if type(include_maskable_ppo) is not bool:
        raise ValueError("include_maskable_ppo must be a boolean")
    algorithms = MASKED_ALGORITHMS if include_maskable_ppo else ALGORITHMS
    if type(agent_seeds) is not tuple or not 2 <= len(agent_seeds) <= MAX_RUNS_PER_ALGORITHM:
        raise ValueError("provide 2–5 agent seeds as a tuple")
    for seed in agent_seeds:
        bounded(seed, "agent seed", 0, 2**32 - 1)
    if len(set(agent_seeds)) != len(agent_seeds):
        raise ValueError("agent seeds must be unique")
    bounded(timesteps, "timesteps", 128, MAX_TIMESTEPS)
    if include_maskable_ppo and timesteps % 128:
        raise ValueError("masked comparison requires timesteps divisible by 128")
    # PPO rounds up to full rollouts; DQN collects four steps per iteration.
    ppo_steps = ((timesteps + 127) // 128) * 128
    dqn_steps = ((timesteps + 3) // 4) * 4
    if len(agent_seeds) * (dqn_steps + (len(algorithms) - 1) * ppo_steps) > MAX_TOTAL_STEPS:
        raise ValueError("benchmark exceeds total training-step budget")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    summaries = {}
    baseline = None
    for algorithm in algorithms:
        runs = []
        for seed in agent_seeds:
            relative = Path(algorithm) / str(seed)
            result = train_and_evaluate(data, output_dir / relative,
                                        algorithm=algorithm, timesteps=timesteps, agent_seed=seed)
            if include_maskable_ppo and result["actual_timesteps"] != timesteps:
                raise RuntimeError("masked comparison training-step mismatch")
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
            run = {
                "agent_seed": seed, "report": (relative / "results.json").as_posix(),
                "actual_timesteps": result["actual_timesteps"],
                "mean_cost_cents": learned["mean_cost_cents"],
                "mean_purchase_spend_cents": learned["mean_purchase_spend_cents"],
                "unit_fill_rate": learned["unit_fill_rate"],
                "mean_projected_steps": mean(row["projected_steps"] for row in episodes),
                "paired_cost_delta_vs_baselines_cents": deltas,
            }
            if include_maskable_ppo:
                horizon = data["skus"][0]["config"]["horizon"]
                budget = data["episode_budget_cents"]
                run["episode_budget_utilization"] = (
                    learned["mean_purchase_spend_cents"] / budget if budget else None)
                run["projected_step_rate"] = run["mean_projected_steps"] / horizon
                if algorithm == "maskable_ppo":
                    if result.get("action_masking") != "canonical_projected_orders_v1":
                        raise RuntimeError("missing canonical action mask provenance")
                    counts = [row["available_action_counts"] for row in episodes]
                    if any(len(row) != horizon or any(type(n) is not int or not 1 <= n <= len(data["actions"])
                                                      for n in row) for row in counts):
                        raise RuntimeError("invalid available action counts")
                    run["mean_available_actions"] = mean(n for row in counts for n in row)
            runs.append(run)
        summaries[algorithm] = {
            "runs": runs,
            **{field: _stats([run[field] for run in runs]) for field in
               ("mean_cost_cents", "mean_purchase_spend_cents", "unit_fill_rate", "mean_projected_steps")},
            "paired_cost_delta_vs_baselines_cents": {
                name: _stats([run["paired_cost_delta_vs_baselines_cents"][name] for run in runs])
                for name in NAMES},
        }
        if include_maskable_ppo:
            for field in ("episode_budget_utilization", "projected_step_rate"):
                summaries[algorithm][field] = _stats([run[field] for run in runs])
            if algorithm == "maskable_ppo":
                summaries[algorithm]["mean_available_actions"] = _stats(
                    [run["mean_available_actions"] for run in runs])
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
    if include_maskable_ppo:
        report["schema_version"] = 2
        report["action_masking"] = "canonical_projected_orders_v1"
        comparison = report["paired_agent_seed_cost_comparison"]
        for other in ALGORITHMS:
            key = f"maskable_ppo_minus_{other}_mean_cost_cents"
            for row, masked, reference in zip(paired, summaries["maskable_ppo"]["runs"],
                                               summaries[other]["runs"]):
                row[key] = masked["mean_cost_cents"] - reference["mean_cost_cents"]
            comparison[key] = _stats([row[key] for row in paired])
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                              encoding="utf-8")
    return report


def _allocation_evidence(episodes, reference, sku_ids, budget):
    """Check matched per-SKU demand and episode purchasing-budget arithmetic."""
    if len(episodes) != len(reference):
        raise RuntimeError("allocation episode count mismatch")
    for row, base in zip(episodes, reference):
        if (row["seed"] != base["seed"] or set(row["per_sku"]) != set(sku_ids)
                or any(row["per_sku"][key]["demand"] != base["per_sku"][key]["demand"]
                       for key in sku_ids)
                or row["demand"] != sum(row["per_sku"][key]["demand"] for key in sku_ids)
                or row["served"] != sum(row["per_sku"][key]["served"] for key in sku_ids)
                or row["lost"] != sum(row["per_sku"][key]["lost"] for key in sku_ids)
                or any(row["per_sku"][key]["demand"] != row["per_sku"][key]["served"]
                       + row["per_sku"][key]["lost"] for key in sku_ids)
                or row["demand"] != row["served"] + row["lost"]):
            raise RuntimeError("allocation scenario or demand mismatch")
        spend = row["purchase_spend_cents"]
        if (type(spend) is not int or not 0 <= spend <= budget
                or spend != row["purchase_cost_cents"] + row["fixed_order_cost_cents"]
                or row["remaining_episode_budget_cents"] != budget - spend):
            raise RuntimeError("allocation episode budget mismatch")
    return {
        "evaluated_episodes": len(episodes),
        "max_episode_purchase_spend_cents": max(row["purchase_spend_cents"] for row in episodes),
        "episode_budget_violations": 0,
    }


def allocation_benchmark(data: object, output_dir: Path, *,
                         agent_seeds: tuple[int, ...], timesteps: int) -> dict:
    """Compare unchanged PPO training with four classical policies on matched scenarios."""
    if type(agent_seeds) is not tuple or not 2 <= len(agent_seeds) <= MAX_RUNS_PER_ALGORITHM:
        raise ValueError("provide 2–5 agent seeds as a tuple")
    for seed in agent_seeds:
        bounded(seed, "agent seed", 0, 2**32 - 1)
    if len(set(agent_seeds)) != len(agent_seeds):
        raise ValueError("agent seeds must be unique")
    bounded(timesteps, "timesteps", 128, MAX_TIMESTEPS)
    if timesteps % 128 or len(agent_seeds) * timesteps > MAX_TOTAL_STEPS:
        raise ValueError("allocation study requires full PPO rollouts within the step budget")
    data = _object(data, {"skus", "targets", "daily_budget_cents", "episode_budget_cents",
                          "actions", "train_seeds", "eval_seeds"}, "input")
    skus = skus_from_json(data["skus"])
    action_catalog(skus, data["actions"])
    train_seeds = _seeds(data["train_seeds"], "train_seeds")
    eval_seeds = _seeds(data["eval_seeds"], "eval_seeds")
    if set(train_seeds) & set(eval_seeds):
        raise ValueError("training and evaluation scenario seeds must be disjoint")
    sku_ids = tuple(sorted(sku.sku_id for sku in skus))
    budget = data["episode_budget_cents"]
    baselines = compare_baselines(skus, data["targets"],
                                  daily_budget_cents=data["daily_budget_cents"],
                                  episode_budget_cents=budget, seeds=eval_seeds,
                                  include_balanced=True)["policies"]
    reference = baselines["no_order"]["episodes"]
    if [row["seed"] for row in reference] != list(eval_seeds):
        raise RuntimeError("allocation reference seed mismatch")
    metrics = sku_service_metrics(reference, sku_ids)
    legacy = {name: {key: value for key, value in baselines[name].items() if key not in metrics}
              for name in NAMES}
    for baseline in baselines.values():
        baseline.update(_allocation_evidence(baseline["episodes"], reference, sku_ids, budget))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    runs = []
    for seed in agent_seeds:
        relative = Path("ppo") / str(seed)
        result = train_and_evaluate(data, output_dir / relative, algorithm="ppo",
                                    timesteps=timesteps, agent_seed=seed)
        if (result["actual_timesteps"] != timesteps or result["requested_timesteps"] != timesteps
                or result["algorithm"] != "ppo" or result["agent_seed"] != seed
                or result["input"] != data or result["train_seeds"] != list(train_seeds)
                or result["eval_seeds"] != list(eval_seeds)):
            raise RuntimeError("allocation training provenance mismatch")
        evaluation = result["evaluation"]
        if any(evaluation[name] != legacy[name] for name in NAMES):
            raise RuntimeError("allocation legacy baseline mismatch")
        learned = evaluation["ppo"]
        episodes = learned["episodes"]
        evidence = _allocation_evidence(episodes, reference, sku_ids, budget)
        total_demand = sum(row["demand"] for row in episodes)
        total_served = sum(row["served"] for row in episodes)
        run = {
            "agent_seed": seed, "report": (relative / "results.json").as_posix(),
            "actual_timesteps": result["actual_timesteps"],
            "mean_cost_cents": mean(row["total_cost_cents"] for row in episodes),
            "mean_purchase_spend_cents": mean(row["purchase_spend_cents"] for row in episodes),
            "unit_fill_rate": total_served / total_demand if total_demand else None,
            **sku_service_metrics(episodes, sku_ids), **evidence,
            "paired_cost_delta_vs_baselines_cents": {
                name: mean(row["total_cost_cents"] - base["total_cost_cents"]
                           for row, base in zip(episodes, baseline["episodes"]))
                for name, baseline in baselines.items()},
        }
        path = output_dir / run["report"]
        if not path.is_file():
            raise RuntimeError("allocation training report missing")
        if json.loads(path.read_text(encoding="utf-8")) != result:
            raise RuntimeError("allocation persisted training report mismatch")
        runs.append(run)
    fields = ("mean_cost_cents", "mean_purchase_spend_cents", "unit_fill_rate",
              "minimum_sku_fill_rate", "macro_sku_fill_rate", "sku_fill_rate_gap")
    ppo = {
        "runs": runs, **{field: _stats([run[field] for run in runs]) for field in fields},
        "per_sku_fill_rates": {key: _stats([run["per_sku_fill_rates"][key] for run in runs])
                               for key in sku_ids},
        "paired_cost_delta_vs_baselines_cents": {
            name: _stats([run["paired_cost_delta_vs_baselines_cents"][name] for run in runs])
            for name in BALANCED_NAMES},
        "evaluated_episodes": sum(run["evaluated_episodes"] for run in runs),
        "max_episode_purchase_spend_cents": max(run["max_episode_purchase_spend_cents"] for run in runs),
        "episode_budget_violations": 0,
    }
    report = {
        "schema_version": 1, "kind": "budget_inventory_allocation_benchmark",
        "input": data, "agent_seeds": list(agent_seeds), "train_seeds": list(train_seeds),
        "eval_seeds": list(eval_seeds), "requested_timesteps_per_run": timesteps,
        "baselines": baselines, "algorithms": {"ppo": ppo},
        "scope": ("Synthetic matched scenarios; episode budget checked from reported totals, "
                  "daily spending traces not retained; SKU metrics are descriptive, and "
                  "sample standard deviations describe agent-seed variability."),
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
    parser.add_argument("--include-maskable-ppo", action="store_true")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = benchmark(decode_procurement_json(raw), args.output,
                           agent_seeds=tuple(args.agent_seeds), timesteps=args.timesteps,
                           include_maskable_ppo=args.include_maskable_ppo)
    except (ValueError, OSError, RecursionError, ImportError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
