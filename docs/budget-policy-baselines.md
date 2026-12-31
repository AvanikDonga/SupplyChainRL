# Budget-aware policy baselines (development preview)

Compare simple inventory control heuristics using the
[multi-SKU stochastic environment](multi-sku-inventory.md). Each policy
receives the same SKU-specific exogenous outcomes at every evaluation seed.
The comparison uses fixed, user-provided replenishment targets; it does not
tune parameters, estimate distributions, train a model, or prove optimality.

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json
# After installing the development package:
sc-inventory-baselines --input examples/budget-policy-comparison.json
```

## Policies

- **No order:** always requests zero replenishment for every SKU.
- **Order up to:** calculates the positive gap between the target and current
  inventory position (on-hand plus all committed receipts), limited by the
  SKU maximum order and inventory-position limits. Processes SKU IDs in
  ascending lexical order, buying as much of each gap as the minimum of
  the daily cap and remaining episode budget permits.
- **Shortage priority:** uses the same gaps and affordability rule but processes
  SKUs by descending gap multiplied by shortage cost per lost unit. Ties use
  ascending SKU ID.

Both allocating policies account for fixed fees, allow partial orders, skip
unaffordable SKUs and permit free orders without a remaining cash balance.
They choose actions from the observed state before current demand and lead-time
outcomes are revealed. These greedy rules can favor some SKUs or exhaust money
early; they do not forecast budget needs for future periods or guarantee
minimum per-SKU service. The shortage-priority score is a heuristic, not an
estimate of avoided future lost sales.

## Input and output

Exactly five JSON fields are required: `skus`, `targets`,
`daily_budget_cents`, `episode_budget_cents`, and `seeds`. SKU and budget
definitions match the multi-SKU replay contract. Targets must map every SKU
ID to a nonnegative integer up to 1,000,000. Provide 1–100 unique integer
evaluation seeds from zero through 2^53−1. The comparison rejects duplicate
JSON keys, files larger than 1,000,000 bytes and excessive simulation work
(estimated as episodes × horizon × policy count × the sum across SKUs of
distribution lengths, horizon and initial receipt counts). Each progressive
allocation policy adds episodes × horizon × SKU count² × 48 to the estimate.
The opt-in balanced mode adds one charge; paced mode adds two (balanced and
paced), so the latter can reject inputs accepted by the former. Demand-aware
mode includes both charges plus the fluid horizon projection, lead-distribution
binary search and repeated affordability ranking costs. Service-aware mode
adds another projection, quantity searches and bounded allocation passes.
Budget-adaptive mode adds a remaining-spend estimate and the maximum of
its two alternative allocation branch work estimates. The combined
estimate is limited to 5,000,000. See the
[horizon-paced](budget-rl.md#optional-horizon-paced-coverage-baseline),
[demand-aware](budget-rl.md#optional-demand--and-lead-time-aware-allocation-baseline),
[service-aware](budget-rl.md#optional-service-aware-allocation-baseline),
and [budget-adaptive](budget-rl.md#optional-budget-adaptive-allocation-baseline)
opt-in comparisons. None changes the default three-policy report.
Choose the targets and seeds before comparing performance; do not treat a
seed set used for selecting targets as an independent test.

The report includes each policy's episode costs, purchasing spend, remaining
budget, per-SKU costs and service, pooled unit fill rate (null if total demand
is zero), and mean paired cost difference relative to no order. Negative
difference means lower synthetic cost. The portfolio fill rate weights by
demand, rather than averaging SKU or episode rates.

The supplied Python 3.12 example evaluates 20 matched scenarios with a
20-cent daily and 41-cent episode purchasing budget. The simulated mean
cost and pooled fill rate are:

| Policy | Mean total cost (cents) | Fill rate |
| --- | ---: | ---: |
| No order | 210.75 | 32.71% |
| Order up to | 148.30 | 68.69% |
| Shortage priority | 158.25 | 64.49% |

These are synthetic engineering results for the provided configuration, not
guarantees for other seeds, targets, budgets or real operations. The priority
rule does not necessarily outperform the simple SKU-order baseline.

## Online usage

Use the installed package imports below, or substitute `src.` for
`rl_supply_chain.` when running from the repository root.

```python
from rl_supply_chain.multi_period_inventory import ScheduleConfig
from rl_supply_chain.stochastic_inventory import Distribution
from rl_supply_chain.multi_sku_inventory import BudgetSKU, MultiSKUInventory
from rl_supply_chain.budget_policy_eval import baseline_policies

config = ScheduleConfig(horizon=4, initial_stock=2, max_order=6,
                        holding=1, shortage=10, unit_order=4, fixed_order=2)
demand = Distribution(((1, 1), (3, 2)))
lead = Distribution(((1, 1), (3, 1)))
skus = (BudgetSKU("A", config, demand, lead), BudgetSKU("B", config, demand, lead))
policy = baseline_policies(skus, {"A": 6, "B": 6})["shortage_priority"]
env = MultiSKUInventory(skus, daily_budget_cents=20, episode_budget_cents=25, seed=42)
while not env.done:
    day = env.step(policy(env.observation()))
```

The [budget-aware RL trainer](budget-rl.md) compares learned policies against
these baselines. Target selection, broader scenario benchmarks and dashboard
integration remain separate work.
