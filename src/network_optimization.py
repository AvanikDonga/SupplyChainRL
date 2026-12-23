"""Exact multi-warehouse target allocation under local and network budgets."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from .inventory import Config, bounded
from .portfolio_optimization import (
    MAX_CAPACITY, MAX_CANDIDATES, MAX_SKUS, MAX_WORK, SKU, _assess_target, _frontier,
)

MAX_WAREHOUSES = 10
MAX_SEED = 2**63 - 1


@dataclass(frozen=True)
class Warehouse:
    warehouse_id: str
    capacity: int
    skus: tuple[SKU, ...]

    def __post_init__(self):
        if not isinstance(self.warehouse_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.warehouse_id):
            raise ValueError("warehouse_id must contain 1–64 ASCII letters, digits, underscores or hyphens")
        bounded(self.capacity, "warehouse capacity", 0, MAX_CAPACITY)
        if not isinstance(self.skus, (list, tuple)) or not 1 <= len(self.skus) <= MAX_SKUS:
            raise ValueError("provide 1–20 SKUs per warehouse")
        if any(not isinstance(sku, SKU) for sku in self.skus):
            raise ValueError("warehouse entries must be SKUs")
        if len({sku.sku_id for sku in self.skus}) != len(self.skus):
            raise ValueError("SKU identifiers must be unique within a warehouse")
        object.__setattr__(self, "skus", tuple(sorted(self.skus, key=lambda sku: sku.sku_id)))


def _choose_network(groups: list[tuple[int, list[list[dict]]]], capacity: int
                    ) -> tuple[int, ...] | None:
    """Combine exact local frontiers, preserving cost/capacity/lexicographic ties."""
    states: dict[int, tuple[int, tuple[int, ...]]] = {0: (0, ())}
    for local_capacity, candidates in groups:
        options = _frontier(candidates, min(local_capacity, capacity))
        next_states: dict[int, tuple[int, tuple[int, ...]]] = {}
        for used, (cost, targets) in states.items():
            for local_used, (local_cost, local_targets) in options.items():
                total_used = used + local_used
                if total_used > capacity:
                    continue
                option = (cost + local_cost, targets + local_targets)
                if total_used not in next_states or option < next_states[total_used]:
                    next_states[total_used] = option
        if not next_states:
            return None
        states = next_states
    return min(states.items(), key=lambda item: (item[1][0], item[0], item[1][1]))[1][1]


def optimize_network(
    warehouses: list[Warehouse], *, capacity: int, episodes: int = 100,
    tuning_seed: int = 1_200_000, test_seed: int = 1_300_000,
) -> dict:
    """Choose location-SKU targets only from tuning outcomes and nested budgets."""
    bounded(capacity, "network capacity", 0, MAX_CAPACITY)
    bounded(episodes, "episodes", 2, 10_000)
    if not isinstance(warehouses, (tuple, list)) or not 2 <= len(warehouses) <= MAX_WAREHOUSES:
        raise ValueError("provide 2–10 warehouses")
    if any(not isinstance(w, Warehouse) for w in warehouses):
        raise ValueError("all entries must be warehouses")
    warehouses = sorted(warehouses, key=lambda w: w.warehouse_id)
    if len({w.warehouse_id for w in warehouses}) != len(warehouses):
        raise ValueError("warehouse identifiers must be unique")
    sites = [sku for w in warehouses for sku in w.skus]
    if len(sites) > MAX_SKUS:
        raise ValueError("provide at most 20 location-SKU entries in total")
    if len({sku.config.horizon for sku in sites}) != 1:
        raise ValueError("all location-SKUs must share a horizon")
    block = len(sites) * episodes
    for name, seed in (("tuning_seed", tuning_seed), ("test_seed", test_seed)):
        bounded(seed, name, 0, MAX_SEED - block + 1)
    if abs(test_seed - tuning_seed) < block:
        raise ValueError("complete network seed ranges must not overlap")
    if sum(len(sku.targets) for sku in sites) > MAX_CANDIDATES:
        raise ValueError("provide at most 500 total candidate targets")
    # Conservative work bounds before any simulation or allocation.
    search_work = sum((min(w.capacity, capacity) + 1) *
                      (sum(len(sku.targets) for sku in w.skus) + capacity + 1)
                      for w in warehouses)
    sim_work = sum((len(sku.targets) + 1) * episodes * sku.config.horizon * sku.config.lead_time
                   for sku in sites)
    if search_work > MAX_WORK:
        raise ValueError("network allocation exceeds the dynamic-programming work budget")
    if sim_work > MAX_WORK:
        raise ValueError("network exceeds the simulation-work budget")

    descriptions = []
    groups = []
    index = 0
    for w in warehouses:
        entries = []
        for sku in w.skus:
            start, held_start = tuning_seed + index * episodes, test_seed + index * episodes
            index += 1
            entries.append({
                "sku_id": sku.sku_id, "config": asdict(sku.config),
                "space_per_unit": sku.space_per_unit, "service_target": sku.service_target,
                "tuning_seed_start": start, "test_seed_start": held_start,
                "candidates": [_assess_target(sku, target, start, episodes) for target in sku.targets],
            })
        descriptions.append({"warehouse_id": w.warehouse_id, "planning_capacity": w.capacity,
                             "skus": entries})
        groups.append((w.capacity, [entry["candidates"] for entry in entries]))

    selected = _choose_network(groups, capacity)
    allocation = None
    if selected is not None:
        selected_iter = iter(selected)
        local_allocations = []
        total_tuning = total_test = network_used = 0
        all_floors = True
        for w, desc in zip(warehouses, descriptions):
            items = []
            used = tuning_cost = test_cost = 0
            for sku, entry in zip(w.skus, desc["skus"]):
                target = next(selected_iter)
                tuning = next(row for row in entry["candidates"] if row["target_units"] == target)
                held = _assess_target(sku, target, entry["test_seed_start"], episodes)
                items.append({"sku_id": sku.sku_id, "selected_tuning": tuning, "held_out": held})
                used += tuning["planning_capacity"]
                tuning_cost += tuning["total_cost_cents"]
                test_cost += held["total_cost_cents"]
            local_floors = all(item["held_out"]["meets_service_target"] for item in items)
            local_allocations.append({
                "warehouse_id": w.warehouse_id, "planning_capacity": w.capacity,
                "planning_capacity_used": used, "planning_capacity_remaining": w.capacity - used,
                "tuning_mean_total_cost_cents": tuning_cost / episodes,
                "held_out_mean_total_cost_cents": test_cost / episodes,
                "all_held_out_service_targets_met": local_floors, "items": items,
            })
            total_tuning += tuning_cost
            total_test += test_cost
            network_used += used
            all_floors = all_floors and local_floors
        allocation = {
            "planning_capacity_used": network_used, "planning_capacity_remaining": capacity - network_used,
            "tuning_mean_total_cost_cents": total_tuning / episodes,
            "held_out_mean_total_cost_cents": total_test / episodes,
            "all_held_out_service_targets_met": all_floors, "warehouses": local_allocations,
        }

    return {
        "schema_version": 1,
        "scope": "synthetic independent location-SKU target selection; weighted planning budgets only, no shipments or transfers",
        "planning_capacity": capacity, "episodes_per_evaluation": episodes,
        "selection_rule": "minimum summed tuning cost under local and network budgets and location-SKU service floors; ties use lower network occupancy then lexicographic targets in warehouse/SKU-ID order",
        "status": "feasible" if allocation is not None else "infeasible",
        "warehouses": descriptions, "allocation": allocation,
    }


def from_json(data: dict) -> dict:
    if (not isinstance(data, dict) or not {"warehouses", "capacity"} <= set(data)
            or set(data) - {"warehouses", "capacity", "episodes", "tuning_seed", "test_seed"}):
        raise ValueError("warehouse list and capacity are required; unknown fields are not permitted")
    if not isinstance(data["warehouses"], list) or not 2 <= len(data["warehouses"]) <= MAX_WAREHOUSES:
        raise ValueError("provide 2–10 warehouses")
    warehouses = []
    for w in data["warehouses"]:
        if not isinstance(w, dict) or set(w) != {"warehouse_id", "capacity", "skus"}:
            raise ValueError("each warehouse requires warehouse_id, capacity and skus")
        if not isinstance(w["skus"], list) or not 1 <= len(w["skus"]) <= MAX_SKUS:
            raise ValueError("provide 1–20 SKUs per warehouse")
        entries = []
        for row in w["skus"]:
            if (not isinstance(row, dict) or not {"sku_id", "targets"} <= set(row)
                    or set(row) - {"sku_id", "targets", "config", "service_target", "space_per_unit"}):
                raise ValueError("invalid location-SKU fields")
            options = dict(row)
            config = options.pop("config", {})
            if not isinstance(config, dict):
                raise ValueError("config must be an object")
            entries.append(SKU(config=Config(**config), **options))
        warehouses.append(Warehouse(w["warehouse_id"], w["capacity"], tuple(entries)))
    return optimize_network(warehouses, **{k: v for k, v in data.items() if k != "warehouses"})


def demo() -> dict:
    return optimize_network([
        Warehouse("North", 50, (
            SKU("A", Config(), tuple(range(0, 41, 5)), 0.8),
            SKU("B", Config(max_demand=5), tuple(range(0, 31, 5)), 0.8, 2),
        )),
        Warehouse("South", 40, (
            SKU("A", Config(max_demand=6, supplier_fill_prob=0.65), tuple(range(0, 41, 5)), 0.8),
            SKU("C", Config(max_demand=5, shortage=100), tuple(range(0, 31, 5)), 0.8),
        )),
    ], capacity=70, episodes=40)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--input", type=Path)
    args = parser.parse_args()
    try:
        if args.demo:
            report = demo()
        else:
            with args.input.open("rb") as file:
                raw = file.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("input exceeds 1 MB")
            report = from_json(json.loads(raw))
    except (ValueError, TypeError, OSError, RecursionError) as exc:
        parser.error(str(exc) if not isinstance(exc, RecursionError) else "JSON nesting exceeds supported depth")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
