"""Joint synthetic SKU target selection under a shared planning capacity."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from .inventory import Config, bounded
from .policy_eval import evaluate_policy, order_up_to
from .risk_analysis import summarize_risk

MAX_SKUS = 20
MAX_CAPACITY = 10_000
MAX_CANDIDATES = 500
MAX_WORK = 5_000_000


@dataclass(frozen=True)
class SKU:
    sku_id: str
    config: Config
    targets: tuple[int, ...]
    service_target: float = 0.9
    space_per_unit: int = 1

    def __post_init__(self):
        if not isinstance(self.sku_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.sku_id):
            raise ValueError("sku_id must contain 1–64 ASCII letters, digits, underscores or hyphens")
        if not isinstance(self.config, Config):
            raise ValueError("config must be an inventory Config")
        if not isinstance(self.targets, (list, tuple)) or not 1 <= len(self.targets) <= MAX_CANDIDATES:
            raise ValueError("provide 1–500 targets per SKU")
        for target in self.targets:
            bounded(target, "target")
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("candidate targets must be unique per SKU")
        object.__setattr__(self, "targets", tuple(sorted(self.targets)))
        if type(self.service_target) not in (int, float) or not 0 <= self.service_target <= 1:
            raise ValueError("service_target must be finite and in [0, 1]")
        bounded(self.space_per_unit, "space_per_unit", 1, MAX_CAPACITY)


def _frontier(groups: list[list[dict]], capacity: int) -> dict[int, tuple[int, tuple[int, ...]]]:
    """Least cost and lexicographic choices for each feasible occupied capacity."""
    states: dict[int, tuple[int, tuple[int, ...]]] = {0: (0, ())}
    for candidates in groups:
        next_states: dict[int, tuple[int, tuple[int, ...]]] = {}
        for used, (cost, choices) in states.items():
            for row in candidates:
                if not row["meets_service_target"]:
                    continue
                new_used = used + row["planning_capacity"]
                if new_used > capacity:
                    continue
                option = (cost + row["total_cost_cents"], choices + (row["target_units"],))
                if new_used not in next_states or option < next_states[new_used]:
                    next_states[new_used] = option
        if not next_states:
            return {}
        states = next_states
    return states


def _choose(groups: list[list[dict]], capacity: int) -> tuple[int, ...] | None:
    """Exact multiple-choice knapsack, with deterministic tie-breaking."""
    states = _frontier(groups, capacity)
    if not states:
        return None
    _, (_, targets) = min(states.items(), key=lambda item: (item[1][0], item[0], item[1][1]))
    return targets


def _assess_target(sku: SKU, target: int, start: int, episodes: int) -> dict:
    """Evaluate a fixed target on an explicit seed block."""
    rows = evaluate_policy(sku.config, order_up_to(sku.config, target),
                           range(start, start + episodes))["episodes"]
    metrics = summarize_risk(rows, sku.service_target)
    fill = metrics["aggregate_fill_rate"]
    return {
        "target_units": target, "planning_capacity": target * sku.space_per_unit,
        "total_cost_cents": sum(row["cost_cents"] for row in rows),
        "metrics": metrics, "meets_service_target": fill is not None and fill >= sku.service_target,
    }


def optimize_portfolio(
    skus: list[SKU], *, capacity: int, episodes: int = 100,
    tuning_seed: int = 500_000, test_seed: int = 600_000,
) -> dict:
    """Choose one discrete order-up-to target per SKU on tuning seeds only."""
    bounded(capacity, "capacity", 0, MAX_CAPACITY)
    bounded(episodes, "episodes", 2, 10_000)
    if not isinstance(skus, (list, tuple)) or not 1 <= len(skus) <= MAX_SKUS:
        raise ValueError("provide 1–20 SKUs")
    if any(not isinstance(sku, SKU) for sku in skus):
        raise ValueError("all entries must be SKUs")
    skus = sorted(skus, key=lambda sku: sku.sku_id)
    if len({sku.sku_id for sku in skus}) != len(skus):
        raise ValueError("SKU identifiers must be unique")
    if len({sku.config.horizon for sku in skus}) != 1:
        raise ValueError("all SKUs must have the same simulation horizon")
    for name, value in (("tuning_seed", tuning_seed), ("test_seed", test_seed)):
        bounded(value, name, 0, 2**63 - 1)
    if abs(tuning_seed - test_seed) < episodes * len(skus):
        raise ValueError("complete SKU tuning and test seed ranges must not overlap")
    n_candidates = sum(len(sku.targets) for sku in skus)
    if n_candidates > MAX_CANDIDATES:
        raise ValueError("provide at most 500 total candidate targets")
    if (capacity + 1) * n_candidates > MAX_WORK:
        raise ValueError("allocation exceeds the dynamic-programming work budget")
    work = sum((len(sku.targets) + 1) * episodes * sku.config.horizon * sku.config.lead_time
               for sku in skus)
    if work > MAX_WORK:
        raise ValueError("portfolio exceeds the simulation-work budget")

    descriptions = []
    for index, sku in enumerate(skus):
        tuning_start = tuning_seed + index * episodes
        test_start = test_seed + index * episodes
        candidates = [_assess_target(sku, target, tuning_start, episodes) for target in sku.targets]
        descriptions.append({"sku_id": sku.sku_id, "config": asdict(sku.config),
                             "service_target": sku.service_target, "space_per_unit": sku.space_per_unit,
                             "tuning_seed_start": tuning_start, "test_seed_start": test_start,
                             "candidates": candidates})

    groups = [row["candidates"] for row in descriptions]
    selected = _choose(groups, capacity)
    allocation = None
    if selected is not None:
        items = []
        for sku, desc, target in zip(skus, descriptions, selected):
            tuning = next(row for row in desc["candidates"] if row["target_units"] == target)
            held_out = _assess_target(sku, target, desc["test_seed_start"], episodes)
            items.append({"sku_id": sku.sku_id, "selected_tuning": tuning, "held_out": held_out})
        used = sum(item["selected_tuning"]["planning_capacity"] for item in items)
        allocation = {
            "planning_capacity_used": used, "planning_capacity_remaining": capacity - used,
            "tuning_mean_total_cost_cents": sum(item["selected_tuning"]["total_cost_cents"]
                                                 for item in items) / episodes,
            "held_out_mean_total_cost_cents": sum(item["held_out"]["total_cost_cents"]
                                                   for item in items) / episodes,
            "all_held_out_service_targets_met": all(item["held_out"]["meets_service_target"] for item in items),
            "items": items,
        }
    return {
        "scope": "synthetic independent SKU simulations; shared weighted target-position budget, not physical stock capacity",
        "schema_version": 1, "planning_capacity": capacity, "episodes_per_evaluation": episodes,
        "selection_rule": "minimum summed tuning cost with per-SKU fill floors and capacity; ties use lower capacity then lexicographic targets in SKU-ID order",
        "status": "feasible" if allocation is not None else "infeasible",
        "skus": descriptions, "allocation": allocation,
    }


def from_json(data: dict) -> dict:
    """Parse a strict portfolio specification and return its optimization report."""
    if not isinstance(data, dict) or set(data) - {"skus", "capacity", "episodes", "tuning_seed", "test_seed"}:
        raise ValueError("unknown portfolio fields")
    if not {"skus", "capacity"} <= set(data) or not isinstance(data["skus"], list):
        raise ValueError("skus list and capacity are required")
    if not 1 <= len(data["skus"]) <= MAX_SKUS:
        raise ValueError("provide 1–20 SKUs")
    skus = []
    for row in data["skus"]:
        if not isinstance(row, dict) or not {"sku_id", "targets"} <= set(row):
            raise ValueError("each SKU needs sku_id and targets")
        if set(row) - {"sku_id", "targets", "config", "service_target", "space_per_unit"}:
            raise ValueError("unknown SKU fields")
        options = dict(row)
        config = options.pop("config", {})
        if not isinstance(config, dict):
            raise ValueError("config must be an object")
        skus.append(SKU(config=Config(**config), **options))
    return optimize_portfolio(skus, **{k: v for k, v in data.items() if k != "skus"})


def demo() -> dict:
    return optimize_portfolio([
        SKU("A", Config(), tuple(range(0, 51, 5)), 0.85, 1),
        SKU("B", Config(supplier_fill_prob=0.6, max_demand=10), tuple(range(0, 61, 5)), 0.85, 2),
        SKU("C", Config(max_demand=5), tuple(range(0, 41, 5)), 0.85, 1),
    ], capacity=75, episodes=40)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--input", type=Path, help="JSON portfolio specification")
    mode.add_argument("--demo", action="store_true", help="run a synthetic three-SKU example")
    args = parser.parse_args()
    try:
        if args.demo:
            report = demo()
        else:
            with args.input.open("rb") as file:
                raw = file.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("input exceeds 1 MB")
            try:
                data = json.loads(raw)
            except RecursionError as exc:
                raise ValueError("JSON nesting exceeds supported depth") from exc
            report = from_json(data)
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
