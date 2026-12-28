# Seeded stochastic inventory (development preview)

The stochastic wrapper adds independent, configurable discrete demand and supplier
lead-time distributions to the deterministic [daily inventory engine](multi-period-inventory.md).
It keeps the existing accounting, lost-sales assumptions, limits, dated
commitments and full delivery quantities unchanged.

```bash
python -m src.stochastic_inventory --input examples/stochastic-inventory.json
# After installing the development package:
sc-inventory-stochastic --input examples/stochastic-inventory.json
```

## Scenario contract

The JSON object requires exactly `config`, `demand`, `lead_time`, `seed`
and `orders`. Configuration is identical to the deterministic engine.
Each distribution is a list of 1–366 unique integer outcome values, each with
a positive integer relative weight (1–1,000,000). Demand values can range
from zero to 1,000,000 units; lead times from 1 to 365 days. For example,
lead times of 1 and 3 days with weights 2 and 1 have probabilities 2/3
and 1/3. Values are sorted before sampling. The seed is an integer in
[0, 2^53−1]; orders is a fixed list of one quantity per day. All existing
inventory-position and order bounds apply. The CLI rejects duplicate JSON keys
and files larger than 1,000,000 bytes.

The version-1 scenario generator uses independent, named SHA-256-derived
Python random streams and integer weighted draws. It samples both outcomes
for every day, including zero-order days. Thus different order decisions
cannot shift the demand or lead-time draws for later days. Outcomes are
independent across days and between streams; the model does not estimate
real distributions or model supplier shortages, correlations or disruptions.
For exact portable replay, retain the exported schedule (rather than assuming
random implementation details stay unchanged across Python versions).

The report includes the seed, scenario version, full sampled schedule, and
the underlying deterministic replay report. Submit that schedule with the same
configuration to `simulate_schedule` to reproduce all accounting. For
the supplied synthetic example, the seed-42 scenario on Python 3.12 has 24
units of demand, 19 served, 5 lost, and total cost 138 cents. This is a single
illustrative realization, not a performance or accuracy claim.

## Online policy usage

From an installed development package, use the following Python example.
When running directly from the repository root without installation, replace
`rl_supply_chain.` in both imports with `src.`.

```python
from rl_supply_chain.multi_period_inventory import ScheduleConfig
from rl_supply_chain.stochastic_inventory import Distribution, StochasticInventory

config = ScheduleConfig(horizon=5, initial_stock=4, max_order=10,
                        holding=2, shortage=15, unit_order=4, fixed_order=3)
env = StochasticInventory(config, Distribution(((2, 1), (4, 2), (7, 1))),
                          Distribution(((1, 2), (3, 1))), seed=42)
while not env.done:
    state = env.observation()
    result = env.step(0)  # choose an action using only available state
```

The online observation exposes on-hand inventory, current day and previously
committed receipts, not future outcomes. Choose the action before calling
`step`. Demand is revealed in the resulting day record, and the realized
lead time of a positive order is revealed via its due date. The seed and
scenario are experiment controls, not policy observation features. Keep them
outside policy inputs when comparing strategies. Do not use the offline
report (which contains future outcomes) as an online policy input.
`reset()` replays the existing seed; `reset(seed=...)` sets a new one.

This is a single-location, single-SKU research preview. For shared purchasing
constraints, see the [multi-SKU environment](multi-sku-inventory.md). Policy
comparisons and RL integration remain follow-up work.
