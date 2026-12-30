"""Fixed synthetic multi-SKU research study; no real procurement data."""
from __future__ import annotations

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path

from .budget_rl import affordable_action_catalog
from .budget_policy_eval import BALANCED_NAMES
from .budget_rl_benchmark import MASKED_ALGORITHMS, allocation_benchmark, benchmark
from .multi_sku_inventory import skus_from_json

# Fixed profiles deliberately use the same scenario pools. They are not
# independent test sets for selecting a preferred training budget.
PROFILES = {
    "preview": {"agent_seeds": (42, 43), "timesteps": 1024},
    "research": {"agent_seeds": (42, 43, 44, 45, 46), "timesteps": 8192},
}


ACTION_VARIANTS = ("full", "affordable")
EVALUATION_SETS = {
    "original": 100000,
    "catalog_validation": 2400000,
    "catalog_test": 2500000,
}
MASK_EVALUATION_SETS = {"mask_validation": 3300000, "mask_test": 3400000}
MASK_TRAIN_SEEDS = tuple(range(3200000, 3200032))
ALLOCATION_EVALUATION_SETS = {"allocation_validation": 4300000, "allocation_test": 4400000}
ALLOCATION_TRAIN_SEEDS = tuple(range(4200000, 4200032))


def study_input(*, action_variant: str = "full", evaluation_set: str = "original",
                include_maskable_ppo: bool = False, allocation_study: bool = False) -> dict:
    """Return a fixed synthetic scenario with explicit catalog and evaluation split."""
    if action_variant not in ACTION_VARIANTS:
        raise ValueError("action_variant must be full or affordable")
    if type(include_maskable_ppo) is not bool:
        raise ValueError("include_maskable_ppo must be a boolean")
    if type(allocation_study) is not bool:
        raise ValueError("allocation_study must be a boolean")
    if allocation_study and include_maskable_ppo:
        raise ValueError("allocation and masked studies are mutually exclusive")
    pools = (ALLOCATION_EVALUATION_SETS if allocation_study else
             MASK_EVALUATION_SETS if include_maskable_ppo else EVALUATION_SETS)
    if evaluation_set not in pools:
        raise ValueError("unknown evaluation_set for selected algorithm set")
    if include_maskable_ppo and action_variant != "full":
        raise ValueError("masked comparison requires full action catalog")
    if allocation_study and action_variant != "full":
        raise ValueError("allocation comparison requires full action catalog")
    if action_variant == "affordable" and evaluation_set == "original":
        raise ValueError("affordable catalog requires a fresh evaluation set")

    def distribution(values, weights):
        return [{"value": value, "weight": weight} for value, weight in zip(values, weights)]

    def sku(sku_id, stock, max_order, holding, shortage, unit, fixed, demand, lead, receipts):
        return {
            "sku_id": sku_id,
            "config": {"horizon": 30, "initial_stock": stock, "max_order": max_order,
                       "holding": holding, "shortage": shortage, "unit_order": unit,
                       "fixed_order": fixed, "initial_receipts": receipts},
            "demand": distribution(demand, (1, 2, 1)),
            "lead_time": distribution(lead, (2, 3, 1)),
        }

    data = {
        "daily_budget_cents": 6000, "episode_budget_cents": 112000,
        "skus": [
            sku("A", 12, 12, 15, 900, 300, 100, (3, 6, 10), (1, 2, 4), []),
            sku("B", 8, 8, 25, 1500, 500, 150, (1, 4, 7), (1, 3, 5),
                [{"due_day": 2, "units": 3}]),
            sku("C", 6, 6, 35, 2200, 800, 200, (0, 2, 5), (2, 3, 6), []),
        ],
        "targets": {"A": 20, "B": 16, "C": 12},
        "actions": [dict(zip(("A", "B", "C"), quantities)) for quantities in
                    product((0, 6, 12), (0, 4, 8), (0, 3, 6))],
        "train_seeds": list(ALLOCATION_TRAIN_SEEDS if allocation_study else
                            MASK_TRAIN_SEEDS if include_maskable_ppo else range(7000, 7032)),
        "eval_seeds": list(range(pools[evaluation_set], pools[evaluation_set] + 40)),
    }
    if action_variant == "affordable":
        skus = skus_from_json(data["skus"])
        catalog = affordable_action_catalog(skus, data["actions"],
                                            daily_budget_cents=data["daily_budget_cents"],
                                            episode_budget_cents=data["episode_budget_cents"])
        ids = sorted(sku.sku_id for sku in skus)
        data["actions"] = [dict(zip(ids, row)) for row in catalog]
    return data


