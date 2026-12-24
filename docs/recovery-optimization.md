# Temporary recovery buffer optimization

Compare reactive depot inventory-position targets after a supplier
order-capacity event. Unlike the fixed-policy disruption comparison, this
experiment searches a finite grid of temporary target uplifts, including a
zero-uplift baseline. The base target, retailer targets and capacity limits
are fixed. The candidate recovery policy does not change replenishment
before the declared outage ends; normal capacity resumes by construction.

```bash
python -m src.recovery_optimization --demo
python -m src.recovery_optimization --input recovery.json
# Installed package: sc-recovery --demo
```

Use depot and retailer settings from the
[disruption example](echelon-disruption.md#input), with the following fields
in place of its single evaluation seed (other settings unchanged):

```json
{
  "target": 15,
  "outage_start": 8,
  "outage_duration": 6,
  "outage_cap": 0,
  "boosts": [5, 10, 15, 20],
  "recovery_periods": [2, 4, 6, 8],
  "horizon": 30,
  "episodes": 40,
  "tuning_seed": 1700000,
  "test_seed": 1800000
}
```

Each positive boost is paired with each positive recovery duration.
At most 100 policies including the baseline may be evaluated. Target plus
boost cannot exceed 10,000; duration cannot outlast the remaining horizon.
The event must reduce normal order capacity and leave at least one period
after capacity resumes. Inputs require non-overlapping seed blocks,
2–1,000 episodes, a 2–365 period horizon, at most 10 retailers and the
combined simulation-work limit. JSON inputs are capped at 1 MB.

## Selection and validation

All candidates use the same tuning demand sequences and the same capacity
event. A candidate is eligible only if every retailer's aggregate fill rate
meets its configured service floor. Undefined rates are ineligible. Select
the lowest total tuning cost, breaking ties by smaller uplift, then shorter
duration. If no candidate is eligible, report infeasibility with no held-out
comparison. Otherwise evaluate only the selected policy and baseline on
disjoint held-out seeds. The baseline is reused if selected. No reselection
occurs after evaluation.

The synthetic demo chooses a five-unit uplift for two periods, i.e. raises
the depot target from 15 to 20 during periods 14–15, then returns to 15.
Independent held-out outcomes:

| Metric | Baseline | Selected recovery policy |
| --- | ---: | ---: |
| Overall fill rate | 85.84% | 87.03% |
| After-event fill rate | 78.72% | 80.82% |
| Mean lost units | 30.000 | 27.475 |
| Mean episode cost (cents) | 5521.75 | 5451.95 |

The paired mean differences are -2.525 lost units and -69.8 cents. Lower
cost and fewer lost units occur in 65% and 75% of matched episodes,
respectively. These fractions are empirical synthetic comparisons, not
real-world risk probabilities or performance guarantees. All costs include
purchases and dispatches made before the horizon ends, even if arrival is
later; no terminal credit is assigned.

## Scope

This is a reactive, bounded grid search for one known event shape, not
reinforcement learning, forecasting, general multi-echelon optimization or
a guarantee of service recovery. The simulation restores normal ordering
capacity at the caller-declared outage boundary. Each fixed candidate starts
its uplift in the first period after that boundary; no live restoration
signal is observed. It does not respond to real-time demand, estimated
recovery, or uncertain supplier schedules. It cannot
increase supplier capacity or recover lost sales. Use fresh evaluation
seeds for new comparisons chosen based on earlier results.
