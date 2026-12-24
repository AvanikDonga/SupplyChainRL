"""Two-echelon lost-sales simulation and central-depot target search."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import random
import re

from .inventory import bounded

MAX_UNITS = 10000
MAX_WORK = 5_000_000


@dataclass(frozen=True)
class Retailer:
    retailer_id: str
    initial_stock: int
    target: int
    max_demand: int
    lead_time: int
    holding_cents: int
    shortage_cents: int
    service_target: float = 0.8

    def __post_init__(self):
        if not isinstance(self.retailer_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.retailer_id):
            raise ValueError("retailer ID must contain 1–64 ASCII letters, digits, underscores or hyphens")
        for name in ("initial_stock", "target", "max_demand"):
            bounded(getattr(self, name), name, 0, MAX_UNITS)
        bounded(self.lead_time, "retailer lead time", 1, 30)
        for name in ("holding_cents", "shortage_cents"):
            bounded(getattr(self, name), name)
        if type(self.service_target) not in (int, float) or not 0 <= self.service_target <= 1:
            raise ValueError("service_target must be finite and in [0, 1]")


@dataclass(frozen=True)
class Depot:
    initial_stock: int
    lead_time: int
    max_order: int
    holding_cents: int
    purchase_cents: int
    shipment_cents: int

    def __post_init__(self):
        bounded(self.initial_stock, "depot initial stock", 0, MAX_UNITS)
        bounded(self.lead_time, "depot lead time", 1, 30)
        bounded(self.max_order, "depot max order", 0, MAX_UNITS)
        for name in ("holding_cents", "purchase_cents", "shipment_cents"):
            bounded(getattr(self, name), name)


def _allocate(requests: list[int], stock: int) -> list[int]:
    """Proportional integer rationing, largest remainder, stable ID order."""
    total = sum(requests)
    if total <= stock:
        return requests.copy()
    shares = [stock * r // total for r in requests]
    remainder = stock - sum(shares)
    priority = sorted(range(len(requests)), key=lambda i: (-(stock * requests[i] % total), i))
    for i in priority[:remainder]:
        shares[i] += 1
    return shares


def _episode(depot: Depot, retailers: list[Retailer], target: int,
             horizon: int, seed: int, *, purchase_caps: tuple[int, ...] | None = None,
             trace: list[dict] | None = None,
             target_schedule: tuple[int, ...] | None = None) -> dict:
    rng = random.Random(seed)
    stock = depot.initial_stock
    upstream = [0] * depot.lead_time
    retail_stock = [r.initial_stock for r in retailers]
    in_transit = [[0] * r.lead_time for r in retailers]
    demand_totals = [0] * len(retailers)
    served_totals = [0] * len(retailers)
    purchased = dispatched = holding = shortage = 0
    for period in range(horizon):
        received = upstream.pop(0)
        stock += received
        period_demand, period_served = [], []
        for i, r in enumerate(retailers):
            retail_stock[i] += in_transit[i].pop(0)
            demand = rng.randint(0, r.max_demand)
            served = min(demand, retail_stock[i])
            retail_stock[i] -= served
            demand_totals[i] += demand
            served_totals[i] += served
            if trace is not None:
                period_demand.append(demand)
                period_served.append(served)
            shortage += (demand - served) * r.shortage_cents
        requests = [max(0, r.target - retail_stock[i] - sum(in_transit[i]))
                    for i, r in enumerate(retailers)]
        allocations = _allocate(requests, stock)
        shipped = sum(allocations)
        stock -= shipped
        dispatched += shipped
        for queue, quantity in zip(in_transit, allocations):
            queue.append(quantity)
        cap = depot.max_order if purchase_caps is None else purchase_caps[period]
        period_target = target if target_schedule is None else target_schedule[period]
        order = min(cap, max(0, period_target - stock - sum(upstream)))
        upstream.append(order)
        purchased += order
        holding += stock * depot.holding_cents + sum(
            quantity * r.holding_cents for quantity, r in zip(retail_stock, retailers))
        if trace is not None:
            trace.append({"demand": period_demand, "served": period_served,
                          "purchased": order, "received": received, "dispatched": shipped})
    return {"demand": demand_totals, "served": served_totals,
            "cost_cents": holding + shortage + purchased * depot.purchase_cents +
                          dispatched * depot.shipment_cents,
            "holding_cost_cents": holding, "shortage_cost_cents": shortage,
            "purchased_units": purchased, "dispatched_units": dispatched,
            "depot_stock": stock, "upstream_in_transit": sum(upstream),
            "retailer_stock": retail_stock, "retailer_in_transit": [sum(q) for q in in_transit]}


def _evaluate(depot, retailers, target, horizon, start, episodes):
    totals_demand = [0] * len(retailers)
    totals_served = [0] * len(retailers)
    cost = holding = shortage = purchased = dispatched = 0
    for seed in range(start, start + episodes):
        row = _episode(depot, retailers, target, horizon, seed)
        for i in range(len(retailers)):
            totals_demand[i] += row["demand"][i]
            totals_served[i] += row["served"][i]
        cost += row["cost_cents"]
        holding += row["holding_cost_cents"]
        shortage += row["shortage_cost_cents"]
        purchased += row["purchased_units"]
        dispatched += row["dispatched_units"]
    metrics = []
    for i, r in enumerate(retailers):
        fill = totals_served[i] / totals_demand[i] if totals_demand[i] else None
        metrics.append({"retailer_id": r.retailer_id, "demand": totals_demand[i],
                        "served": totals_served[i], "aggregate_fill_rate": fill,
                        "service_target": r.service_target,
                        "meets_service_target": fill is not None and fill >= r.service_target})
    return {"depot_target": target, "total_cost_cents": cost,
            "mean_cost_cents": cost / episodes, "mean_holding_cost_cents": holding / episodes,
            "mean_shortage_cost_cents": shortage / episodes, "mean_purchased_units": purchased / episodes,
            "mean_dispatched_units": dispatched / episodes, "retailers": metrics,
            "all_service_targets_met": all(m["meets_service_target"] for m in metrics)}


def optimize_echelon(depot: Depot, retailers: list[Retailer], targets: list[int], *,
                     horizon: int = 30, episodes: int = 40,
                     tuning_seed: int = 1400000, test_seed: int = 1500000) -> dict:
    """Select a depot target against fixed downstream targets, then test once."""
    if not isinstance(depot, Depot):
        raise ValueError("depot must be a Depot")
    if not isinstance(retailers, (list, tuple)) or not 1 <= len(retailers) <= 10:
        raise ValueError("provide 1–10 retailers")
    if any(not isinstance(r, Retailer) for r in retailers):
        raise ValueError("retailers must be Retailer instances")
    retailers = sorted(retailers, key=lambda r: r.retailer_id)
    if len({r.retailer_id for r in retailers}) != len(retailers):
        raise ValueError("retailer IDs must be unique")
    if not isinstance(targets, (list, tuple)) or not 1 <= len(targets) <= 100:
        raise ValueError("provide 1–100 central targets")
    for target in targets:
        bounded(target, "depot target", 0, MAX_UNITS)
    if len(set(targets)) != len(targets):
        raise ValueError("depot targets must be unique")
    bounded(horizon, "horizon", 1, 365)
    bounded(episodes, "episodes", 2, 1000)
    for name, seed in (("tuning_seed", tuning_seed), ("test_seed", test_seed)):
        bounded(seed, name, 0, 2**63 - episodes)
    if abs(tuning_seed - test_seed) < episodes:
        raise ValueError("tuning and test seed blocks must not overlap")
    work = (len(targets) + 1) * episodes * horizon * (
        depot.lead_time + sum(r.lead_time + len(retailers) for r in retailers))
    if work > MAX_WORK:
        raise ValueError("echelon search exceeds simulation-work budget")
    candidates = [_evaluate(depot, retailers, t, horizon, tuning_seed, episodes) for t in sorted(targets)]
    feasible = [c for c in candidates if c["all_service_targets_met"]]
    selected = min(feasible, key=lambda c: (c["total_cost_cents"], c["depot_target"])) if feasible else None
    held = (_evaluate(depot, retailers, selected["depot_target"], horizon, test_seed, episodes)
            if selected is not None else None)
    return {"schema_version": 1, "scope": "synthetic single SKU, one depot, fixed retailer targets, lost sales",
            "horizon": horizon, "episodes_per_evaluation": episodes,
            "tuning_seed": tuning_seed, "test_seed": test_seed,
            "depot": asdict(depot), "retailers": [asdict(r) for r in retailers],
            "status": "feasible" if selected is not None else "infeasible",
            "candidates": candidates, "selected_tuning": selected, "held_out": held}


def from_json(data: dict) -> dict:
    required = {"depot", "retailers", "targets"}
    if not isinstance(data, dict) or not required <= set(data) or set(data) - (
            required | {"horizon", "episodes", "tuning_seed", "test_seed"}):
        raise ValueError("invalid echelon input fields")
    depot_fields = set(Depot.__dataclass_fields__)
    retail_fields = set(Retailer.__dataclass_fields__)
    if not isinstance(data["depot"], dict) or set(data["depot"]) != depot_fields:
        raise ValueError("invalid depot fields")
    if not isinstance(data["retailers"], list) or not 1 <= len(data["retailers"]) <= 10:
        raise ValueError("provide 1–10 retailers")
    for r in data["retailers"]:
        if (not isinstance(r, dict) or set(r) - retail_fields or
                not retail_fields - {"service_target"} <= set(r)):
            raise ValueError("invalid retailer fields")
    return optimize_echelon(Depot(**data["depot"]), [Retailer(**r) for r in data["retailers"]],
                            data["targets"], **{k: v for k, v in data.items() if k not in required})


def demo() -> dict:
    return optimize_echelon(Depot(20, 2, 30, 1, 8, 2),
                            [Retailer("North", 10, 20, 8, 2, 3, 80, .8),
                             Retailer("South", 8, 16, 6, 1, 3, 90, .8)],
                            list(range(0, 61, 5)))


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
        parser.error("JSON nesting exceeds supported depth" if isinstance(exc, RecursionError) else str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
