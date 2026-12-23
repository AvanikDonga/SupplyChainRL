# Correlated supplier disruption stress test

The fixed-target comparison measures whether shared supplier disruptions can
concentrate inventory risk across SKUs. It does not optimize targets, change
the existing independent portfolio optimizer, or infer correlation from
client or historical data.

## Run

From the repository root, using Python 3.10+ and no external dependencies:

```bash
python -m src.correlated_risk --demo
python -m src.correlated_risk --input scenario.json > comparison.json
```

After installing the package, the equivalent module is
`python -m rl_supply_chain.correlated_risk --demo`.

Example `scenario.json`:

```json
{
  "episodes": 200,
  "seed": 800000,
  "coupling": 0.75,
  "portfolio_service_target": 0.9,
  "skus": [
    {"sku_id": "A", "target": 15, "service_target": 0.85},
    {"sku_id": "B", "target": 25, "service_target": 0.85,
     "config": {"max_demand": 10, "supplier_fill_prob": 0.6}}
  ]
}
```

Use 2–20 distinct SKU identifiers with a common horizon, valid inventory
configuration, fixed order-up-to targets, and service floors in [0, 1].
The configuration defaults match the existing simulator. Episodes and total
work are bounded; input files must be at most 1 MB.

## Dependence model

For each episode and period, the reference uses independent uniform draws
for the SKU full-fill signals. The alternative uses a shared uniform draw
with probability `coupling`; otherwise it uses exactly the reference draws.
For a SKU with probability p, a draw below p signals full shipment and
otherwise signals half shipment (rounded down). Outcomes apply only to due
orders, including when no orders are due. The marginal probability of the
full-fill signal is p in both scenarios. Identical demand draws are used for
every SKU in the paired scenarios, independent of the supply signals.

Coupling is a mixture probability, not generally the Pearson correlation
coefficient. For equal nondegenerate marginal probabilities, the population
correlation of the two latent full-fill flags equals the coupling parameter;
for unequal probabilities it is smaller. Shared signals are independent
across periods, so the model does not describe persistent outages or separate
supplier groups. No future supply/demand outcomes are available to the fixed
policies when choosing actions. Named RNG streams and sorted SKU IDs make
results reproducible and independent of input row order. The zero-coupling
alternative is exactly the reference.

## Interpreting the report

- Each portfolio episode combines that episode's SKU costs, demand, receipts
  as reflected in served units, and lost units; tail cost is calculated on
  the combined cost observations, not by summing individual tail costs.
- The portfolio service failure probability is based on aggregate episode
  fill rate versus the explicitly specified portfolio floor.
- Joint service measures report how often at least one or at least two SKUs
  individually miss their own floor, conditional on every SKU having positive
  demand in that episode. The denominator is reported and metrics are null
  if no episode qualifies.
- Full-fill signal frequencies and the period fraction with two or more
  half-fill signals describe the latent supply process, not actual shipment
  counts; periods without due orders are included.
- Paired cost difference is alternative minus reference, using the same
  episode and demand streams, with fixed targets unchanged. There is no
  confidence interval or statistical significance claim in this preview.

## Reproducible three-SKU demonstration

The built-in demo fixes the v0.2.0 synthetic allocation targets A=15, B=25,
C=10; SKU floors are 85%, portfolio floor 90%, 200 episodes of 30 periods,
seed start 800000, coupling 0.75. See the returned configuration for all
remaining defaults.

| Empirical metric | Independent | Coupled |
| --- | ---: | ---: |
| Aggregate fill | 89.68% | 89.70% |
| Episodes with at least two SKU floor misses | 8.5% | 12.0% |
| Mean total cost (synthetic cents) | 10,878.15 | 10,880.78 |
| Mean of worst 5% total costs (synthetic cents) | 13,046.70 | 13,178.10 |
| Periods with at least two half-fill signals | 17.2% | 19.9% |

The example illustrates why looking only at average fill or aggregate cost
can hide joint risk. These finite-sample differences are illustrative and
may change with configuration and seed. Do not use this synthetic comparison
as a prediction of business savings, procurement risk, or real supplier
failure probabilities. The existing [portfolio optimizer](portfolio-optimization.md)
still selects targets using independent SKU scenarios.
