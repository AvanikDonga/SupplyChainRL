"""Exact single-SKU, one-period redistribution of available warehouse stock."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

from .inventory import bounded


def _identifier(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("warehouse IDs must contain 1–64 ASCII letters, digits, underscores or hyphens")


@dataclass(frozen=True)
class Site:
    warehouse_id: str
    stock: int
    target: int
    shortage_cost_cents: int

    def __post_init__(self):
        _identifier(self.warehouse_id)
        bounded(self.stock, "stock", 0, 10000)
        bounded(self.target, "target", 0, 10000)
        bounded(self.shortage_cost_cents, "shortage cost")


@dataclass(frozen=True)
class Lane:
    origin: str
    destination: str
    capacity: int
    unit_cost_cents: int

    def __post_init__(self):
        _identifier(self.origin)
        _identifier(self.destination)
        if self.origin == self.destination:
            raise ValueError("self transfers are not supported")
        bounded(self.capacity, "lane capacity", 0, 10000)
        bounded(self.unit_cost_cents, "unit cost")


@dataclass
class _Edge:
    to: int
    reverse: int
    capacity: int
    cost: int


def _add(graph: list[list[_Edge]], start: int, end: int, capacity: int, cost: int) -> _Edge:
    edge = _Edge(end, len(graph[end]), capacity, cost)
    graph[start].append(edge)
    graph[end].append(_Edge(start, len(graph[start]) - 1, 0, -cost))
    return edge


def _augment(graph: list[list[_Edge]], source: int, sink: int) -> bool:
    """Augment along a strictly cost-decreasing residual path, if one exists."""
    dist: list[int | None] = [None] * len(graph)
    previous: list[tuple[int, int] | None] = [None] * len(graph)
    dist[source] = 0
    for _ in range(len(graph) - 1):
        changed = False
        for u, edges in enumerate(graph):
            if dist[u] is None:
                continue
            for i, edge in enumerate(edges):
                if edge.capacity == 0:
                    continue
                new_dist = dist[u] + edge.cost
                if dist[edge.to] is None or new_dist < dist[edge.to]:
                    dist[edge.to] = new_dist
                    previous[edge.to] = (u, i)
                    changed = True
        if not changed:
            break
    if dist[sink] is None or dist[sink] >= 0:
        return False
    path = []
    node = sink
    while node != source:
        parent = previous[node]
        if parent is None or len(path) >= len(graph):
            raise RuntimeError("invalid residual path")
        u, i = parent
        path.append((u, i))
        node = u
    amount = min(graph[u][i].capacity for u, i in path)
    for u, i in path:
        edge = graph[u][i]
        edge.capacity -= amount
        graph[edge.to][edge.reverse].capacity += amount
    return True


def optimize_transfers(sites: list[Site], lanes: list[Lane]) -> dict:
    """Minimize shipping cost plus residual target-shortage penalty."""
    if not isinstance(sites, (list, tuple)) or not 2 <= len(sites) <= 12:
        raise ValueError("provide 2–12 warehouses")
    if any(not isinstance(site, Site) for site in sites):
        raise ValueError("sites must contain Site instances")
    if not isinstance(lanes, (list, tuple)) or len(lanes) > 132:
        raise ValueError("provide at most 132 directed lanes")
    if any(not isinstance(lane, Lane) for lane in lanes):
        raise ValueError("lanes must contain Lane instances")
    sites = sorted(sites, key=lambda s: s.warehouse_id)
    lanes = sorted(lanes, key=lambda l: (l.origin, l.destination))
    by_id = {site.warehouse_id: site for site in sites}
    if len(by_id) != len(sites):
        raise ValueError("warehouse IDs must be unique")
    if len({(lane.origin, lane.destination) for lane in lanes}) != len(lanes):
        raise ValueError("directed lanes must be unique")
    if any(lane.origin not in by_id or lane.destination not in by_id for lane in lanes):
        raise ValueError("every lane endpoint must be a warehouse ID")
    surplus = sum(max(0, s.stock - s.target) for s in sites)
    deficit = sum(max(0, s.target - s.stock) for s in sites)
    # Each augmentation moves at least one whole unit; bound worst-case work.
    work = min(surplus, deficit) * (len(sites) + 2) * 2 * (len(sites) + len(lanes))
    if work > 5_000_000:
        raise ValueError("transfer search exceeds the work budget")

    index = {s.warehouse_id: i for i, s in enumerate(sites)}
    source, sink = len(sites), len(sites) + 1
    graph: list[list[_Edge]] = [[] for _ in range(len(sites) + 2)]
    for s in sites:
        i = index[s.warehouse_id]
        if s.stock > s.target:
            _add(graph, source, i, s.stock - s.target, 0)
        elif s.stock < s.target:
            _add(graph, i, sink, s.target - s.stock, -s.shortage_cost_cents)
    tracked = []
    for lane in lanes:
        origin, destination = by_id[lane.origin], by_id[lane.destination]
        if origin.stock > origin.target and destination.stock < destination.target:
            edge = _add(graph, index[lane.origin], index[lane.destination],
                        lane.capacity, lane.unit_cost_cents)
            tracked.append((lane, edge))
    while _augment(graph, source, sink):
        pass

    stock = {s.warehouse_id: s.stock for s in sites}
    transfers = []
    shipping = 0
    for lane, edge in tracked:
        units = lane.capacity - edge.capacity
        if units:
            cost = units * lane.unit_cost_cents
            transfers.append({"origin": lane.origin, "destination": lane.destination,
                              "units": units, "cost_cents": cost})
            stock[lane.origin] -= units
            stock[lane.destination] += units
            shipping += cost
    before = sum(max(0, s.target - s.stock) * s.shortage_cost_cents for s in sites)
    after = sum(max(0, s.target - stock[s.warehouse_id]) * s.shortage_cost_cents for s in sites)
    return {
        "schema_version": 1,
        "scope": "single SKU, immediate direct transfers, deterministic stock snapshot",
        "sites": [{"warehouse_id": s.warehouse_id, "target": s.target,
                   "stock_before": s.stock, "stock_after": stock[s.warehouse_id],
                   "unmet_target_before": max(0, s.target - s.stock),
                   "unmet_target_after": max(0, s.target - stock[s.warehouse_id])}
                  for s in sites],
        "transfers": transfers,
        "total_units_transferred": sum(t["units"] for t in transfers),
        "baseline_shortage_cost_cents": before, "remaining_shortage_cost_cents": after,
        "shipping_cost_cents": shipping, "optimized_cost_cents": shipping + after,
        "modeled_savings_cents": before - after - shipping,
    }


def from_json(data: dict) -> dict:
    if not isinstance(data, dict) or set(data) != {"sites", "lanes"}:
        raise ValueError("input must contain exactly sites and lanes")
    if not isinstance(data["sites"], list) or not 2 <= len(data["sites"]) <= 12:
        raise ValueError("provide 2–12 warehouses")
    if not isinstance(data["lanes"], list) or len(data["lanes"]) > 132:
        raise ValueError("provide at most 132 directed lanes")
    for row in data["sites"]:
        if not isinstance(row, dict) or set(row) != {"warehouse_id", "stock", "target", "shortage_cost_cents"}:
            raise ValueError("invalid site fields")
    for row in data["lanes"]:
        if not isinstance(row, dict) or set(row) != {"origin", "destination", "capacity", "unit_cost_cents"}:
            raise ValueError("invalid lane fields")
    return optimize_transfers([Site(**row) for row in data["sites"]],
                              [Lane(**row) for row in data["lanes"]])


def demo() -> dict:
    return optimize_transfers(
        [Site("North", 70, 40, 100), Site("West", 45, 25, 100),
         Site("South", 10, 35, 150), Site("East", 5, 35, 130)],
        [Lane("North", "South", 20, 20), Lane("North", "East", 30, 35),
         Lane("West", "South", 15, 10), Lane("West", "East", 10, 50)],
    )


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
