"""Matched-seed evaluation of simple budget-aware inventory policies."""
from __future__ import annotations

import argparse
import json
from statistics import mean
from typing import Callable

from .inventory import LIMIT, bounded
from .multi_period_inventory import _object
from .multi_sku_inventory import (
    MAX_SKUS, BudgetSKU, MultiSKUInventory, PortfolioState, _totals, skus_from_json,
)
from .procurement import MAX_INPUT_BYTES, decode_procurement_json
from .stochastic_inventory import MAX_SEED

MAX_EPISODES = 100
MAX_WORK = 5_000_000
Policy = Callable[[PortfolioState], dict[str, int]]
NAMES = ("no_order", "order_up_to", "shortage_priority")


def baseline_policies(skus: tuple[BudgetSKU, ...], targets: dict[str, int]) -> dict[str, Policy]:
    """Build fixed-target heuristics that observe no future outcomes.

    The order-up-to policy allocates in SKU ID order; shortage priority uses
    descending requested quantity times unit shortage cost, then SKU ID.
    Both greedily buy up to each requested quantity subject to available funds.
    """
    if type(skus) is not tuple or not 1 <= len(skus) <= MAX_SKUS:
        raise ValueError("provide 1–12 SKUs as a tuple")
    if any(not isinstance(sku, BudgetSKU) for sku in skus):
        raise ValueError("all entries must be BudgetSKU objects")
    ids = {sku.sku_id for sku in skus}
    if len(ids) != len(skus):
        raise ValueError("SKU identifiers must be unique")
    targets = _object(targets, ids, "targets").copy()
    for target in targets.values():
        bounded(target, "target")
    ordered = tuple(sorted(skus, key=lambda sku: sku.sku_id))

    def allocate(state: PortfolioState, mode: str) -> dict[str, int]:
        if not isinstance(state, PortfolioState):
            raise ValueError("state must be a PortfolioState")
        states = dict(state.items)
        if set(states) != ids:
            raise ValueError("state SKU identifiers do not match the policy")
        result = {sku.sku_id: 0 for sku in ordered}
        if mode == "no_order":
            return result
        gaps = {}
        for sku in ordered:
            item = states[sku.sku_id]
            position = item.on_hand + sum(receipt.units for receipt in item.pending)
            gaps[sku.sku_id] = min(sku.config.max_order, max(0, targets[sku.sku_id] - position),
                                   max(0, LIMIT - position))
        priority = ordered
        if mode == "shortage_priority":
            priority = sorted(ordered, key=lambda sku: (
                -gaps[sku.sku_id] * sku.config.shortage, sku.sku_id))
        remaining = min(state.daily_budget_cents, state.remaining_episode_budget_cents)
        for sku in priority:
            c = sku.config
            if not gaps[sku.sku_id] or remaining < c.fixed_order:
                continue
            affordable = ((remaining - c.fixed_order) // c.unit_order
                          if c.unit_order else gaps[sku.sku_id])
            units = min(gaps[sku.sku_id], affordable)
            if units:
                result[sku.sku_id] = units
                remaining -= units * c.unit_order + c.fixed_order
        return result

    return {name: (lambda obs, mode=name: allocate(obs, mode)) for name in NAMES}


def compare_baselines(skus: tuple[BudgetSKU, ...], targets: dict[str, int], *,
                      daily_budget_cents: int, episode_budget_cents: int,
                      seeds: tuple[int, ...]) -> dict:
    """Evaluate all three fixed policies against the same independent seed set."""
    policies = baseline_policies(skus, targets)
    if type(seeds) is not tuple or not 1 <= len(seeds) <= MAX_EPISODES:
        raise ValueError("provide 1–100 evaluation seeds as a tuple")
    for seed in seeds:
        bounded(seed, "seed", 0, MAX_SEED)
    if len(set(seeds)) != len(seeds):
        raise ValueError("evaluation seeds must be unique")
    horizon = skus[0].config.horizon
    if len({sku.config.horizon for sku in skus}) != 1:
        raise ValueError("all SKUs must share a horizon")
    work = len(seeds) * horizon * len(policies) * sum(
        len(sku.demand.outcomes) + len(sku.lead_time.outcomes) + horizon + len(sku.config.initial_receipts) for sku in skus)
    if work > MAX_WORK:
        raise ValueError("comparison exceeds simulation-work budget")
    results = {}
    for name, policy in policies.items():
        episodes = []
        for seed in seeds:
            env = MultiSKUInventory(skus, daily_budget_cents=daily_budget_cents,
                                    episode_budget_cents=episode_budget_cents, seed=seed)
            days = []
            while not env.done:
                days.append(env.step(policy(env.observation())))
            total = _totals([row for day in days for _, row in day.items])
            per_sku = {sku.sku_id: _totals([dict(day.items)[sku.sku_id] for day in days])
                       for sku in sorted(skus, key=lambda sku: sku.sku_id)}
            episodes.append({
                "seed": seed, **total,
                "purchase_spend_cents": sum(day.purchase_spend_cents for day in days),
                "remaining_episode_budget_cents": env.observation().remaining_episode_budget_cents,
                "per_sku": per_sku,
            })
        demand = sum(row["demand"] for row in episodes)
        served = sum(row["served"] for row in episodes)
        results[name] = {
            "episodes": episodes,
            "mean_cost_cents": mean(row["total_cost_cents"] for row in episodes),
            "mean_purchase_spend_cents": mean(row["purchase_spend_cents"] for row in episodes),
            "total_demand": demand, "total_served": served,
            "total_lost": demand - served,
            "unit_fill_rate": served / demand if demand else None,
        }
    reference = results["no_order"]["episodes"]
    for name, result in results.items():
        result["mean_paired_cost_delta_vs_no_order_cents"] = mean(
            row["total_cost_cents"] - base["total_cost_cents"]
            for row, base in zip(result["episodes"], reference))
    return {
        "schema_version": 1, "kind": "budget_policy_comparison", "scenario_version": 1,
        "seeds": list(seeds), "targets": dict(sorted(targets.items())),
        "daily_budget_cents": daily_budget_cents, "episode_budget_cents": episode_budget_cents,
        "policies": results,
    }


def from_json(data: object) -> dict:
    data = _object(data, {"skus", "targets", "daily_budget_cents",
                          "episode_budget_cents", "seeds"}, "input")
    seeds = data["seeds"]
    if not isinstance(seeds, list) or not 1 <= len(seeds) <= MAX_EPISODES:
        raise ValueError("seeds must be a list of 1–100 entries")
    return compare_baselines(skus_from_json(data["skus"]), data["targets"],
                             daily_budget_cents=data["daily_budget_cents"],
                             episode_budget_cents=data["episode_budget_cents"], seeds=tuple(seeds))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON policy comparison file")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            raw = file.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = from_json(decode_procurement_json(raw))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
