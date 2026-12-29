"""Optional Gymnasium adapter using discrete joint requests and exact budget projection."""
from __future__ import annotations

import gymnasium as gym
import numpy as np

from .budget_rl import action_catalog, canonical_action_mask, project_action, _seeds
from .inventory import LIMIT
from .multi_sku_inventory import BudgetSKU, MultiSKUInventory


class BudgetInventoryEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, skus: tuple[BudgetSKU, ...], catalog: tuple[tuple[int, ...], ...],
                 *, daily_budget_cents: int, episode_budget_cents: int,
                 scenario_seeds: tuple[int, ...]):
        super().__init__()
        self.skus = tuple(sorted(skus, key=lambda sku: sku.sku_id))
        self.seeds = _seeds(list(scenario_seeds), "scenario_seeds")
        ids = [sku.sku_id for sku in self.skus]
        if any(len(row) != len(ids) for row in catalog):
            raise ValueError("catalog rows must match SKU count")
        self.catalog = action_catalog(self.skus, [dict(zip(ids, row)) for row in catalog])
        self.core = MultiSKUInventory(self.skus, daily_budget_cents=daily_budget_cents,
                                      episode_budget_cents=episode_budget_cents, seed=self.seeds[0])
        self.horizon = self.skus[0].config.horizon
        self.budget_scale = max(1, episode_budget_cents)
        self.bounds = []
        for sku in self.skus:
            c = sku.config
            max_offset = max([v for v, _ in sku.lead_time.outcomes] +
                             [r.due_day - 1 for r in c.initial_receipts])
            stock_scale = max(1, min(LIMIT, c.initial_stock + sum(r.units for r in c.initial_receipts)
                                     + c.horizon * c.max_order))
            self.bounds.append((max_offset, stock_scale))
        size = 2 + sum(offset + 2 for offset, _ in self.bounds)
        self.observation_space = gym.spaces.Box(0, 1, shape=(size,), dtype=np.float32)
        self.action_space = gym.spaces.Discrete(len(self.catalog))

    def encode(self, state):
        values = [state.next_day / (self.horizon + 1),
                  state.remaining_episode_budget_cents / self.budget_scale]
        for (_, item), (offset, scale) in zip(state.items, self.bounds):
            buckets = [0] * (offset + 1)
            for receipt in item.pending:
                buckets[receipt.due_day - state.next_day] += receipt.units
            values.extend([item.on_hand / scale, *(units / scale for units in buckets)])
        return np.asarray(values, dtype=np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        scenario = self.seeds[int(self.np_random.integers(len(self.seeds)))]
        return self.encode(self.core.reset(scenario)), {}

    def action_masks(self) -> np.ndarray:
        """State-aware representative mask (opt-in; step remains unchanged)."""
        if self.core.done:
            raise RuntimeError("episode finished; reset before requesting action mask")
        return np.asarray(canonical_action_mask(self.skus, self.core.observation(), self.catalog),
                          dtype=np.bool_)

    def step(self, action):
        if not self.action_space.contains(action):
            raise ValueError("action outside discrete action space")
        request = self.catalog[int(action)]
        orders = project_action(self.skus, self.core.observation(), request)
        day = self.core.step(orders)
        reward = -sum(row.total_cost_cents for _, row in day.items) / 100
        return self.encode(self.core.observation()), reward, self.core.done, False, {
            "day": day, "orders": orders, "projected": tuple(orders.values()) != request}
