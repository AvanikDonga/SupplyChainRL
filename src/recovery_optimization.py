"""Tune a bounded temporary depot buffer after supplier capacity resumes."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .echelon_planning import Depot, Retailer, MAX_UNITS, MAX_WORK, _episode
from .inventory import bounded


def optimize_recovery(depot: Depot, retailers: list[Retailer], target: int, *,
                      outage_start: int, outage_duration: int, outage_cap: int,
                      boosts: list[int], recovery_periods: list[int],
                      horizon: int = 30, episodes: int = 40,
                      tuning_seed: int = 1700000, test_seed: int = 1800000) -> dict:
    """Choose a recovery-only inventory-position uplift with independent evaluation.

    Only the base target is used before and during the declared outage.
    Beginning in the first period after its declared end, the candidate
    raises the target for a fixed number of periods, then returns to the
    base policy. No live restoration signal is observed.
    """
    if not isinstance(depot, Depot):
        raise ValueError("depot must be a Depot")
    if not isinstance(retailers, (list, tuple)) or not 1 <= len(retailers) <= 10:
        raise ValueError("provide 1–10 retailers")
    if not all(isinstance(r, Retailer) for r in retailers):
        raise ValueError("retailers must be Retailer instances")
    retailers = sorted(retailers, key=lambda r: r.retailer_id)
    if len({r.retailer_id for r in retailers}) != len(retailers):
        raise ValueError("retailer IDs must be unique")
    bounded(target, "depot target", 0, MAX_UNITS)
    bounded(horizon, "horizon", 2, 365)
    bounded(episodes, "episodes", 2, 1000)
    bounded(tuning_seed, "tuning seed", 0, 2**63-episodes)
    bounded(test_seed, "test seed", 0, 2**63-episodes)
    if abs(tuning_seed-test_seed) < episodes:
        raise ValueError("tuning and test seed blocks must not overlap")
    bounded(outage_start, "outage start", 1, horizon-1)
    bounded(outage_duration, "outage duration", 1, horizon-outage_start)
    bounded(outage_cap, "outage cap", 0, depot.max_order)
    if outage_cap >= depot.max_order:
        raise ValueError("event cap must be below normal capacity")
    end = outage_start+outage_duration-1
    for values, name, limit in ((boosts, "boost", MAX_UNITS-target),
                                 (recovery_periods, "recovery periods", horizon-end)):
        if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 100:
            raise ValueError(f"provide 1–100 {name} candidates")
        for value in values:
            bounded(value, name, 1, limit)
        if len(set(values)) != len(values):
            raise ValueError(f"{name} candidates must be unique")
    policies = [(0, 0)] + [(b, d) for b in sorted(boosts) for d in sorted(recovery_periods)]
    if len(policies) > 100:
        raise ValueError("at most 100 policies including the baseline")
    work = (len(policies)+2)*episodes*horizon*(
        depot.lead_time+sum(r.lead_time+len(retailers) for r in retailers))
    if work > MAX_WORK:
        raise ValueError("recovery search exceeds simulation-work budget")
    caps = tuple(outage_cap if outage_start <= p <= end else depot.max_order
                 for p in range(1, horizon+1))

    def evaluate(policy: tuple[int, int], start: int) -> tuple[dict, list[tuple[int, int]]]:
        boost, duration = policy
        schedule = tuple(target+boost if end < p <= end+duration else target
                         for p in range(1, horizon+1))
        total_cost = lost_units = post_demand = post_served = 0
        demand = [0]*len(retailers)
        served = [0]*len(retailers)
        outcomes = []
        for seed in range(start, start+episodes):
            trace: list[dict] = []
            row = _episode(depot, retailers, target, horizon, seed,
                           purchase_caps=caps, target_schedule=schedule, trace=trace)
            lost = sum(row["demand"])-sum(row["served"])
            outcomes.append((row["cost_cents"], lost))
            total_cost += row["cost_cents"]
            lost_units += lost
            for i in range(len(retailers)):
                demand[i] += row["demand"][i]
                served[i] += row["served"][i]
            for period in trace[end:]:
                post_demand += sum(period["demand"])
                post_served += sum(period["served"])
        metrics = []
        for i, r in enumerate(retailers):
            fill = served[i]/demand[i] if demand[i] else None
            metrics.append({"retailer_id": r.retailer_id, "demand": demand[i],
                            "served": served[i], "fill_rate": fill,
                            "service_target": r.service_target,
                            "meets_service_target": fill is not None and fill >= r.service_target})
        return {"boost_units": boost, "recovery_periods": duration,
                "total_cost_cents": total_cost, "mean_cost_cents": total_cost/episodes,
                "mean_lost_units": lost_units/episodes,
                "fill_rate": sum(served)/sum(demand) if sum(demand) else None,
                "after_event_fill_rate": post_served/post_demand if post_demand else None,
                "retailers": metrics,
                "all_service_targets_met": all(m["meets_service_target"] for m in metrics)}, outcomes

    candidates = [evaluate(policy, tuning_seed)[0] for policy in policies]
    feasible = [c for c in candidates if c["all_service_targets_met"]]
    selected = min(feasible, key=lambda c: (c["total_cost_cents"], c["boost_units"],
                                            c["recovery_periods"])) if feasible else None
    held_out = None
    if selected is not None:
        baseline, a = evaluate((0, 0), test_seed)
        policy = (selected["boost_units"], selected["recovery_periods"])
        chosen, b = (baseline, a) if policy == (0, 0) else evaluate(policy, test_seed)
        held_out = {"baseline": baseline, "selected": chosen,
                    "paired": {"mean_cost_delta_cents": sum(y[0]-x[0] for x,y in zip(a,b))/episodes,
                               "mean_lost_units_delta": sum(y[1]-x[1] for x,y in zip(a,b))/episodes,
                               "fraction_cheaper": sum(y[0]<x[0] for x,y in zip(a,b))/episodes,
                               "fraction_fewer_lost_units": sum(y[1]<x[1] for x,y in zip(a,b))/episodes}}
    return {"schema_version": 1, "scope": "synthetic recovery-only temporary depot target search",
            "depot": asdict(depot), "retailers": [asdict(r) for r in retailers],
            "base_target": target, "horizon": horizon, "episodes": episodes,
            "tuning_seed": tuning_seed, "test_seed": test_seed,
            "outage": {"start": outage_start, "duration": outage_duration,
                       "end": end, "purchase_cap": outage_cap},
            "status": "feasible" if selected is not None else "infeasible",
            "candidates": candidates, "selected_tuning": selected, "held_out": held_out}


def from_json(data: dict) -> dict:
    required = {"depot", "retailers", "target", "outage_start", "outage_duration",
                "outage_cap", "boosts", "recovery_periods"}
    if not isinstance(data, dict) or not required <= set(data) or set(data)-(
            required | {"horizon", "episodes", "tuning_seed", "test_seed"}):
        raise ValueError("invalid recovery input fields")
    if not isinstance(data["depot"], dict) or set(data["depot"]) != set(Depot.__dataclass_fields__):
        raise ValueError("invalid depot fields")
    if not isinstance(data["retailers"], list) or not 1 <= len(data["retailers"]) <= 10:
        raise ValueError("provide 1–10 retailers")
    fields = set(Retailer.__dataclass_fields__)
    for retailer in data["retailers"]:
        if (not isinstance(retailer, dict) or set(retailer)-fields or
                not fields-{"service_target"} <= set(retailer)):
            raise ValueError("invalid retailer fields")
    return optimize_recovery(Depot(**data["depot"]), [Retailer(**r) for r in data["retailers"]],
                              **{k: v for k, v in data.items() if k not in {"depot", "retailers"}})


def demo() -> dict:
    return optimize_recovery(Depot(20, 2, 30, 1, 8, 2),
                             [Retailer("North", 10, 20, 8, 2, 3, 80, .8),
                              Retailer("South", 8, 16, 6, 1, 3, 90, .8)],
                             15, outage_start=8, outage_duration=6, outage_cap=0,
                             boosts=[5, 10, 15, 20], recovery_periods=[2, 4, 6, 8])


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
            with args.input.open("rb") as stream:
                raw = stream.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("input exceeds 1 MB")
            report = from_json(json.loads(raw))
    except (ValueError, TypeError, OSError, RecursionError) as exc:
        parser.error("JSON nesting exceeds supported depth" if isinstance(exc, RecursionError) else str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
