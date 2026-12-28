# Multi-SKU inventory with purchasing budgets (development preview)

The multi-SKU environment synchronizes the existing
[stochastic inventory engines](stochastic-inventory.md) under two shared
purchasing limits: a daily cap and a total episode budget. It validates
joint order decisions; it does not choose or optimize them.

```bash
python -m src.multi_sku_inventory --input examples/multi-sku-inventory.json
# After installing the development package:
sc-inventory-multi-sku --input examples/multi-sku-inventory.json
```

## Input contract

A JSON object requires exactly `skus`, `seed`, `daily_budget_cents`,
`episode_budget_cents`, and `orders`. Provide 1–12 SKU entries with a
unique `sku_id` (1–64 ASCII letters, digits, underscores, dots, or hyphens;
starts with a letter or digit), `config`, `demand`, and `lead_time`.
Each SKU uses the existing daily inventory configuration and weighted discrete
distributions. All horizons must match (1–366 days). The two budgets and seed
are nonnegative integers no greater than 2^53−1. There is exactly one
`orders` object per day with every SKU ID as a key and its integer order
quantity as the value. The CLI rejects duplicate JSON keys and files larger
than 1,000,000 bytes.

## Budget and scenario semantics

The purchase spend is the sum of each positive order's quantity times its
unit price plus its fixed fee. Both the daily budget and remaining episode
budget must cover the complete joint action before any SKU advances. Invalid
joint actions raise an error, leaving every inventory and the budget unchanged.
Zero-cost orders are allowed even when the budget is zero. Unused daily
capacity does not increase tomorrow's daily cap. Initial commitments are
already purchased; holding and shortage costs count toward total cost, not
the purchasing budget. New orders are charged immediately even if they arrive
after the horizon.

Scenarios use the portfolio seed and ASCII SKU ID to derive a stable
SHA-256-based, 53-bit seed for each SKU. Changing SKU order or adding another
SKU does not alter existing SKU outcomes. Demand and lead time remain
independent synthetic draws, with full deliveries and lost sales; no coupling,
substitution, backorders, storage constraint, supplier capacity constraint, or
real operational forecasting is modeled.

The report includes daily SKU outcomes, purchase spend, unused daily cap
(before applying the episode balance), remaining episode budget, aggregate
cost and service, plus per-SKU initial and terminal stock and dated receipts.
Portfolio fill rate is total served divided by total demand (not a mean of SKU
fill rates); it is null when demand is zero. The supplied seed-42 example
spends 20, 16, 5 and 0 cents, exhausting the 41-cent episode budget without
exceeding the 20-cent daily cap. On Python 3.12 it serves 16 of 26 units,
loses 10 units and costs 177 cents in total. These are illustrative results
from one synthetic scenario, not measured operational savings.

## Online policy interface

Use the installed package imports below, or substitute `src.` for
`rl_supply_chain.` when working directly from the repository root.

```python
from rl_supply_chain.multi_period_inventory import ScheduleConfig
from rl_supply_chain.stochastic_inventory import Distribution
from rl_supply_chain.multi_sku_inventory import BudgetSKU, MultiSKUInventory

config = ScheduleConfig(horizon=4, initial_stock=2, max_order=6,
                        holding=1, shortage=10, unit_order=4, fixed_order=2)
demand = Distribution(((1, 1), (3, 2)))
lead = Distribution(((1, 1), (3, 1)))
env = MultiSKUInventory((BudgetSKU("A", config, demand, lead),
                         BudgetSKU("B", config, demand, lead)),
                        daily_budget_cents=20, episode_budget_cents=25, seed=42)
while not env.done:
    state = env.observation()
    day = env.step({"A": 0, "B": 0})  # choose from observed state
```

The immutable observation exposes remaining budget and each SKU's inventory
state, not future demand or lead-time realizations. The policy must use only
available state and known configuration. `reset()` repeats the same seed and
restores both inventory and budget; `reset(seed=...)` creates a new episode.
This environment validates joint actions rather than selecting them. See the
[budget-aware baseline policies](budget-policy-baselines.md) for simple greedy
order allocation. Trained policy selection remains separate work.
