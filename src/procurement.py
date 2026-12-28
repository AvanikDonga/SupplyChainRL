"""Exact bounded single-SKU procurement allocation for one delivery deadline."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

from .inventory import bounded

MAX_SUPPLIERS = 12
MAX_UNITS = 2_000
MAX_WORK = 5_000_000
MAX_INPUT_BYTES = 1_000_000


def _identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise ValueError(f"{name} must be a nonempty ASCII identifier (1–64 characters)")


@dataclass(frozen=True)
class Supplier:
    supplier_id: str
    capacity: int
    unit_cost_cents: int
    fixed_order_cost_cents: int
    lead_time_days: int

    def __post_init__(self):
        _identifier(self.supplier_id, "supplier ID")
        bounded(self.capacity, "supplier capacity", 0, MAX_UNITS)
        bounded(self.unit_cost_cents, "unit cost")
        bounded(self.fixed_order_cost_cents, "fixed order cost")
        bounded(self.lead_time_days, "lead time", 0, 365)


def optimize_procurement(sku_id: str, required_units: int, deadline_days: int,
                         shortage_cost_cents: int, suppliers: list[Supplier]) -> dict:
    """Minimize purchase fees plus residual unmet-demand penalty; no actual orders."""
    _identifier(sku_id, "SKU ID")
    bounded(required_units, "required units", 0, MAX_UNITS)
    bounded(deadline_days, "delivery deadline", 0, 365)
    bounded(shortage_cost_cents, "shortage cost")
    if not isinstance(suppliers, (list, tuple)) or not 1 <= len(suppliers) <= MAX_SUPPLIERS:
        raise ValueError("provide 1–12 suppliers")
    if any(not isinstance(supplier, Supplier) for supplier in suppliers):
        raise ValueError("suppliers must contain Supplier instances")
    suppliers = sorted(suppliers, key=lambda supplier: supplier.supplier_id)
    if len({supplier.supplier_id for supplier in suppliers}) != len(suppliers):
        raise ValueError("supplier IDs must be unique")
    caps = [min(s.capacity, required_units) if s.lead_time_days <= deadline_days else 0
            for s in suppliers]
    # Upper bound for transitions, including unreachable states and zero orders.
    if (required_units + 1) * sum(cap + 1 for cap in caps) > MAX_WORK:
        raise ValueError("procurement search exceeds the work budget")

    # dp[total] is the minimum purchase cost (including activation fees) of
    # ordering exactly total units from the suppliers processed so far.
    dp: list[int | None] = [0] + [None] * required_units
    decisions: list[list[int]] = []
    for supplier, cap in zip(suppliers, caps):
        following: list[int | None] = [None] * (required_units + 1)
        chosen = [0] * (required_units + 1)
        for total in range(required_units + 1):
            for quantity in range(min(cap, total) + 1):
                previous = dp[total - quantity]
                if previous is None:
                    continue
                purchase = (quantity * supplier.unit_cost_cents
                            + (supplier.fixed_order_cost_cents if quantity else 0))
                cost = previous + purchase
                # Ascending quantity and strict improvement give deterministic
                # ties: prefer fewer units from the current (later-ID) supplier.
                if following[total] is None or cost < following[total]:
                    following[total] = cost
                    chosen[total] = quantity
        dp = following
        decisions.append(chosen)

    # Prefer fewer unmet units when the objective is tied. Zero purchase
    # is always feasible, even when no supplier arrives before the deadline.
    objective, unmet, ordered = min(
        (cost + (required_units - total) * shortage_cost_cents,
         required_units - total, total)
        for total, cost in enumerate(dp) if cost is not None
    )
    remaining = ordered
    quantities = []
    for chosen in reversed(decisions):
        quantity = chosen[remaining]
        quantities.append(quantity)
        remaining -= quantity
    quantities.reverse()
    rows = []
    for supplier, quantity in zip(suppliers, quantities):
        variable = quantity * supplier.unit_cost_cents
        fixed = supplier.fixed_order_cost_cents if quantity else 0
        rows.append({
            "supplier_id": supplier.supplier_id,
            "capacity": supplier.capacity,
            "lead_time_days": supplier.lead_time_days,
            "eligible_by_deadline": supplier.lead_time_days <= deadline_days,
            "unit_cost_cents": supplier.unit_cost_cents,
            "fixed_order_cost_cents": supplier.fixed_order_cost_cents,
            "ordered_units": quantity,
            "variable_cost_cents": variable,
            "incurred_fixed_cost_cents": fixed,
            "purchase_cost_cents": variable + fixed,
        })
    purchase_cost = sum(row["purchase_cost_cents"] for row in rows)
    penalty = unmet * shortage_cost_cents
    return {
        "schema_version": 1,
        "kind": "single_sku_procurement_allocation",
        "sku_id": sku_id,
        "required_units": required_units,
        "deadline_days": deadline_days,
        "shortage_cost_cents": shortage_cost_cents,
        "ordered_units": ordered,
        "unmet_units": unmet,
        "purchase_cost_cents": purchase_cost,
        "shortage_penalty_cents": penalty,
        "optimized_cost_cents": objective,
        "no_purchase_penalty_cents": required_units * shortage_cost_cents,
        "on_time_capacity_units": sum(s.capacity for s in suppliers if s.lead_time_days <= deadline_days),
        "suppliers": rows,
    }


def from_json(data: dict) -> dict:
    fields = {"sku_id", "required_units", "deadline_days", "shortage_cost_cents", "suppliers"}
    supplier_fields = {"supplier_id", "capacity", "unit_cost_cents",
                       "fixed_order_cost_cents", "lead_time_days"}
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("invalid procurement configuration fields")
    rows = data["suppliers"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_SUPPLIERS:
        raise ValueError("provide 1–12 suppliers")
    if any(not isinstance(row, dict) or set(row) != supplier_fields for row in rows):
        raise ValueError("invalid supplier fields")
    return optimize_procurement(data["sku_id"], data["required_units"], data["deadline_days"],
                                data["shortage_cost_cents"], [Supplier(**row) for row in rows])


def demo() -> dict:
    return optimize_procurement("Widget-A", 100, 5, 20,
                                [Supplier("North", 60, 7, 20, 3),
                                 Supplier("South", 50, 9, 0, 5),
                                 Supplier("Overseas", 100, 2, 0, 7)])


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def decode_procurement_json(data: str | bytes) -> object:
    """Decode a JSON document without silently overwriting duplicate keys."""
    return json.loads(data, object_pairs_hook=_unique_object)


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
                data = file.read(MAX_INPUT_BYTES + 1)
            if len(data) > MAX_INPUT_BYTES:
                raise ValueError("input exceeds 1 MB")
            report = from_json(decode_procurement_json(data))
    except RecursionError:
        parser.error("procurement JSON nesting is too deep")
    except OSError as exc:
        parser.error(f"unable to read procurement input: {exc.strerror or exc}")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
