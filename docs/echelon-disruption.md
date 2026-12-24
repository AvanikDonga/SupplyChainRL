# Supplier capacity disruption and recovery

Use this fixed-policy stress test to quantify a temporary loss of upstream
ordering capacity at a shared depot. It compares identical synthetic
demand sequences with and without the event, rather than comparing different
random samples. It does not optimize or adapt the policy during the event.

```bash
python -m src.echelon_disruption --demo
python -m src.echelon_disruption --input disruption.json
# Installed package: sc-echelon-disruption --demo
```

## Input

Use the depot and retailer schema from [two-echelon planning](echelon-planning.md).
Replace the target grid and tuning/test seed settings with a fixed target
and evaluation seed. Complete demo input:

```json
{
  "depot": {"initial_stock": 20, "lead_time": 2, "max_order": 30,
            "holding_cents": 1, "purchase_cents": 8, "shipment_cents": 2},
  "retailers": [
    {"retailer_id": "North", "initial_stock": 10, "target": 20, "max_demand": 8,
     "lead_time": 2, "holding_cents": 3, "shortage_cents": 80, "service_target": 0.8},
    {"retailer_id": "South", "initial_stock": 8, "target": 16, "max_demand": 6,
     "lead_time": 1, "holding_cents": 3, "shortage_cents": 90, "service_target": 0.8}
  ],
  "target": 15,
  "outage_start": 8,
  "outage_duration": 6,
  "outage_cap": 0,
  "horizon": 30,
  "episodes": 40,
  "seed": 1600000
}
```

Periods are one-based and the event includes periods 8–13 in this example.
A positive cap below normal capacity models a partial interruption; zero
blocks new upstream purchases. Orders already placed arrive on schedule,
and the original purchase cap resumes on period 14. The event must fit
within the horizon. The existing inventory limits apply, with at most
1,000 paired episodes, a 365-period horizon, 10 retailers, a bounded
simulation workload and 1 MB input files.

## Interpreting the report

- Normal and disrupted reports include aggregate and retailer fill rates,
  mean episode cost, mean lost units, and period-level purchase, arrival,
  dispatch and service metrics.
- Before/event/after phase fill rates use total served divided by total
  demand across all episodes and retailers. An empty phase or zero-demand
  fill rate is null. The after phase does not imply that service has recovered.
- Paired deltas are disrupted minus normal; positive lost-unit deltas imply
  additional lost sales. Fractions count paired episodes with strictly
  higher cost or lost sales, not the probability of an actual disruption.
- Supply lead times may cause service degradation after ordering capacity
  has recovered. This is why the after-event phase is included.

For the bundled synthetic example:

| Metric | Normal | Disrupted |
| --- | ---: | ---: |
| Overall fill rate | 99.09% | 87.63% |
| Mean lost units per episode | 1.875 | 25.625 |
| Mean episode cost (cents) | 4105.275 | 5185.125 |
| After-event fill rate | 99.41% | 80.30% |

The paired mean difference is 23.75 additional lost units and 1079.85 cents.
The same seeds and fixed target are used throughout. These example results
are deterministic for the stated synthetic configuration, not a field
measurement, forecast, risk probability or recommended purchase decision.

## Scope

One SKU, one depot, fixed downstream targets, independent synthetic demand,
deterministic transit times, and one known evaluation event. No adaptive
ordering policy, lost shipment events, supplier substitutions, backorders,
event-duration distribution or estimate of time to full recovery. Use fresh
evaluation seeds when comparing configurations chosen using earlier reports.
