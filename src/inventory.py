"""Discrete-period lost-sales inventory simulation with explicit supplier delays."""
from __future__ import annotations

from dataclasses import dataclass
import random

LIMIT = 1_000_000


def bounded(value: int, name: str, low: int = 0, high: int = LIMIT) -> None:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")


@dataclass(frozen=True)
class Settlement:
    served: int
    lost: int
    stock: int
    cost: int


def settle(stock: int, demand: int, holding: int, shortage: int) -> Settlement:
    """Deterministic settlement; cost units are integer cents per period."""
    for name, value in (("stock", stock), ("demand", demand),
                        ("holding", holding), ("shortage", shortage)):
        bounded(value, name)
    served = min(stock, demand)
    lost, remaining = demand - served, stock - served
    return Settlement(served, lost, remaining, remaining * holding + lost * shortage)


@dataclass(frozen=True)
class Config:
    horizon: int = 30
    initial_stock: int = 12
    max_order: int = 10
    max_demand: int = 8
    lead_time: int = 2
    supplier_fill_prob: float = 0.8
    holding: int = 5
    shortage: int = 80
    unit_order: int = 12
    fixed_order: int = 20

    def __post_init__(self):
        for name in ("horizon", "max_order", "lead_time"):
            bounded(getattr(self, name), name, 1)
        for name in ("initial_stock", "max_demand", "holding", "shortage",
                     "unit_order", "fixed_order"):
            bounded(getattr(self, name), name)
        if not 0 <= self.supplier_fill_prob <= 1:
            raise ValueError("supplier_fill_prob must lie in [0, 1]")
        if self.initial_stock + self.horizon * self.max_order > LIMIT:
            raise ValueError("possible inventory exceeds supported limit")
        if self.lead_time > self.horizon:
            raise ValueError("lead_time must not exceed horizon")


class Inventory:
    """Reference environment; order arrives in period t + lead_time.

    Policy chooses the order quantity from the previous settlement state, before
    due receipts or demand are sampled. The transition realizes the due shipment,
    records the new order, samples demand and settles lost sales and costs.
    Supplier fills an order in full or half; the realized quantity is disclosed
    only at arrival (no future leakage).
    """
    def __init__(self, config: Config = Config(), seed: int | None = None):
        self.config = config
        self.reset(seed)

    def reset(self, seed: int | None = None) -> tuple[int, ...]:
        self.rng = random.Random(seed)
        self.day, self.stock = 0, self.config.initial_stock
        self.pipeline = [0] * self.config.lead_time
        self.last_demand = 0
        return self.observation()

    def observation(self) -> tuple[int, ...]:
        return (self.day, self.stock, self.last_demand, *self.pipeline)

    def step(self, action: int) -> tuple[tuple[int, ...], int, bool, dict]:
        self._validate_action(action)
        c = self.config
        # Preserve the original draw order, including periods without due receipts.
        full = self.rng.random() < c.supplier_fill_prob
        demand = self.rng.randint(0, c.max_demand)
        return self._transition(action, full, demand)

    def step_with_outcome(self, action: int, *, full: bool, demand: int
                          ) -> tuple[tuple[int, ...], int, bool, dict]:
        """Replay an externally sampled arrival flag and demand without drawing RNG.

        The caller must select the action from the previous observation, before
        supplying this period's outcome. Do not mix random and replay steps.
        """
        self._validate_action(action)
        if type(full) is not bool:
            raise ValueError("full must be a boolean")
        bounded(demand, "demand", 0, self.config.max_demand)
        return self._transition(action, full, demand)

    def _validate_action(self, action: int) -> None:
        if self.day >= self.config.horizon:
            raise RuntimeError("episode finished; reset before stepping again")
        bounded(action, "action", 0, self.config.max_order)

    def _transition(self, action: int, full: bool, demand: int
                    ) -> tuple[tuple[int, ...], int, bool, dict]:
        c = self.config
        due = self.pipeline.pop(0)
        received = due if full else due // 2
        self.stock += received
        self.pipeline.append(action)
        result = settle(self.stock, demand, c.holding, c.shortage)
        order_cost = action * c.unit_order + (c.fixed_order if action else 0)
        total = result.cost + order_cost
        self.stock, self.last_demand = result.stock, demand
        self.day += 1
        info = {"demand": demand, "served": result.served, "lost": result.lost,
                "received": received, "due": due, "order_cost": order_cost,
                "settlement_cost": result.cost, "total_cost": total}
        return self.observation(), -total, self.day >= c.horizon, info
