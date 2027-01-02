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


## State-aware Maskable PPO comparison — 29 December 2026

This is the completed controlled study introduced in
[PR #54](https://github.com/AvanikDonga/SupplyChainRL/pull/54), using the
full 27-request catalog and the synthetic 30-day three-SKU task. Both pools
use the same training scenarios (3,200,000–3,200,031), agent seeds 42–46,
network/reward settings for PPO and Maskable PPO, and budget caps of 6,000
daily and 112,000 episode synthetic cents. The validation pool contains
3,300,000–3,300,039; the test pool contains 3,400,000–3,400,039.
Each dispatch independently trains all three algorithms with five agent
seeds and 8,192 actual steps per model (122,880 total per dispatch, 245,760
across both). The final test retrains under the frozen protocol instead of
loading validation checkpoints. No settings changed between dispatches.
The matched agent seed is a pairing identifier, not a promise of identical
random draws across algorithms.

### Provenance

Both workflows succeeded on source commit
`d7f359161f18e901679b83ae61a5b4325d898e44`.
Downloaded ZIP digests match the GitHub artifact digests. The dependency
lists match byte-for-byte and equal the existing study lock plus
`sb3_contrib==2.9.2` (dependency-list SHA-256:
`48ba3b62c4b40bf8c0d3b4c4b7bae08bdce33be2642a8ef297f1dddfc3651aa4`).
The canonical input hashes were recomputed from the manifests. Inputs
differed only in evaluation seeds. All 30 learned-policy reports match the
manifest settings, their summary arithmetic and the fixed baseline episodes
within each pool. The ZIPs expire after 14 days; the tables preserve
aggregates and individual-seed costs, not the full episode reports or models.

| Pool | Workflow | Canonical input SHA-256 | Artifact ZIP SHA-256 |
| --- | --- | --- | --- |
| mask_validation | [52572121634](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52572121634) | `82d132320c246315a00f67ea167f07cb5ef73026f8dc92285df5efbbe773a4cb` | `486020d02f412a11d2aeddae554e0a23c1fd47cba32b95b0f055adffa0ab0e8c` |
| mask_test | [52573901736](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52573901736) | `8d59b6acd5985af080575dddc0a2478a5399fefe01229bf6c8c9cbeb280c2ada` | `f3f5c44f059b5e9c269b42c58ac8a029227591d53a6dea4ea75274447bafc1ae` |

### Cost and service outcomes

Mean cost is the episode total in synthetic cents; fill is served demand
divided by total demand across the 40 episodes, averaged across five agent
seeds for learned policies. Lower cost and higher fill are favorable.

| Policy | Validation cost | Validation fill | Test cost | Test fill |
| --- | ---: | ---: | ---: | ---: |
| No order | 455,458.13 | 7.75% | 455,168.63 | 7.79% |
| Order-up-to | 269,812.13 | 69.67% | 269,888.50 | 69.85% |
| Shortage priority | 269,282.75 | 67.84% | 269,167.00 | 68.03% |
| DQN | 374,439.95 | 53.20% | 373,561.68 | 53.33% |
| PPO | 301,459.95 | 72.52% | 299,623.75 | 72.99% |
| Maskable PPO | 354,089.43 | 63.08% | 355,367.25 | 62.97% |

The following metrics are means across the five trained agents.
Cost SD is the sample standard deviation of seed-level mean episode costs.
Projection rate is the share of evaluated decisions requiring projection;
an enabled mask representative may still require projection. Mean available
actions applies only to Maskable PPO.

| Pool | Policy | Cost SD (cents) | Mean spend (cents) | Budget utilization | Projection rate | Available actions (of 27) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| validation | DQN | 65,039.17 | 102,410.00 | 91.44% | 52.67% | — |
| validation | PPO | 23,102.70 | 111,897.50 | 99.91% | 63.40% | — |
| validation | Maskable PPO | 27,013.72 | 104,753.75 | 93.53% | 50.07% | 14.62 |
| test | DQN | 63,919.00 | 102,410.00 | 91.44% | 52.67% | — |
| test | PPO | 25,214.47 | 111,903.50 | 99.91% | 63.17% | — |
| test | Maskable PPO | 28,498.55 | 104,917.25 | 93.68% | 50.05% | 14.63 |

Individual agent-seed mean episode cost (synthetic cents):

| Pool | Policy | 42 | 43 | 44 | 45 | 46 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| validation | DQN | 484,047.00 | 355,058.50 | 379,142.50 | 328,248.63 | 325,703.13 |
| validation | PPO | 338,548.75 | 278,347.88 | 304,817.25 | 287,150.00 | 298,435.88 |
| validation | Maskable PPO | 366,811.00 | 390,031.00 | 350,426.63 | 346,411.50 | 316,767.00 |
| test | DQN | 481,667.63 | 359,093.00 | 373,714.25 | 331,566.88 | 321,766.63 |
| test | PPO | 339,896.50 | 276,084.25 | 305,580.88 | 282,189.13 | 294,368.00 |
| test | Maskable PPO | 366,099.25 | 392,082.13 | 355,168.25 | 350,036.63 | 313,450.00 |

Paired-agent mean cost differences, sample SD and count of seeds where the
first policy costs less than the second:

| Pool | Comparison | Mean difference (cents) | SD (cents) | First lower |
| --- | --- | ---: | ---: | ---: |
| validation | PPO minus DQN | -72,980.00 | 45,773.09 | 5/5 |
| validation | Maskable PPO minus DQN | -20,350.53 | 59,436.90 | 3/5 |
| validation | Maskable PPO minus PPO | 52,629.48 | 36,574.37 | 0/5 |
| test | PPO minus DQN | -73,937.93 | 43,262.06 | 5/5 |
| test | Maskable PPO minus DQN | -18,194.43 | 58,188.05 | 3/5 |
| test | Maskable PPO minus PPO | 55,743.50 | 38,832.06 | 0/5 |

Per-SKU fill rates use served/demand totals within each seed, averaged over
the five agents:

| Pool | Policy | SKU A | SKU B | SKU C |
| --- | --- | ---: | ---: | ---: |
| validation | DQN | 56.49% | 56.24% | 38.57% |
| validation | PPO | 85.14% | 76.52% | 30.08% |
| validation | Maskable PPO | 89.34% | 36.38% | 36.86% |
| test | DQN | 56.75% | 56.42% | 38.43% |
| test | PPO | 86.13% | 77.14% | 29.57% |
| test | Maskable PPO | 89.96% | 36.36% | 36.55% |

### Interpretation and limits

- PPO has the lowest mean learned-policy cost and highest aggregate fill in
  both pools, costing less than DQN on all five paired seeds. On the final
  test its cost is 11.32% above shortage priority (lowest mean cost), with
  fill 3.14 percentage points above order-up-to.
- Maskable PPO reduces final-test projected-step rate by 13.12 percentage
  points versus PPO; it averages 14.63 available actions out of 27. However,
  it costs 18.60% more than PPO on average and costs more on every paired seed
  in both pools. It is 4.87% cheaper than DQN on the final test, but only
  three of five paired seeds improve. Masking alone is not a demonstrated
  improvement over standard PPO for this task and training budget.
- Maskable PPO allocates service disproportionately toward A: final-test
  fill is 89.96% for A, 36.36% for B and 36.55% for C. PPO also has low C
  service (29.57%). Aggregate fill hides these SKU-level differences;
  neither policy demonstrates balanced service.
- No episode-budget breach was observed in the 1,200 learned-policy
  evaluation episodes (600 per pool). Episode totals and remaining budgets
  reconciled exactly; the artifacts lack daily spending traces, so they do
  not independently verify the daily cap. Simulator enforcement remains
  separate.
- These are descriptive synthetic results with five agent seeds, fixed
  cost/budget assumptions and independent SKU demand; sample standard
  deviations are not confidence intervals. The two evaluation pools are
  disjoint, but the training pool is shared. No real-world savings,
  statistical superiority or operational readiness is established.

### Next research direction

Retain PPO as the learned-policy reference and shortage priority/order-up-to
as classical references. Investigate a budget-constrained allocation policy
that accounts for per-SKU service and shortage cost rather than treating
fewer projected actions as a success metric. Both mask pools have now been
examined; predeclare fresh disjoint pools for any further tuning or testing.
Do not redesign the policy using these results and then claim either pool is
an untouched test set.

## Controlled five-policy allocation study — 30 December 2026

The experiment introduced in
[PR #57](https://github.com/AvanikDonga/SupplyChainRL/pull/57) compares PPO
and four deterministic classical policies on the full 27-request catalog,
with the fixed 30-day, three-SKU synthetic scenario. Daily and episode
purchase caps are 6,000 and 112,000 synthetic cents. Training scenarios
4,200,000–4,200,031, validation scenarios 4,300,000–4,300,039 and final
test scenarios 4,400,000–4,400,039 are disjoint. Each dispatch independently
trains five PPO agents (seeds 42–46) for 8,192 actual steps each, 40,960
steps per dispatch and 81,920 total. The final test retrains under the
unchanged protocol, not from validation checkpoints; no settings or agent
seeds were selected using the final test.

### Provenance

Both workflows completed successfully on source commit
`ba808129bfb488998c42dfdfae3fe1ca8214e889`. The downloaded ZIP digests
matched the reported GitHub digests. The dependency lists matched
byte-for-byte (SHA-256:
`77b191509d0d0e00823724046c7ad45ec5c663e7419b9fa921d630cf329ab0a5`).
Canonical input hashes were independently recomputed; the input differs
only in evaluation seeds between pools. All ten PPO reports were checked
against their manifests, baseline episodes, per-SKU demand, aggregate
metrics, paired cost deltas and episode budget totals. Original artifacts
expire after 14 days; the tables retain metrics, not checkpoints or
complete episode traces.

| Pool | Workflow | Canonical input SHA-256 | Artifact ZIP SHA-256 |
| --- | --- | --- | --- |
| allocation_validation | [52699628224](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52699628224) | `533c570832da20385a93185764c04b1f3a46f9fe4df02cd5bfef8b8506ea8be4` | `d460ff59016a52a0305ad635d4edbca1f1896f8d311ddef98ec54f8c9d3e87f8` |
| allocation_test | [52701009636](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52701009636) | `7b1c78ed05b4d148ccdb62a1ccad884298ae342cabf383dd77443180769c23f8` | `93db260ee416289c5523ba63b1b961e184280fd962226c0637d7830ca1f53ad9` |

### Cost and allocation outcomes

Cost and purchase spend are in synthetic cents per episode. Fill is
served/demand units over 40 scenarios per policy or agent. Minimum, macro
(unweighted mean) and gap (maximum minus minimum) are computed from the
three SKU fill rates for each policy/agent. PPO rows average these
statistics across the five agents; its mean minimum and gap are not
computed from the displayed mean SKU fill rates.

| Pool | Policy | Mean cost | Aggregate fill | SKU A | SKU B | SKU C | Minimum | Macro | Gap (pp) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| validation | No order | 463,371.38 | 7.66% | 6.35% | 9.21% | 8.57% | 6.35% | 8.04% | 2.87 |
| validation | Order-up-to | 277,212.12 | 68.96% | 69.54% | 71.31% | 63.41% | 63.41% | 68.09% | 7.91 |
| validation | Shortage priority | 276,954.00 | 66.86% | 62.87% | 68.93% | 74.12% | 62.87% | 68.64% | 11.24 |
| validation | Balanced coverage | 279,854.12 | 66.88% | 64.96% | 67.15% | 71.62% | 64.96% | 67.91% | 6.66 |
| validation | PPO | 359,082.78 | 51.48% | 47.27% | 63.01% | 43.23% | 13.08% | 51.17% | 81.96 |
| test | No order | 452,877.25 | 7.80% | 6.49% | 9.11% | 9.09% | 6.49% | 8.23% | 2.62 |
| test | Order-up-to | 266,797.88 | 70.23% | 70.70% | 71.59% | 66.41% | 66.41% | 69.57% | 5.18 |
| test | Shortage priority | 267,012.00 | 68.24% | 64.56% | 69.34% | 76.56% | 64.56% | 70.15% | 12.00 |
| test | Balanced coverage | 269,539.88 | 68.14% | 66.09% | 67.76% | 74.59% | 66.09% | 69.48% | 8.50 |
| test | PPO | 351,429.80 | 51.93% | 47.58% | 62.51% | 44.79% | 13.37% | 51.63% | 81.65 |

| Pool | Policy | Mean spend | Maximum episode spend | Checked episodes | Episode breaches |
| --- | --- | ---: | ---: | ---: | ---: |
| validation | No order | 0.00 | 0 | 40 | 0 |
| validation | Order-up-to | 111,837.50 | 112000 | 40 | 0 |
| validation | Shortage priority | 111,863.75 | 112000 | 40 | 0 |
| validation | Balanced coverage | 111,863.75 | 112000 | 40 | 0 |
| validation | PPO | 96,291.00 | 111900 | 200 | 0 |
| test | No order | 0.00 | 0 | 40 | 0 |
| test | Order-up-to | 111,873.75 | 112000 | 40 | 0 |
| test | Shortage priority | 111,866.25 | 112000 | 40 | 0 |
| test | Balanced coverage | 111,870.00 | 112000 | 40 | 0 |
| test | PPO | 96,367.00 | 111900 | 200 | 0 |

PPO seed-level mean cost and minimum SKU fill (all five agents retained):

| Pool | Seed | Mean cost | Aggregate fill | Minimum fill |
| --- | ---: | ---: | ---: | ---: |
| validation | 42 | 392,099.50 | 33.69% | 6.35% |
| validation | 43 | 349,358.12 | 58.54% | 8.57% |
| validation | 44 | 360,443.50 | 64.54% | 9.21% |
| validation | 45 | 341,313.00 | 45.27% | 6.35% |
| validation | 46 | 352,199.75 | 55.38% | 34.91% |
| test | 42 | 381,044.50 | 34.34% | 6.49% |
| test | 43 | 341,570.25 | 59.06% | 9.09% |
| test | 44 | 356,065.00 | 64.42% | 9.11% |
| test | 45 | 339,591.75 | 45.14% | 6.49% |
| test | 46 | 338,877.50 | 56.71% | 35.68% |

PPO paired mean cost difference versus each classical policy on identical
episodes (positive means PPO is more expensive). SD is the sample
standard deviation across five agent-seed mean differences, not a
confidence interval.

| Pool | Reference | Mean difference | SD |
| --- | --- | ---: | ---: |
| validation | No order | -104,288.60 | 19,682.90 |
| validation | Order-up-to | 81,870.65 | 19,682.90 |
| validation | Shortage priority | 82,128.77 | 19,682.90 |
| validation | Balanced coverage | 79,228.65 | 19,682.90 |
| test | No order | -101,447.45 | 17,982.12 |
| test | Order-up-to | 84,631.93 | 17,982.12 |
| test | Shortage priority | 84,417.80 | 17,982.12 |
| test | Balanced coverage | 81,889.93 | 17,982.12 |

### Interpretation and limits

- Order-up-to has the lowest final-test mean cost and highest aggregate
  fill. PPO costs 31.72% more and fills
  18.29 percentage points less. Its mean worst-SKU fill is only
  13.37%, with a mean gap of 81.65 percentage points.
  PPO underperforms all three active classical heuristics in cost and
  aggregate fill in both pools; lower purchase spend is not demonstrated
  savings.
- Balanced coverage improves minimum fill and reduces the SKU gap versus
  shortage priority on both pools, with a higher cost. On the test pool it
  does not improve on order-up-to in cost, aggregate fill, minimum fill or
  gap. On validation it improves minimum fill and gap versus order-up-to,
  but costs more and delivers lower aggregate fill. The small no-order
  gap reflects uniformly poor service, not a desirable allocation.
- Zero episode-budget breaches were recorded across 720 distinct
  policy-episode evaluations (360 per split: four classical policies
  times 40, plus five PPO agents times 40). Reported spend and remaining
  budgets reconcile exactly. Daily spending traces are not retained, so
  the artifacts do not independently verify daily-cap compliance.
- These are descriptive results from a synthetic scenario with independent
  SKU demand and fixed costs, budgets and targets. Agent-seed variability is
  not a confidence interval. No statistical superiority, operational
  readiness or real-world savings are established.

### Next research direction

Retain these five policies as comparison references. Consider a new
allocation-aware policy with explicit service objectives and budget
pacing rather than tuning against the held-out results. Predeclare fresh,
disjoint training/validation/test pools and freeze the new configuration
before testing. Both allocation pools have now been examined; neither is
an untouched test set for future tuning. This archival change does not
modify the simulator, trainer or any policy.

## Horizon-paced coverage comparison — 30 December 2026

[PR #59](https://github.com/AvanikDonga/SupplyChainRL/pull/59) introduced
the deterministic paced-coverage heuristic. The five classical policies
were evaluated locally on Python 3.12.16, using the exact source blobs of
merge commit `620ae1bcd98d025f0bbf905b72a0bbae5e344f5d`.
The 30-day three-SKU configuration, targets and daily/episode purchasing
caps (6,000/112,000 synthetic cents) are unchanged from the preceding
allocation experiment. The validation pool contains seeds
5,300,000–5,300,039; the final test uses 5,400,000–5,400,039. Settings
were frozen before final testing. No training, PPO comparison or
hyperparameter selection was performed in these two dispatch-free runs.

### Reproduction and provenance

The source configuration was taken from the verified allocation
validation artifact of run [52699628224](https://github.com/AvanikDonga/SupplyChainRL/actions/runs/52699628224),
excluding the RL action catalog and training seeds. The new five-field
inputs are archived under `examples/`. To reproduce, check out the
source commit above, copy the archived inputs from this documentation
revision and use Python 3.12.16:

```bash
python -m src.budget_policy_eval --input examples/budget-paced-validation.json --include-paced > paced-validation-report.json
python -m src.budget_policy_eval --input examples/budget-paced-test.json --include-paced > paced-test-report.json
```

The following SHA-256 values cover the exact input and CLI output file
bytes, including the trailing newline, not canonical JSON. Each report
was reproduced and compared as parsed JSON. Fixed scenarios have
identical per-SKU demand across policies, and every replayed daily
purchase and remaining episode balance was checked.

| Pool | Input file SHA-256 | Report file SHA-256 |
| --- | --- | --- |
| validation | `c97dcd78ebfd21ebec063dee4eb69577d9cd5369236411877b2f18c01e37d9a4` | `a0e60f3f2aecdaa1004146fb5a3384a8f41ccf40cee3e55ea4b3312a7011eaa9` |
| test | `61146fd426f86fe37abeaa9e2040c76f51f374605cebe60f5d21e3e1b8cd7090` | `7aedaf087e89fe712b6e6dfe1e2ff6d5c0ce750d4a959811193fa86431e73eaf` |

### Cost and allocation outcomes

Mean episode cost is in synthetic cents. Fill is served units divided by
demand units across the 40 matched scenarios per policy and pool. Minimum
and macro fill are the minimum and unweighted mean of SKU fill rates;
gap is the maximum minus minimum in percentage points.

| Pool | Policy | Mean cost | Aggregate fill | SKU A | SKU B | SKU C | Minimum | Macro | Gap (pp) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| validation | No order | 462,799.88 | 7.65% | 6.40% | 8.85% | 8.95% | 6.40% | 8.07% | 2.55 |
| validation | Order-up-to | 276,350.88 | 68.83% | 69.16% | 70.33% | 65.14% | 65.14% | 68.21% | 5.19 |
| validation | Shortage priority | 275,626.88 | 67.23% | 63.83% | 68.38% | 74.61% | 63.83% | 68.94% | 10.78 |
| validation | Balanced coverage | 279,137.75 | 66.83% | 64.69% | 66.79% | 72.86% | 64.69% | 68.11% | 8.16 |
| validation | Paced coverage | 301,302.38 | 62.10% | 60.99% | 60.39% | 68.38% | 60.39% | 63.25% | 7.99 |
| test | No order | 457,566.38 | 7.72% | 6.38% | 9.11% | 8.98% | 6.38% | 8.16% | 2.73 |
| test | Order-up-to | 271,381.00 | 69.43% | 69.42% | 71.33% | 66.01% | 66.01% | 68.92% | 5.32 |
| test | Shortage priority | 270,738.88 | 67.74% | 64.07% | 68.70% | 76.33% | 64.07% | 69.70% | 12.26 |
| test | Balanced coverage | 273,734.75 | 67.45% | 65.01% | 67.49% | 74.23% | 65.01% | 68.91% | 9.22 |
| test | Paced coverage | 295,546.12 | 63.00% | 62.19% | 61.18% | 68.59% | 61.18% | 63.99% | 7.41 |

| Pool | Policy | Mean purchase spend (cents) | Maximum episode spend (cents) | Checked episodes | Daily/episode breaches |
| --- | --- | ---: | ---: | ---: | ---: |
| validation | No order | 0.00 | 0.00 | 40 | 0 / 0 |
| validation | Order-up-to | 111,848.75 | 112,000.00 | 40 | 0 / 0 |
| validation | Shortage priority | 111,861.25 | 112,000.00 | 40 | 0 / 0 |
| validation | Balanced coverage | 111,845.00 | 112,000.00 | 40 | 0 / 0 |
| validation | Paced coverage | 111,821.25 | 112,000.00 | 40 | 0 / 0 |
| test | No order | 0.00 | 0.00 | 40 | 0 / 0 |
| test | Order-up-to | 111,857.50 | 112,000.00 | 40 | 0 / 0 |
| test | Shortage priority | 111,862.50 | 112,000.00 | 40 | 0 / 0 |
| test | Balanced coverage | 111,882.50 | 112,000.00 | 40 | 0 / 0 |
| test | Paced coverage | 111,828.75 | 112,000.00 | 40 | 0 / 0 |

### Interpretation and limits

- Paced coverage costs 9.16% more than shortage priority
  on the final test and fills 6.42 percentage points less
  than order-up-to. It underperforms all three active reference policies
  on cost, aggregate fill and minimum SKU fill in both pools.
- Relative to balanced coverage, paced coverage reduces the final-test
  gap by 1.82 percentage points but also reduces
  minimum fill by 3.83 points. A smaller gap is not evidence
  of better service or a successful allocation. The active policies spend nearly
  the entire episode budget; no procurement savings are demonstrated.
- All 400 policy-episode evaluations (200 per pool) and 12,000 daily
  decisions were replayed with identical reports and zero violations of
  either cap. The per-day traces are not archived in the reports; this is
  a replay check, not an independent operational audit.
- The experiment is descriptive, synthetic and restricted to one fixed
  scenario configuration. The results do not establish statistical
  superiority or operational readiness.

### Next research direction

Retain paced coverage as an opt-in comparison baseline, not the default
policy. A possible next direction is a lead-time and expected-demand-aware
allocation heuristic that considers shortage cost as well as coverage,
with a fresh prespecified validation/test protocol. Both paced pools
have now been examined and are not untouched tests for future tuning.


## Demand- and lead-time-aware allocation comparison — 30 December 2026

[PR #61](https://github.com/AvanikDonga/SupplyChainRL/pull/61) introduced
the sixth classical heuristic. The experiment used the exact source blobs of
merge commit `8cf4b81d4c80a8e1c9350250d6d3a5ea1c605d0e` with Python 3.12.16.
The 30-day three-SKU settings, targets and daily/episode purchasing caps
(6,000/112,000 synthetic cents) are unchanged from the paced study.
Before either run, the configuration and two fresh disjoint seed pools
were frozen: validation 6,300,000–6,300,039 and final test
6,400,000–6,400,039. No training, parameter tuning or policy selection
was performed between pools. Each policy sees the same SKU-specific exogenous
draws at a given seed.

### Reproduction and provenance

The two five-field inputs derive from the previously archived paced
validation and test inputs, differing only in the selected seeds.
To reproduce, check out the source commit above, copy the two inputs from
this documentation revision, and use Python 3.12.16:

```bash
python -m src.budget_policy_eval --input examples/budget-demand-validation.json --include-demand > demand-validation-report.json
python -m src.budget_policy_eval --input examples/budget-demand-test.json --include-demand > demand-test-report.json
```

The SHA-256 values below cover exact file bytes, including trailing
newlines. Each CLI output was reproduced byte for byte in a second run.
All per-day purchasing amounts, remaining balances, matched SKU demand
and report episode totals were independently reconciled in a replay of the
same simulator and policies. Only input fixtures and summary findings
are archived; the CLI outputs and daily trajectories can be reproduced
from the source and fixtures, but are not checked into the repository.

| Pool | Input file SHA-256 | Report file SHA-256 |
| --- | --- | --- |
| validation | `6899f15bbf589defaaffbc5597192300f234d054f6700efbc190399937b3ff8d` | `cd87563a16adf5b3423a40c9c512e149b2ae3da796d51d2980479c9373f82a59` |
| test | `5659b3364df001faee9e8ca563373d1fe9720d57adf984cd64c6462da1794329` | `ea453f8ff86755a3bf6c4c38107c5d4914a4043f5a2b64d57cca8c6f7d84e073` |

### Cost and allocation outcomes

Mean episode cost is in synthetic cents. Fill is served/demand units
aggregated over the 40 matched scenarios per policy and pool. Minimum
and macro fill are the minimum and unweighted mean of SKU fill rates;
gap is maximum minus minimum in percentage points.

| Pool | Policy | Mean cost | Aggregate fill | SKU A | SKU B | SKU C | Minimum | Macro | Gap (pp) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| validation | No order | 457,366.50 | 7.71% | 6.33% | 9.13% | 9.04% | 6.33% | 8.17% | 2.80 |
| validation | Order-up-to | 270,873.38 | 69.50% | 69.80% | 70.61% | 66.64% | 66.64% | 69.02% | 3.97 |
| validation | Shortage priority | 270,756.00 | 67.64% | 63.92% | 68.47% | 76.73% | 63.92% | 69.71% | 12.81 |
| validation | Balanced coverage | 273,617.25 | 67.48% | 65.28% | 67.08% | 74.47% | 65.28% | 68.94% | 9.20 |
| validation | Paced coverage | 296,759.50 | 62.67% | 61.50% | 61.42% | 68.26% | 61.42% | 63.73% | 6.85 |
| validation | Demand-aware | 270,370.88 | 69.51% | 69.59% | 70.59% | 67.32% | 67.32% | 69.17% | 3.27 |
| test | No order | 460,552.75 | 7.68% | 6.37% | 9.05% | 8.89% | 6.37% | 8.10% | 2.68 |
| test | Order-up-to | 274,239.75 | 69.19% | 70.04% | 69.73% | 65.86% | 65.86% | 68.54% | 4.17 |
| test | Shortage priority | 274,091.88 | 67.14% | 63.24% | 68.41% | 75.71% | 63.24% | 69.12% | 12.47 |
| test | Balanced coverage | 276,730.75 | 67.17% | 65.35% | 66.34% | 73.71% | 65.35% | 68.47% | 8.36 |
| test | Paced coverage | 299,167.88 | 62.64% | 62.26% | 60.48% | 67.60% | 60.48% | 63.45% | 7.13 |
| test | Demand-aware | 273,737.12 | 69.21% | 69.77% | 69.92% | 66.35% | 66.35% | 68.68% | 3.57 |

| Pool | Policy | Mean spend (cents) | Max daily spend | Max episode spend | Episodes | Daily/episode breaches |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| validation | No order | 0.00 | 0 | 0 | 40 | 0 / 0 |
| validation | Order-up-to | 111,841.25 | 6,000 | 112,000 | 40 | 0 / 0 |
| validation | Shortage priority | 111,845.00 | 6,000 | 112,000 | 40 | 0 / 0 |
| validation | Balanced coverage | 111,855.00 | 6,000 | 112,000 | 40 | 0 / 0 |
| validation | Paced coverage | 111,835.00 | 4,600 | 112,000 | 40 | 0 / 0 |
| validation | Demand-aware | 111,873.75 | 6,000 | 112,000 | 40 | 0 / 0 |
| test | No order | 0.00 | 0 | 0 | 40 | 0 / 0 |
| test | Order-up-to | 111,827.50 | 6,000 | 112,000 | 40 | 0 / 0 |
| test | Shortage priority | 111,846.25 | 6,000 | 112,000 | 40 | 0 / 0 |
| test | Balanced coverage | 111,882.50 | 6,000 | 112,000 | 40 | 0 / 0 |
| test | Paced coverage | 111,816.25 | 4,600 | 112,000 | 40 | 0 / 0 |
| test | Demand-aware | 111,846.25 | 6,000 | 112,000 | 40 | 0 / 0 |

### Paired cost differences

Demand-aware minus each reference on the same 40 seeds. Negative means
demand-aware costs less. SD is the sample standard deviation of the
per-scenario paired differences, not a confidence interval. Counts
preserve the number of lower, equal and higher costs.

| Pool | Reference | Mean difference (cents) | SD (cents) | Lower | Equal | Higher |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| validation | No order | -186,995.62 | 2,484.82 | 40 | 0 | 0 |
| validation | Order-up-to | -502.50 | 477.38 | 31 | 7 | 2 |
| validation | Shortage priority | -385.12 | 2,494.28 | 23 | 0 | 17 |
| validation | Balanced coverage | -3,246.38 | 1,121.43 | 40 | 0 | 0 |
| validation | Paced coverage | -26,388.62 | 6,188.78 | 40 | 0 | 0 |
| test | No order | -186,815.62 | 2,294.27 | 40 | 0 | 0 |
| test | Order-up-to | -502.62 | 669.03 | 26 | 10 | 4 |
| test | Shortage priority | -354.75 | 2,105.57 | 20 | 1 | 19 |
| test | Balanced coverage | -2,993.62 | 1,152.88 | 40 | 0 | 0 |
| test | Paced coverage | -25,430.75 | 6,152.74 | 40 | 0 | 0 |

### Interpretation and limits

- Demand-aware has the lowest mean cost, highest aggregate fill, highest
  minimum SKU fill among the six policies in both
  pools, but shortage priority retains the highest macro fill (69.12%
  versus 68.68% for demand-aware on the final test). The final-test cost
  is only 0.13% below shortage priority (the next-lowest cost) and 0.18% below order-up-to. Aggregate fill improves
  by just 0.013 percentage points relative to order-up-to, minimum SKU fill
  by 0.48 points and gap declines by 0.60 points relative to that reference.
  These differences are descriptive, not demonstrated statistical
  superiority. In particular, demand-aware is cheaper than shortage priority
  in 20 test scenarios, equal in one, and more expensive in 19.
- All 480 policy-episode evaluations (240 per pool; 14,400 daily decisions)
  respected both purchasing caps on replay. Active policies spend nearly
  all the episode budget, so no procurement savings are demonstrated.
- The mean-demand fluid model simplifies the stochastic inventory system.
  These results are restricted to one fixed synthetic scenario configuration;
  they do not establish operational readiness or real-world cost savings.
  Daily traces are not archived; the replay is a consistency check, not
  an independent operational audit.

### Next research direction

Keep demand-aware as an opt-in comparison reference; do not change the
default policy or claim a broadly superior controller from the small
differences observed here. A robustness study should prespecify multiple
different demand, lead-time, budget and target settings and fresh disjoint
seed pools, then compare cost and service across matched scenarios.
Both new pools have been examined and no longer constitute untouched
tests for future tuning.


## Prespecified seven-profile robustness comparison — 30 December 2026

[PR #63](https://github.com/AvanikDonga/SupplyChainRL/pull/63) froze seven
synthetic configurations and a six-policy comparison protocol before any
of its evaluation scenarios were run. The experiment used exact source
blobs of merge commit `95a69cd26a3b4149692e0f63a1a76876ef42a63a`,
Python 3.12.16 and the unchanged
[protocol fixture](../examples/budget-robustness.json). Validation seeds
7,300,000–7,300,039 and final-test seeds 7,400,000–7,400,039 were used with
no tuning or selection between pools. Within each profile and pool, all six
policies see matched SKU demand and lead-time draws. The profiles share
seed labels but have different settings and are not independent replications;
the reported counts of profile wins are descriptive.

### Reproduction and archived evidence

```bash
python -m src.budget_robustness --input examples/budget-robustness.json --validate-only
python -m src.budget_robustness --input examples/budget-robustness.json --pool validation > robustness-validation.json
python -m src.budget_robustness --input examples/budget-robustness.json --pool test > robustness-test.json
```

Both complete report files were reproduced byte for byte on a second run.
They contain full episode/per-SKU summaries and may be generated locally;
they are not committed because of their size. The compact archive contains:

- [Summary and paired statistics](benchmarks/2026-12-30-robustness/summary.json):
  all 84 profile/pool/policy aggregate rows, per-SKU and macro fill, minimum
  fill, service gaps, purchasing spend and maximum daily/episode spend,
  plus 70 demand-aware-versus-reference paired cost summaries (mean,
  sample SD, and counts lower/equal/higher).
- [Episode metrics](benchmarks/2026-12-30-robustness/episodes.csv):
  3,360 rows with pool/profile/policy/seed, realized total cost, purchase
  spend, maximum daily spend, remaining episode balance, breach counts
  and per-SKU demand/served units. These are selected synthetic metrics,
  not full daily trajectories. All aggregate and paired summary statistics
  were independently recomputed from these compact episode rows.

SHA-256 covers exact file bytes, including trailing newlines:

| File | SHA-256 |
| --- | --- |
| Protocol fixture | `ae60f90a92c351ab0ceb270a703160386c4abafc80aa24949428c620cf64f4c6` |
| Validation CLI report | `62fbe70b1617f9341c538766a22a9056d1096e4a11beb5c37c537540f6570949` |
| Final-test CLI report | `be6b4c263a1c00c9dd94b561a7c3c79f1812617cf971a1310b9f19f95730eb46` |
| Compact episode CSV | `377cffa81f8aed9b075ff8fd77c48a0760383e8b3f36cda60f7654bea94e80a3` |
| Compact summary JSON | `e3a52d3c84333364828cbae846af1b68b4deccf36aec4f1f6c2c3a3711fd027a` |

### Profile-specific results

Cost is mean synthetic cents per episode (lower is better). Fill metrics
are computed over all 40 matched episodes for each policy within a
profile. The demand-aware cost difference compares against the lowest-cost
*other* policy within that profile and pool; negative favors demand-aware.
The references are selected descriptively after observation, not as a
predeclared statistical test. Winners use unrounded metrics.

| Pool | Profile | Demand-aware cost | Best other cost policy | Cost difference (%) | Highest aggregate fill | Highest minimum-SKU fill | Highest macro fill |
| --- | --- | ---: | --- | ---: | --- | --- | --- |
| validation | reference | 276,245.88 | Shortage priority | +0.046% | Demand-aware | Demand-aware | Shortage priority |
| validation | higher_demand | 543,714.88 | Order-up-to | -0.071% | Demand-aware | Shortage priority | Demand-aware |
| validation | volatile_demand | 280,067.25 | Order-up-to | -0.076% | Order-up-to | Balanced coverage | Shortage priority |
| validation | longer_lead | 298,616.12 | Balanced coverage | -1.608% | Order-up-to | Order-up-to | Balanced coverage |
| validation | tight_budget | 318,479.12 | Order-up-to | -0.318% | Order-up-to | Balanced coverage | Shortage priority |
| validation | relaxed_budget | 237,671.25 | Order-up-to | +0.044% | Order-up-to | Demand-aware | Order-up-to |
| validation | combined_stress | 597,357.12 | Shortage priority | -0.019% | Order-up-to | Balanced coverage | Demand-aware |
| test | reference | 273,705.88 | Shortage priority | -0.041% | Demand-aware | Demand-aware | Shortage priority |
| test | higher_demand | 541,329.12 | Order-up-to | -0.061% | Order-up-to | Balanced coverage | Demand-aware |
| test | volatile_demand | 280,453.75 | Order-up-to | -0.030% | Order-up-to | Balanced coverage | Shortage priority |
| test | longer_lead | 298,388.25 | Balanced coverage | -1.700% | Order-up-to | Order-up-to | Balanced coverage |
| test | tight_budget | 315,892.88 | Order-up-to | -0.327% | Order-up-to | Balanced coverage | Shortage priority |
| test | relaxed_budget | 237,101.00 | Order-up-to | -0.509% | Demand-aware | Demand-aware | Demand-aware |
| test | combined_stress | 596,474.62 | Shortage priority | +0.071% | Order-up-to | Balanced coverage | Demand-aware |

The final-test service tradeoffs are shown explicitly below. Values are
pooled unit fill percentages within each profile; the best alternative
may be different for aggregate and minimum-SKU fill.

| Profile | Demand-aware aggregate fill | Best other aggregate fill | Demand-aware minimum fill | Best other minimum fill |
| --- | ---: | ---: | ---: | ---: |
| reference | 69.16% | 69.09% (Order-up-to) | 65.10% | 64.66% (Order-up-to) |
| higher_demand | 48.13% | 48.22% (Order-up-to) | 30.68% | 42.14% (Balanced coverage) |
| volatile_demand | 68.33% | 68.41% (Order-up-to) | 62.78% | 63.11% (Balanced coverage) |
| longer_lead | 60.92% | 61.29% (Order-up-to) | 58.28% | 58.48% (Order-up-to) |
| tight_budget | 58.22% | 59.07% (Order-up-to) | 30.25% | 48.33% (Balanced coverage) |
| relaxed_budget | 81.77% | 81.70% (Order-up-to) | 81.26% | 81.06% (Order-up-to) |
| combined_stress | 35.59% | 35.70% (Order-up-to) | 28.39% | 32.40% (Balanced coverage) |

### Interpretation and limits

- Demand-aware has the lowest mean cost in five of seven validation
  profiles and six of seven final-test profiles. The final-test longest-lead
  configuration shows the largest cost improvement against the cheapest
  alternative: 1.70% below balanced coverage, with lower cost in 33 of 40
  paired episodes. Under combined stress, demand-aware costs about 0.07%
  more than shortage priority and costs more in 25 of 40 paired episodes. Differences in the other cost
  comparisons are small; sample SDs in the archive quantify episode-level
  variability, not confidence intervals.
- On the final test, demand-aware leads aggregate and minimum-SKU fill
  only in the reference and relaxed-budget profiles. Under tight budgets,
  its worst-SKU fill is 18.08 percentage points below balanced coverage;
  under higher demand it is 11.46 points below balanced coverage.
  Cost leadership is not equivalent to service or equity leadership.
  The macro-fill winner also varies by profile.
- Replayed every one of the 3,360 policy-episodes and 100,800 decisions,
  checking exact matched daily demand within each profile, all episode
  totals and both purchasing caps. Zero daily or episode budget violations
  occurred. All maxima are in the compact archive. Per-day trajectories
  are not archived; this is a simulator replay consistency check rather
  than an independent operational audit.
- These are descriptive results on seven fixed, synthetic configurations
  with shared seed labels across profiles, rather than an independent
  sample of real-world settings. The fixed targets were not reoptimized,
  and the combined-stress profile is not a factorial estimate.
  Neither statistical superiority, real-world savings, nor operational
  readiness is established.

### Next research direction

Retain demand-aware as an optional cost-aware baseline. Investigate a
separate, opt-in service-constrained or service-aware allocation rule that
protects the worst-SKU fill under scarce budgets, comparing against both
demand-aware and balanced coverage without sacrificing cost unchecked.
Prespecify its service objective and fresh validation/final-test pools;
none of the prior examined pools, including these robustness pools, is
an untouched test for future tuning. No policy defaults are changed.

## Prespecified seven-policy service robustness comparison — 30 December 2026

This study evaluates the optional `service_aware` allocation introduced in
PR #65, with the fresh protocol prespecified and merged in PR #66. All
seven classical policies are evaluated using the same configurations as the
six-policy robustness study, with no policy or target changes between
validation and final test. Source commit: `03743fd0726649e139aae4f40e6829074046b52e`;
Python 3.12.16; [input](../examples/budget-service-robustness.json).
Validation seeds 8,300,000–8,300,039; final-test seeds 8,400,000–8,400,039.
Both pools are now consumed. These are fresh stochastic draws in known
synthetic scenarios, not previously unseen configurations.

Reproduce the two examined pools using the exact source commit:

```bash
python -m src.budget_robustness --input examples/budget-service-robustness.json --include-service --pool validation > service-validation.json
python -m src.budget_robustness --input examples/budget-service-robustness.json --include-service --pool test > service-test.json
```

The compact [summary JSON](benchmarks/2026-12-30-service-robustness/summary.json)
contains all seven policies' per-profile mean cost and spend, aggregate,
macro and minimum-SKU fill, service gap, per-SKU fill, maximum daily and
episode spend, and matched per-seed cost differences (mean, sample SD,
lower/equal/higher counts) against service-aware. The
[episode CSV](benchmarks/2026-12-30-service-robustness/episodes.csv) preserves
3,920 selected episode records with cost, spend, budget maxima/balance,
breach counts and each SKU's demand/served units. The complete CLI reports
are reproducible, not checked into the repository. All 98 policy/profile/pool
groups were independently reconciled from the compact CSV; sample SDs
are descriptive variability, not confidence intervals.

| File | SHA-256 |
| --- | --- |
| Protocol fixture | `d06875b1906bb2852aae6edc19992b4929406794380632a934e40aaeab3570df` |
| Validation CLI report | `eb57e98e1b682121d5d42913514752ac09e03ce607b4ffd4822333921b0fbe63` |
| Final-test CLI report | `2adcaf3ecc0773e4d596dbf1c5b82f9dec78519fc3f365fc2e2acec8c7aa21ce` |
| Compact episode CSV | `9496381359b306e2b65f17ad12c30905009991a6564d162453ffdac5bd19bb2c` |
| Compact summary JSON | `78b6b3ad64f0b7974cc8841e116cd4247af5733b80132243995f1664fc1cab40` |

### Primary service and cost comparisons

Worst-SKU fill is the minimum of pooled per-SKU served/demand ratios
within a profile, across 40 seeds. Deltas are service-aware minus the
named reference; positive fill (percentage points) and negative cost
(synthetic cents per episode) favor service-aware. All comparisons use
unrounded data; displayed values are rounded.

| Pool | Profile | Service-aware minimum fill | Δ vs demand-aware (pp) | Δ vs balanced (pp) | Δ cost vs demand-aware (cents) | Δ cost vs balanced (cents) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| validation | combined_stress | 33.02% | +4.94 | -0.11 | +9,271.00 | +1,660.25 |
| validation | higher_demand | 40.72% | +9.23 | -1.16 | +6,857.88 | +743.00 |
| validation | longer_lead | 58.26% | -0.80 | -0.07 | -193.75 | -4,955.00 |
| validation | reference | 65.77% | +0.31 | +0.77 | +3,324.75 | +75.50 |
| validation | relaxed_budget | 80.71% | -0.73 | +1.37 | +716.12 | -798.75 |
| validation | tight_budget | 44.55% | +14.32 | -4.76 | +12,925.25 | +4,152.12 |
| validation | volatile_demand | 64.29% | +1.32 | +0.28 | +4,505.38 | +426.38 |
| test | combined_stress | 33.43% | +5.00 | +0.05 | +9,091.88 | +1,733.75 |
| test | higher_demand | 41.58% | +9.71 | -0.67 | +6,976.25 | +354.75 |
| test | longer_lead | 58.82% | -0.92 | +0.45 | -704.75 | -4,444.25 |
| test | reference | 66.39% | +0.16 | +0.37 | +3,370.62 | +287.50 |
| test | relaxed_budget | 81.26% | -1.05 | +0.46 | +277.38 | -1,148.25 |
| test | tight_budget | 45.13% | +11.14 | -5.56 | +12,473.12 | +3,841.12 |
| test | volatile_demand | 67.24% | +2.40 | +0.65 | +4,263.50 | +509.88 |

### Findings and limits

- Service-aware improves minimum-SKU fill versus demand-aware in five of
  seven validation and five of seven final-test profiles. Against balanced
  coverage it improves three validation and five final-test profiles.
  The final-test higher-demand and tight-budget gains versus demand-aware
  are 9.71 and 11.14 percentage points, respectively, with mean cost 1.31%
  and 4.04% higher. Tight-budget minimum fill remains 5.56 points below
  balanced coverage, with cost 1.21% higher. Under higher demand it remains
  0.67 points below balanced coverage.
- Service-aware has the lowest mean cost of all seven policies in the
  longer-lead profile in both pools, but costs more than demand-aware in
  six of seven profiles in each pool. It leads minimum-SKU fill in the
  reference and volatile-demand profiles in both pools, and combined stress
  in final test. It does not universally dominate either reference policy.
- All 3,920 episodes and 117,600 daily portfolio decisions were replayed
  against the same source and frozen input. Matched daily demand, every
  episode's per-SKU and portfolio totals, and both purchasing caps were
  reconciled. Zero daily or episode purchasing-cap breaches occurred.
  Replay verifies simulator consistency rather than independent real-world
  operational performance; full daily traces are not archived.
- The study is descriptive, with identical seed labels across profiles,
  fixed targets, and seven synthetic configurations. Neither statistical
  superiority, operational readiness, nor real-world savings is established.
  Preserve the existing default and all optional comparators. Future
  iterations require another fresh prespecified pool, rather than treating
  these examined seeds as untouched evaluation data.

## Prespecified eight-policy budget-adaptive robustness comparison — 2 January 2027

The [frozen protocol](../examples/budget-adaptive-robustness.json) retained
the seven previous configurations with 39 seeds per pool to satisfy the
existing five-million work-unit guard. Validation used 9,300,000–9,300,038;
final test used 9,400,000–9,400,038. Both disjoint ranges have now been
consumed. No tuning or policy switching occurred between pools.

Source commit: `058f02878a5a04a092cbe53f9f68d3ca39def311`; Python 3.12.16.
These commands reproduce the completed experiment, not a new evaluation:

```bash
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --validate-only
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --pool validation > adaptive-validation.json
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --pool test > adaptive-test.json
```

The [episode archive](benchmarks/2027-01-02-adaptive-robustness/episodes.csv)
and [summary](benchmarks/2027-01-02-adaptive-robustness/summary.json) contain
all eight policies across both pools and all seven profiles. SHA-256:

| Artifact | SHA-256 |
| --- | --- |
| Input fixture | `683c7dd3527549a83b96953c6b3e9d7ef192e0708761ccf7345f191eb486792b` |
| Validation report | `19943eeb937103a29cfccf767839a29d1d22d26e0583665d2cf63ce8d3e4fdba` |
| Test report | `18208977fd5c4361bd78447a045411648d947d5244923d8f652185fa623a8408` |
| Episodes CSV | `71ea2e721bd9e7b2c59053d11944da10afcd63b3158a6a57c78baa42b620bceb` |
| Summary JSON | `e6098a21c5ebd38542e8227b445e93f13f6818a4bbcb13abbc2928777bd28881` |

### Adaptive service, cost and branch frequency

Worst-SKU fill is the minimum pooled per-SKU served/demand ratio.
Deltas are adaptive minus the reference named in each column: B = balanced
coverage, D = demand-aware, S = service-aware. Positive fill (percentage
points) and negative cost (synthetic cents per episode) favor adaptive.
Branch counts include decisions with zero orders. Display values are rounded
from unrounded metrics; a displayed zero need not imply exact equality.

| Pool | Profile | Adaptive worst fill | Fill Δ B (pp) | Fill Δ D (pp) | Fill Δ S (pp) | Cost Δ B (cents) | Cost Δ D (cents) | Cost Δ S (cents) | Balanced decisions | Demand-aware decisions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| validation | combined_stress | 32.84% | +0.00 | +4.62 | +0.22 | +0.00 | +6,970.90 | -1,723.21 | 1053 | 117 |
| validation | higher_demand | 41.62% | +0.00 | +10.53 | +0.86 | +0.00 | +6,348.97 | -965.51 | 1131 | 39 |
| validation | longer_lead | 57.74% | -0.24 | -0.97 | -0.40 | -2,987.18 | +743.72 | +2,059.49 | 1016 | 154 |
| validation | reference | 64.99% | +0.00 | +0.89 | -0.28 | +0.00 | +3,022.56 | -226.54 | 1131 | 39 |
| validation | relaxed_budget | 79.88% | -0.07 | -1.18 | -0.33 | -330.38 | +1,113.21 | +636.41 | 1080 | 90 |
| validation | tight_budget | 49.52% | +0.00 | +17.86 | +4.73 | +0.00 | +8,907.31 | -3,617.95 | 1131 | 39 |
| validation | volatile_demand | 64.65% | +0.07 | +3.87 | -0.26 | -223.97 | +3,260.77 | -483.46 | 1125 | 45 |
| test | combined_stress | 32.98% | +0.00 | +5.07 | -0.57 | +0.00 | +7,194.87 | -1,564.49 | 1053 | 117 |
| test | higher_demand | 41.63% | +0.00 | +10.86 | +0.79 | +0.00 | +6,270.51 | -550.51 | 1131 | 39 |
| test | longer_lead | 58.99% | +0.03 | -1.03 | -0.21 | -2,861.92 | +3,376.41 | +3,446.41 | 1022 | 148 |
| test | reference | 67.31% | +0.00 | +1.77 | -0.57 | +0.00 | +2,774.10 | -61.03 | 1131 | 39 |
| test | relaxed_budget | 81.30% | -0.01 | -1.79 | -0.85 | -502.05 | +961.92 | +518.59 | 1066 | 104 |
| test | tight_budget | 51.49% | +0.00 | +19.18 | +4.94 | +0.00 | +8,525.90 | -3,460.90 | 1131 | 39 |
| test | volatile_demand | 67.11% | +0.00 | +2.55 | -0.45 | -49.49 | +3,744.10 | +409.23 | 1123 | 47 |

### Findings and limits

- Adaptive improves minimum-SKU fill versus demand-aware in five of seven
  profiles in each pool, but at higher mean cost in all seven profiles in
  each pool. In final test, tight budget gains 19.18 percentage points
  versus demand-aware and 4.94 versus service-aware; higher demand gains
  10.86 and 0.79 points respectively. In both profiles adaptive matches
  balanced coverage exactly in cost and worst-SKU fill.
- In final test, adaptive matches balanced coverage on those two metrics
  in combined stress, higher demand, reference and tight budget. Longer
  lead improves worst fill by 0.03 points while lowering cost by 2,861.92
  cents relative to balanced coverage; relaxed budget slightly lowers
  both cost and worst fill. Adaptive does not establish a consistent
  advantage over balanced coverage.
- The balanced branch was selected for 7,667 of 8,190 adaptive decisions
  in validation and 7,657 of 8,190 in final test (93.6% and 93.5%).
  This indicates the heuristic mostly selects scarcity allocation even
  under the relaxed-budget profile; frequency alone does not prove
  optimality or necessity.
- Replay reconciled daily matched demand, episode per-SKU and portfolio
  totals and both purchasing caps for all 4,368 episodes and 131,040
  daily decisions, with zero cap breaches. All 112 pool/profile/policy
  groups were independently reconstructed from the compact CSV, including
  paired differences and branch counts. Full daily traces are not archived.
- These descriptive synthetic comparisons do not establish statistical
  superiority, real-world savings, or production readiness. Shared seed
  labels across profiles do not make profiles independent replications.
  Keep all existing defaults and optional comparators unchanged; future
  work must use fresh prespecified seeds.
