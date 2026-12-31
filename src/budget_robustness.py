"""Run a prespecified multi-configuration classical inventory comparison."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json

from .budget_policy_eval import (
    ADAPTIVE_NAMES, DEMAND_NAMES, SERVICE_NAMES, MAX_WORK, _comparison_work, baseline_policies, from_json,
)
from .inventory import bounded
from .multi_period_inventory import _object
from .multi_sku_inventory import MAX_BUDGET, skus_from_json
from .procurement import MAX_INPUT_BYTES, _identifier, decode_procurement_json
from .stochastic_inventory import MAX_SEED

MAX_PROFILES = 8
MAX_POOL_SEEDS = 40
POOLS = ("validation", "test")


def validate_protocol(data: object, *, include_service: bool = False, include_adaptive: bool = False) -> dict:
    """Validate both seed pools and every profile before any simulation."""
    if type(include_service) is not bool:
        raise ValueError("include_service must be a boolean")
    if type(include_adaptive) is not bool:
        raise ValueError("include_adaptive must be a boolean")
    protocol = _object(data, {"profiles", "pools"}, "protocol")
    pools = _object(protocol["pools"], set(POOLS), "pools")
    for name in POOLS:
        seeds = pools[name]
        if not isinstance(seeds, list) or not 1 <= len(seeds) <= MAX_POOL_SEEDS:
            raise ValueError(f"{name} requires 1–40 seeds")
        for seed in seeds:
            bounded(seed, "seed", 0, MAX_SEED)
        if len(set(seeds)) != len(seeds):
            raise ValueError(f"{name} seeds must be unique")
    if set(pools["validation"]) & set(pools["test"]):
        raise ValueError("validation and test seeds must be disjoint")
    profiles = protocol["profiles"]
    if not isinstance(profiles, dict) or not 1 <= len(profiles) <= MAX_PROFILES:
        raise ValueError("provide 1–8 named profiles")
    policy_count = len(ADAPTIVE_NAMES if include_adaptive else SERVICE_NAMES if include_service
                       else DEMAND_NAMES)
    signature = None
    for name, raw_profile in profiles.items():
        _identifier(name, "profile name")
        profile = _object(raw_profile, {"skus", "targets", "daily_budget_cents",
                                 "episode_budget_cents"}, "profile")
        skus = skus_from_json(profile["skus"])
        # Reuse the evaluator's target and identifier validation.
        baseline_policies(skus, profile["targets"], include_demand=True,
                          include_service=include_service, include_adaptive=include_adaptive)
        bounded(profile["daily_budget_cents"], "daily_budget_cents", 0, MAX_BUDGET)
        bounded(profile["episode_budget_cents"], "episode_budget_cents", 0, MAX_BUDGET)
        horizons = {sku.config.horizon for sku in skus}
        if len(horizons) != 1:
            raise ValueError("all SKUs in each profile must share a horizon")
        current = (tuple(sorted(sku.sku_id for sku in skus)), skus[0].config.horizon)
        if signature is None:
            signature = current
        elif current != signature:
            raise ValueError("profiles must share SKU identifiers and horizon")
        for pool in POOLS:
            if _comparison_work(skus, len(pools[pool]), policy_count,
                                include_demand=True, include_service=include_service, include_adaptive=include_adaptive) > MAX_WORK:
                raise ValueError(f"{name}/{pool} exceeds simulation-work budget")
    return protocol


def compare_protocol(data: object, *, pool: str, include_service: bool = False, include_adaptive: bool = False) -> dict:
    """Return full schema-v4 or opt-in v5/v6 comparisons by configuration."""
    if pool not in POOLS:
        raise ValueError("pool must be validation or test")
    protocol = validate_protocol(data, include_service=include_service, include_adaptive=include_adaptive)
    seeds = protocol["pools"][pool]
    profiles = {
        name: {"configuration": deepcopy(profile),
               "comparison": from_json({**profile, "seeds": seeds}, include_demand=True,
                                       include_service=include_service, include_adaptive=include_adaptive)}
        for name, profile in sorted(protocol["profiles"].items())
    }
    return {"schema_version": 3 if include_adaptive else 2 if include_service else 1, "kind": "budget_robustness_comparison",
            "pool": pool, "seeds": list(seeds), "profiles": profiles}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON robustness protocol")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pool", choices=POOLS, help="Evaluate exactly one pool")
    mode.add_argument("--validate-only", action="store_true",
                      help="Validate both pools and all profile work bounds without simulation")
    parser.add_argument("--include-service", action="store_true",
                        help="Compare seven policies (outer schema v2, inner schema v5).")
    parser.add_argument("--include-adaptive", action="store_true",
                        help="Compare eight policies (outer schema v3, inner schema v6).")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        data = decode_procurement_json(raw)
        if args.validate_only:
            protocol = validate_protocol(data, include_service=args.include_service, include_adaptive=args.include_adaptive)
            report = {"valid": True, "profile_count": len(protocol["profiles"]),
                      "pool_sizes": {name: len(protocol["pools"][name]) for name in POOLS}}
        else:
            report = compare_protocol(data, pool=args.pool, include_service=args.include_service, include_adaptive=args.include_adaptive)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
