"""Matched synthetic stress test of a temporary supplier order-capacity reduction."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .echelon_planning import Depot, Retailer, MAX_UNITS, MAX_WORK, _episode
from .inventory import bounded


def _fill(served: int, demand: int) -> float | None:
    return served / demand if demand else None


def compare_disruption(depot: Depot, retailers: list[Retailer], target: int, *,
                       outage_start: int, outage_duration: int, outage_cap: int,
                       horizon: int = 30, episodes: int = 40, seed: int = 1600000) -> dict:
    """Compare a fixed policy under matched demand with and without a supply event.

    Periods are one-based. The event caps *new* purchases, not arrivals of
    earlier orders. Normal capacity resumes immediately after the event.
    No policy is selected or changed using these evaluation results.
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
    bounded(horizon, "horizon", 1, 365)
    bounded(episodes, "episodes", 2, 1000)
    bounded(seed, "seed", 0, 2**63 - episodes)
    bounded(outage_start, "outage start", 1, horizon)
    bounded(outage_duration, "outage duration", 1, horizon - outage_start + 1)
    bounded(outage_cap, "outage cap", 0, depot.max_order)
    work = 2 * episodes * horizon * (
        depot.lead_time + sum(r.lead_time + len(retailers) for r in retailers))
    if work > MAX_WORK:
        raise ValueError("disruption comparison exceeds simulation-work budget")
    end = outage_start + outage_duration - 1
    caps = tuple(outage_cap if outage_start <= p <= end else depot.max_order
                 for p in range(1, horizon + 1))
    names = ("normal", "disrupted")
    totals = {name: {"cost": 0, "lost": 0, "demand": [0]*len(retailers),
                     "served": [0]*len(retailers),
                     "periods": [{"demand": 0, "served": 0, "purchased": 0,
                                  "received": 0, "dispatched": 0}
                                 for _ in range(horizon)]}
              for name in names}
    more_expensive = more_lost = 0
    for episode_seed in range(seed, seed + episodes):
        rows = []
        for name, schedule in zip(names, (None, caps)):
            trace: list[dict] = []
            row = _episode(depot, retailers, target, horizon, episode_seed,
                           purchase_caps=schedule, trace=trace)
            total = totals[name]
            lost = sum(row["demand"]) - sum(row["served"])
            rows.append((row["cost_cents"], lost))
            total["cost"] += row["cost_cents"]
            total["lost"] += lost
            for i in range(len(retailers)):
                total["demand"][i] += row["demand"][i]
                total["served"][i] += row["served"][i]
            for period, event in zip(total["periods"], trace):
                for k in ("demand", "served"):
                    period[k] += sum(event[k])
                for k in ("purchased", "received", "dispatched"):
                    period[k] += event[k]
        more_expensive += rows[1][0] > rows[0][0]
        more_lost += rows[1][1] > rows[0][1]

    def report(total: dict) -> dict:
        sites = []
        for i, retailer in enumerate(retailers):
            demand, served = total["demand"][i], total["served"][i]
            fill = _fill(served, demand)
            sites.append({"retailer_id": retailer.retailer_id, "demand": demand,
                          "served": served, "fill_rate": fill,
                          "service_target": retailer.service_target,
                          "meets_service_target": fill is not None and fill >= retailer.service_target})
        periods = [{"period": i, "demand": p["demand"], "served": p["served"],
                    "fill_rate": _fill(p["served"], p["demand"]),
                    "mean_purchased": p["purchased"]/episodes,
                    "mean_received": p["received"]/episodes,
                    "mean_dispatched": p["dispatched"]/episodes}
                   for i, p in enumerate(total["periods"], 1)]
        phases = {}
        for label, lo, hi in (("before", 1, outage_start-1), ("event", outage_start, end),
                              ("after", end+1, horizon)):
            if lo > hi:
                phases[label] = None
                continue
            demand = sum(p["demand"] for p in periods[lo-1:hi])
            served = sum(p["served"] for p in periods[lo-1:hi])
            phases[label] = {"demand": demand, "served": served,
                             "fill_rate": _fill(served, demand)}
        return {"mean_cost_cents": total["cost"]/episodes,
                "mean_lost_units": total["lost"]/episodes,
                "fill_rate": _fill(sum(total["served"]), sum(total["demand"])),
                "retailers": sites, "periods": periods, "phases": phases}

    normal, disrupted = (report(totals[name]) for name in names)
    return {"schema_version": 1, "scope": "synthetic fixed-policy matched supplier capacity stress test",
            "depot": asdict(depot), "retailers": [asdict(r) for r in retailers],
            "depot_target": target, "horizon": horizon, "episodes": episodes, "seed": seed,
            "outage": {"start": outage_start, "duration": outage_duration,
                       "end": end, "purchase_cap": outage_cap},
            "normal": normal, "disrupted": disrupted,
            "paired": {"mean_cost_delta_cents": (totals["disrupted"]["cost"]-totals["normal"]["cost"])/episodes,
                       "mean_lost_units_delta": (totals["disrupted"]["lost"]-totals["normal"]["lost"])/episodes,
                       "fraction_more_expensive": more_expensive/episodes,
                       "fraction_more_lost_units": more_lost/episodes}}


def from_json(data: dict) -> dict:
    required = {"depot", "retailers", "target", "outage_start", "outage_duration", "outage_cap"}
    if not isinstance(data, dict) or not required <= set(data) or set(data)-(
            required | {"horizon", "episodes", "seed"}):
        raise ValueError("invalid disruption input fields")
    if not isinstance(data["depot"], dict) or set(data["depot"]) != set(Depot.__dataclass_fields__):
        raise ValueError("invalid depot fields")
    if not isinstance(data["retailers"], list) or not 1 <= len(data["retailers"]) <= 10:
        raise ValueError("provide 1–10 retailers")
    fields = set(Retailer.__dataclass_fields__)
    for retailer in data["retailers"]:
        if (not isinstance(retailer, dict) or set(retailer)-fields or
                not fields-{"service_target"} <= set(retailer)):
            raise ValueError("invalid retailer fields")
    return compare_disruption(Depot(**data["depot"]), [Retailer(**r) for r in data["retailers"]],
                              **{k: v for k, v in data.items() if k not in {"depot", "retailers"}})


def demo() -> dict:
    return compare_disruption(Depot(20, 2, 30, 1, 8, 2),
                              [Retailer("North", 10, 20, 8, 2, 3, 80, .8),
                               Retailer("South", 8, 16, 6, 1, 3, 90, .8)],
                              15, outage_start=8, outage_duration=6, outage_cap=0)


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