def study_plan(profile: str, *, action_variant: str = "full", evaluation_set: str = "original",
               include_maskable_ppo: bool = False, allocation_study: bool = False) -> dict:
    if profile not in PROFILES:
        raise ValueError("profile must be preview or research")
    if allocation_study and evaluation_set == "allocation_test" and profile != "research":
        raise ValueError("allocation final test requires the research profile")
    settings = PROFILES[profile]
    data = study_input(action_variant=action_variant, evaluation_set=evaluation_set,
                       include_maskable_ppo=include_maskable_ppo, allocation_study=allocation_study)
    # Hash canonical input text, not machine-dependent output or checkpoints.
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    plan = {
        "schema_version": 1, "kind": "budget_inventory_research_study",
        "scenario": "three_sku_30_day_v1", "profile": profile,
        "action_variant": action_variant, "evaluation_set": evaluation_set,
        "action_catalog_size": len(data["actions"]),
        "input_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        "input": data, "agent_seeds": list(settings["agent_seeds"]),
        "requested_timesteps_per_run": settings["timesteps"],
        "requested_total_timesteps": (1 if allocation_study else 3 if include_maskable_ppo else 2) * len(settings["agent_seeds"]) * settings["timesteps"],
        "scope": "Synthetic independent SKU scenarios; descriptive results on fixed evaluation seeds.",
    }
    if include_maskable_ppo:
        plan["schema_version"] = 2
        plan["algorithms"] = list(MASKED_ALGORITHMS)
        plan["action_masking"] = "canonical_projected_orders_v1"
    if allocation_study:
        plan["schema_version"] = 3
        plan["algorithms"] = ["ppo"]
        plan["baseline_policies"] = list(BALANCED_NAMES)
        plan["comparison"] = "balanced_coverage_v1"
    return plan


def run_study(profile: str, output_dir: Path, *, action_variant: str = "full",
              evaluation_set: str = "original", include_maskable_ppo: bool = False, allocation_study: bool = False) -> dict:
    plan = study_plan(profile, action_variant=action_variant, evaluation_set=evaluation_set,
                      include_maskable_ppo=include_maskable_ppo, allocation_study=allocation_study)
    options = {"include_maskable_ppo": True} if include_maskable_ppo else {}
    runner = allocation_benchmark if allocation_study else benchmark
    summary = runner(plan["input"], output_dir,
                        agent_seeds=tuple(plan["agent_seeds"]),
                        timesteps=plan["requested_timesteps_per_run"], **options)
    # Only publish a local manifest after all runs completed successfully.
    manifest = {**plan, "summary": "summary.json",
                "actual_total_timesteps": sum(run["actual_timesteps"]
                                               for algorithm in summary["algorithms"].values()
                                               for run in algorithm["runs"])}
    if allocation_study and manifest["actual_total_timesteps"] != plan["requested_total_timesteps"]:
        raise RuntimeError("allocation study total training-step mismatch")
    (Path(output_dir) / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=tuple(PROFILES), default="preview")
    parser.add_argument("--action-variant", choices=ACTION_VARIANTS, default="full")
    parser.add_argument("--evaluation-set", choices=tuple(EVALUATION_SETS) + tuple(MASK_EVALUATION_SETS)
                        + tuple(ALLOCATION_EVALUATION_SETS), default="original")
    parser.add_argument("--include-maskable-ppo", action="store_true")
    parser.add_argument("--allocation-study", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan-only", action="store_true", help="Print the fixed plan without training.")
    mode.add_argument("--output", type=Path, help="New local benchmark output directory.")
    args = parser.parse_args()
    try:
        settings = dict(action_variant=args.action_variant, evaluation_set=args.evaluation_set,
                        include_maskable_ppo=args.include_maskable_ppo, allocation_study=args.allocation_study)
        result = (study_plan(args.profile, **settings) if args.plan_only
                  else run_study(args.profile, args.output, **settings))
    except (ValueError, OSError, ImportError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
