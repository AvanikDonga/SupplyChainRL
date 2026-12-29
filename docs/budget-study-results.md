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

## Controlled action catalog comparison — 29 December 2026

Four successful research-profile dispatches used the same source commit
`9f80e702a232728537624638257c623eacee71be`, pinned CPU dependencies, Python
3.12.16 and Ubuntu 26.04 workflow configuration. The validation and final
test pools each contain 40 scenarios (seeds 2,400,000–2,400,039 and
2,500,000–2,500,039 respectively); both are disjoint from the 32 training
scenarios (7,000–7,031). Each run independently trains DQN and PPO with
agent seeds 42–46 and 8,192 measured training steps per model (81,920 per
dispatch; 327,680 across all four dispatches). The test runs retrain with
the frozen protocol; they do not reload the validation runs' checkpoints.
No hyperparameters or catalogs were changed between validation and test.

### Provenance

| Evaluation pool | Catalog (requests) | Workflow run |
| --- | --- | --- |
| catalog_validation | full (27) | [52475639028](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52475639028) |
| catalog_validation | affordable (11) | [52475731464](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52475731464) |
| catalog_test | full (27) | [52493494291](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52493494291) |
| catalog_test | affordable (11) | [52493545753](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52493545753) |

The four downloaded ZIP digests matched the GitHub artifact digests.
All four dependency lists matched byte-for-byte (SHA-256:
`77b191509d0d0e00823724046c7ad45ec5c663e7419b9fa921d630cf329ab0a5`).
The locked environment is described in
[the trainer guide](budget-rl.md#controlled-affordable-action-catalog-experiment).
Inputs differed only in action lists between catalogs and only in evaluation
seeds between pools for each catalog. Fixed-policy episodes matched exactly
between catalogs within each pool. Original ZIPs expire after 14 days; the
tables below retain aggregate and individual-seed costs, not full episode
reports or trained checkpoints.

| Run | Canonical input SHA-256 | Artifact ZIP SHA-256 |
| --- | --- | --- |
| 52475639028 | `51b9691e75163e8a1165b2d483767a6da49eeb87137e147eea6d9fe4578decb0` | `7b30b19f7e6c6e725df32357643e3fa414fd1ff9061e93d41d74af064b119414` |
| 52475731464 | `9d1e3cca1d1ba17004ddbb1322b271fb47652ab6a0abd3b6997c2c3119bddfb4` | `d284d8cc5fce7733d4444a102faa5f5697eff5cd9670ec0fe66f909332be9e88` |
| 52493494291 | `0b594628e1f2ab2df853e4c898e85084ddf55b7724b14a42a191c7f1409cb4b9` | `b984542552e46438b4e060f55ec003318e31dc267d8f5f21cb28ff8f70be0a41` |
| 52493545753 | `688e78e73dc3756245c8d34eaeb89a0fe11465b2ada7837aa4183d5d8023fd43` | `ea67138ac2e0e46664a05eeab39851f6a3a6a936d78f4d3d5d83c883435e9edf` |

### Cost and service outcomes

Costs are mean episode totals in synthetic cents (lower is better); fill
rate is served units divided by demand units across the 40 scenarios,
averaged across five agent seeds for learned policies. Standard deviations
are sample SDs of seed-level mean costs, not confidence intervals.

| Policy | Validation cost | Validation fill | Test cost | Test fill |
| --- | ---: | ---: | ---: | ---: |
| No order | 450,798.50 | 7.83% | 455,131.62 | 7.82% |
| Order-up-to | 264,829.38 | 70.66% | 268,960.75 | 70.17% |
| Shortage priority | 264,324.75 | 68.65% | 268,127.50 | 68.13% |
| DQN full | 340,771.58 | 55.04% | 340,977.05 | 55.31% |
| DQN affordable | 356,558.67 | 49.21% | 358,662.88 | 49.33% |
| PPO full | 310,160.60 | 72.06% | 315,178.50 | 71.59% |
| PPO affordable | 311,533.45 | 68.93% | 315,539.05 | 68.75% |

| Pool/catalog | Policy | Cost SD (cents) | Mean projected days of 30 | Mean episode spend (cents) |
| --- | --- | ---: | ---: | ---: |
| val-full | DQN | 19,333.06 | 25.20 | 111,800.00 |
| val-full | PPO | 27,072.88 | 23.39 | 111,867.50 |
| val-affordable | DQN | 62,490.48 | 2.80 | 91,270.00 |
| val-affordable | PPO | 44,601.59 | 6.15 | 111,866.25 |
| test-full | DQN | 18,558.95 | 25.20 | 111,800.00 |
| test-full | PPO | 28,075.25 | 23.39 | 111,866.75 |
| test-affordable | DQN | 61,994.89 | 2.80 | 91,270.00 |
| test-affordable | PPO | 45,056.46 | 6.14 | 111,865.00 |

Individual agent-seed mean episode cost (synthetic cents):

| Pool/catalog | Policy | 42 | 43 | 44 | 45 | 46 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| val-full | DQN | 337,106.25 | 360,746.50 | 319,068.75 | 326,189.88 | 360,746.50 |
| val-full | PPO | 301,200.25 | 297,814.38 | 354,017.00 | 282,739.25 | 315,032.12 |
| val-affordable | DQN | 312,407.38 | 444,716.62 | 373,103.50 | 282,739.25 | 369,826.62 |
| val-affordable | PPO | 326,189.88 | 282,739.25 | 280,359.88 | 284,616.25 | 383,762.00 |
| test-full | DQN | 334,430.12 | 360,036.75 | 317,777.25 | 332,604.38 | 360,036.75 |
| test-full | PPO | 302,062.88 | 306,291.00 | 360,208.50 | 286,214.38 | 321,115.75 |
| test-affordable | DQN | 311,933.50 | 444,624.12 | 375,411.00 | 286,214.38 | 375,131.38 |
| test-affordable | PPO | 332,604.38 | 286,214.38 | 282,576.88 | 288,853.88 | 387,445.75 |

### Interpretation and limits

- The full PPO configuration has the highest mean fill rate in both pools.
  On the test pool its cost is 17.55% above shortage priority (the lowest
  mean-cost policy), and its fill is 1.43 percentage points above order-up-to.
- Static affordability substantially reduces projected days for both learned
  policies, but neither algorithm improves mean cost under the smaller
  catalog on either pool. PPO costs are close across catalogs; five seed
  results vary in direction, so the comparison does not establish a
  reliable causal effect or statistical superiority.
- No episode-budget breach was recorded in the 1,600 learned-policy
  evaluation episodes (800 per pool). The reports contain episode totals,
  not independent daily spending traces; this does not independently verify
  the daily cap. The simulator retains its exact dynamic projection checks.
- The lower mean spend of affordable DQN coincides with worse fill and
  substantial seed variability; it is not a demonstrated procurement saving.
- The scenario is synthetic, with independent SKU demand and lead times,
  fixed budget and cost assumptions, and a small catalog. Results are
  descriptive, not evidence of real-world savings or operational readiness.

### Next research direction

Keep these settings and results as a fixed benchmark. Investigate a
state-aware action representation or allocation rule that reduces aliasing
without changing the purchasing constraints. Compare against both catalogs
and the classical policies using a fresh, predeclared validation/test
protocol and matched training budgets and seeds. Both catalog pools have
now been examined and must not be reused as untouched test data after tuning.
No new algorithm, deployment or release is proposed by this report.
