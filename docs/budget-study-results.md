# Budget-constrained multi-SKU RL study — 28 December 2026

Two manual CPU experiments ran on source commit
`f741a33a36b1c8394d39cb6f60cdef61a392b12c`. Both completed successfully.
These are synthetic results, not performance guarantees for real procurement.

- [Preview workflow](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52343099281)
- [Research workflow](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52344238123)
- [Archived input, aggregate results and provenance](benchmarks/2026-12-28-budget/results.json)
- [Compact episode metrics](benchmarks/2026-12-28-budget/episodes.csv)
- [Recorded dependencies](benchmarks/2026-12-28-budget/dependencies.txt)

The downloaded ZIP hashes matched the workflow artifact digests. Both original ZIPs contain matching input hashes in their manifests, matching
source-commit.txt files and matching dependency lists; baseline episodes are
identical. The archived results.json records the source_commit and
dependencies_sha256, and dependencies.txt preserves the dependency list. The archive retains 120 unique
baseline episodes and 560 learned-policy episodes (160 preview, 400 research).
It includes selected episode metrics and the original aggregate statistics,
not full daily trajectories, checkpoints or every column from the original
reports. The per-run report paths in results.json refer to the original ZIP,
not files in this archive. Original Actions artifacts expire.

## Experimental design

Each model uses a 30-day, three-SKU environment with daily purchasing cap
6,000 synthetic cents and episode cap 112,000 synthetic cents. The 32 training
scenario seeds and 40 evaluation scenario seeds are disjoint. Each model
uses the same 40 evaluation scenarios as the three fixed heuristics.

| Profile | Models per algorithm | Actual steps per model | Total steps |
| --- | ---: | ---: | ---: |
| Preview | 2 | 1,024 | 4,096 |
| Research | 5 | 8,192 | 81,920 |

## Observed performance

Mean total cost per episode (synthetic cents; lower is better) and aggregate
unit fill rate, averaged across training seeds for learned policies:

| Policy | Preview cost | Research cost | Preview fill | Research fill |
| --- | ---: | ---: | ---: | ---: |
| No order | 459,366.50 | 459,366.50 | 7.69% | 7.69% |
| Order-up-to | 273,966.50 | 273,966.50 | 69.13% | 69.13% |
| Shortage priority | 273,486.13 | 273,486.13 | 67.43% | 67.43% |
| DQN | 313,812.13 | 347,720.75 | 64.31% | 54.34% |
| PPO | 361,168.88 | 316,222.33 | 60.97% | 71.58% |

PPO's research mean cost is 12.44% below its preview mean; DQN's is 10.81%
higher. Both shared training seeds (42 and 43) show the same direction
within each algorithm. The profiles differ in training steps and number of
seeds, so aggregate differences are descriptive rather than a causal estimate.
The research PPO mean cost is still 15.63% above shortage priority, while
its fill rate is 2.45 percentage points above order-up-to. Neither learned
policy beats both heuristic metrics. Research sample standard deviations of
mean episode cost across agent seeds are 23,383.21 cents (DQN) and
24,937.26 cents (PPO), not confidence intervals.

No recorded episode spend exceeds the episode cap across any evaluated
policy. The compact archive does not independently verify daily spend.

## Projection diagnostic

The current environment maps each discrete request to executable orders by
clipping inventory-position limits and spending in ascending SKU ID order.
On the fixed study's initial state, 11 of 27 catalog requests execute
unchanged and the 27 requests map to only 17 distinct executable order
vectors. This is an exact simulator calculation, not a learned-action
frequency. Distinct request IDs can therefore yield identical transitions.

| Profile | DQN mean projected days of 30 | PPO mean projected days of 30 |
| --- | ---: | ---: |
| Preview | 16.50 | 21.98 |
| Research | 25.20 | 23.38 |

A large fraction of decisions require projection. Projection protects the
budget, but creates state-dependent action aliasing and allocation priority.
These measurements motivate an investigation, not proof that projection
caused the DQN deterioration. Neither checkpoints nor training traces are
available in the archived metrics to establish causality.

## Next controlled experiment

Keep the existing trainer and projection as the baseline. Consider an
opt-in action representation that avoids permanently unaffordable requests,
preserves a zero-order fallback, and retains exact dynamic budget enforcement.
Measure action feasibility, unique executable orders, procurement allocation,
cost, fill and seed variability. A changed action space alters the policy
class, so compare at matched training budgets and agent seeds, with separate
validation scenarios and a new untouched evaluation seed range. The existing
40 evaluation scenarios have now been examined and cannot be treated as
untouched tests after tuning. No algorithm change or new training run is
included in this archival report.
