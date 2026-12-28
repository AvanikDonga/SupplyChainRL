"""Deterministic daily lost-sales inventory with dated, full-fill receipts."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json

from .inventory import LIMIT, bounded, settle
from .procurement import MAX_INPUT_BYTES, decode_procurement_json

MAX_HORIZON = 366
MAX_LEAD_TIME = 365


@dataclass(frozen=True, order=True)
class Receipt:
    due_day: int
    units: int

    def __post_init__(self):
        bounded(self.due_day, "due_day", 1, MAX_HORIZON + MAX_LEAD_TIME)
        bounded(self.units, "receipt units", 1)


@dataclass(frozen=True)
class ScheduleConfig:
    horizon: int
    initial_stock: int
    max_order: int
    holding: int
    shortage: int
    unit_order: int
    fixed_order: int
    initial_receipts: tuple[Receipt, ...] = ()

    def __post_init__(self):
        bounded(self.horizon, "horizon", 1, MAX_HORIZON)
        for name in ("initial_stock", "max_order", "holding", "shortage",
                     "unit_order", "fixed_order"):
            bounded(getattr(self, name), name)
        if type(self.initial_receipts) is not tuple or len(self.initial_receipts) > MAX_HORIZON:
            raise ValueError("initial_receipts must be a tuple of at most 366 receipts")
        for receipt in self.initial_receipts:
            if not isinstance(receipt, Receipt):
                raise ValueError("initial_receipts must contain Receipt objects")
            bounded(receipt.due_day, "initial due_day", 1, self.horizon + MAX_LEAD_TIME)
        if self.initial_stock + sum(r.units for r in self.initial_receipts) > LIMIT:
            raise ValueError("initial inventory position exceeds supported limit")


@dataclass(frozen=True)
class State:
    next_day: int
    on_hand: int
    pending: tuple[Receipt, ...]


def validate_order(config: ScheduleConfig, state: State, order_units: int) -> None:
    """Validate a proposed order without changing state or observing outcomes."""
    bounded(order_units, "order_units", 0, config.max_order)
    if state.on_hand + sum(r.units for r in state.pending) + order_units > LIMIT:
        raise ValueError("inventory position exceeds supported limit")


@dataclass(frozen=True)
class DayResult:
    day: int
    opening_stock: int
    received: int
    ordered: int
    order_due_day: int | None
    demand: int
    served: int
    lost: int
    closing_stock: int
    pending_units: int
    holding_cost_cents: int
    shortage_cost_cents: int
    purchase_cost_cents: int
    fixed_order_cost_cents: int
    total_cost_cents: int


class MultiPeriodInventory:
    """Orders selected from previous state; demand is an explicit outcome.

    A new order on day t is received in full on day t + lead_time.
    Pending commitments are known, but future demand is not part of the state.
    """
    def __init__(self, config: ScheduleConfig):
        self.config = config
        self.reset()

    def reset(self) -> State:
        pending: dict[int, int] = {}
        for receipt in self.config.initial_receipts:
            pending[receipt.due_day] = pending.get(receipt.due_day, 0) + receipt.units
        self._state = State(1, self.config.initial_stock, self._receipts(pending))
        return self._state

    @staticmethod
    def _receipts(pending: dict[int, int]) -> tuple[Receipt, ...]:
        return tuple(Receipt(day, units) for day, units in sorted(pending.items()))

    def observation(self) -> State:
        return self._state

    @property
    def done(self) -> bool:
        return self._state.next_day > self.config.horizon

    def step(self, order_units: int, *, lead_time: int, demand: int) -> DayResult:
        if self.done:
            raise RuntimeError("episode finished; reset before stepping again")
        c, s = self.config, self._state
        validate_order(c, s, order_units)
        bounded(lead_time, "lead_time", 1, MAX_LEAD_TIME)
        bounded(demand, "demand")
        day = s.next_day
        pending = {r.due_day: r.units for r in s.pending}
        received = pending.pop(day, 0)
        due_day = day + lead_time if order_units else None
        if due_day is not None:
            pending[due_day] = pending.get(due_day, 0) + order_units
        settlement = settle(s.on_hand + received, demand, c.holding, c.shortage)
        holding = settlement.stock * c.holding
        shortage = settlement.lost * c.shortage
        purchase = order_units * c.unit_order
        fixed = c.fixed_order if order_units else 0
        result = DayResult(day, s.on_hand, received, order_units, due_day,
                           demand, settlement.served, settlement.lost,
                           settlement.stock, sum(pending.values()), holding,
                           shortage, purchase, fixed, holding + shortage + purchase + fixed)
        self._state = State(day + 1, settlement.stock, self._receipts(pending))
        return result


def _object(value: object, keys: set[str], name: str) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{name} must contain exactly: {', '.join(sorted(keys))}")
    return value


def config_from_json(data: object) -> ScheduleConfig:
    """Parse the shared strict inventory configuration contract."""
    config = _object(data, {
        "horizon", "initial_stock", "max_order", "holding", "shortage",
        "unit_order", "fixed_order", "initial_receipts"}, "config")
    receipts = config["initial_receipts"]
    if not isinstance(receipts, list) or len(receipts) > MAX_HORIZON:
        raise ValueError("initial_receipts must be a list of at most 366 receipts")
    return ScheduleConfig(**{**config, "initial_receipts": tuple(
        Receipt(**_object(r, {"due_day", "units"}, "receipt")) for r in receipts)})


def simulate_schedule(data: object) -> dict:
    """Replay a complete explicit schedule and return daily and aggregate accounting."""
    data = _object(data, {"config", "schedule"}, "input")
    c = config_from_json(data["config"])
    schedule = data["schedule"]
    if not isinstance(schedule, list) or len(schedule) != c.horizon:
        raise ValueError("schedule length must equal horizon")
    env = MultiPeriodInventory(c)
    days = [asdict(env.step(**_object(row, {"order_units", "lead_time", "demand"},
                                     "schedule row"))) for row in schedule]
    totals = {key: sum(row[key] for row in days) for key in (
        "received", "ordered", "demand", "served", "lost", "holding_cost_cents",
        "shortage_cost_cents", "purchase_cost_cents", "fixed_order_cost_cents",
        "total_cost_cents")}
    state = env.observation()
    return {
        "schema_version": 1,
        "kind": "deterministic_inventory_schedule",
        "days": days,
        "summary": {**totals, "initial_stock": c.initial_stock,
                    "initial_pending_units": sum(r.units for r in c.initial_receipts),
                    "terminal_stock": state.on_hand,
                    "terminal_pending_units": sum(r.units for r in state.pending),
                    "fill_rate": totals["served"] / totals["demand"] if totals["demand"] else None},
        "terminal_receipts": [asdict(r) for r in state.pending],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON schedule file")
    args = parser.parse_args()
    try:
        with open(args.input, "rb") as file:
            data = file.read(MAX_INPUT_BYTES + 1)
        if len(data) > MAX_INPUT_BYTES:
            raise ValueError("input exceeds 1 MB")
        report = simulate_schedule(decode_procurement_json(data))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
