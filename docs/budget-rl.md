# Budget-aware multi-SKU reinforcement learning

The optional Gymnasium environment and Stable-Baselines3 DQN/PPO trainer build on
the shared-budget stochastic simulator and compare with all three
[fixed policies](budget-policy-baselines.md). The example uses synthetic data.

```bash
python -m pip install ".[training]"
python -m src.budget_rl --input examples/budget-rl-training.json --output /tmp/budget-rl-ppo --algorithm ppo --timesteps 1024
# Equivalent installed entry point:
sc-inventory-train --input examples/budget-rl-training.json --output /tmp/budget-rl-dqn --algorithm dqn --timesteps 1024
```

Use a new output directory for each run. It contains a local model.zip and
results.json, including inputs, seed sets, action catalog, configuration, actual
training steps, matched episode totals and per-SKU metrics. The saved model is
reloaded before deterministic held-out evaluation. Do not commit checkpoints.
The agent seed controls training randomness; the explicit, disjoint scenario
seed pools control demand and lead-time scenarios. Training samples from its
pool on reset; evaluation uses each held-out scenario once per policy. Avoid
selecting hyperparameters based on this evaluation set.

The agent chooses from at most 256 explicit joint requests, including zero
orders. Columns are sorted by SKU ID. Before placing orders, requests are clipped
to inventory-position limits and both purchasing budgets, including fixed order
fees. This greedy projection uses ascending SKU ID priority, which can favor
earlier identifiers when funds run out; the catalog is not an exhaustive action
space. The report counts projected action steps. All resulting actions are
validated by the exact integer simulator.

Observations contain normalized day, remaining episode budget, each SKU's
on-hand inventory and pending receipts grouped by days until arrival. No seed
or future sampled demand/lead time is exposed. The reward is negative total
cost in cents divided by 100. This is a CPU training smoke/research workflow,
not an assertion that DQN or PPO outperforms the heuristics or is safe for
live procurement. Realistic calibration and independent multi-run evaluation
remain necessary.

## Repeatable multi-seed benchmark

Train both algorithms using the same 2–5 distinct agent seeds and the same
explicit scenario pools. The benchmark saves each checkpoint and report in
algorithm/agent-seed subdirectories and writes a summary.json only after all
runs succeed. Use a fresh output directory; a failed run may leave partial
artifacts, and should be restarted in a new directory.

```bash
sc-inventory-benchmark --input examples/budget-rl-training.json --output /tmp/budget-study --agent-seeds 42 43 44 --timesteps 1024
# Alternatively: python -m src.budget_rl_benchmark with the same arguments.
```

The summary records mean and sample standard deviation across independent agent
training seeds for cost, spending, fill rate and projected action steps. Null
fill rates are excluded and the number of defined runs is reported. Each run
also has a scenario-paired cost difference against each fixed heuristic; the
summary compares PPO minus DQN mean cost for the same agent seed. Negative
cost differences favor the first policy named. Agent-seed pairing does not
imply that the algorithms consume identical random draws. Variability is
conditional on the fixed evaluation set, not a confidence interval. Training
work is capped at 500,000 total steps, accounting for rollout rounding, and
each individual training run remains subject to its existing limits.
Do not choose a winning model or tune parameters on the held-out test set.

Open `summary.json` in the local [budget dashboard](dashboard.md#budget-policy-comparison-development-preview)
to compare agent-seed variability and fixed policy outcomes without uploading
the file. The dashboard does not train or load models; it reads aggregate
run rows and cannot verify learned episode outcomes from the summary alone.


## Fixed research study (30-day synthetic scenario)

The **Budget-constrained inventory RL study** workflow is manual-only. It
trains on the same fixed 30-day three-SKU synthetic scenario in two bounded
CPU profiles. Each SKU has independent weighted daily demand and varied
lead times, holding/shortage costs, fixed purchase fees, and some initial
stock or receipts. The daily purchasing cap is 6,000 cents; the episode cap
is 112,000 cents. The explicit catalog has 27 joint requests.

| Profile | Agent seeds per algorithm | Steps per run | Total requested steps |
|---|---:|---:|---:|
| preview | 2 | 1,024 | 4,096 |
| research | 5 | 8,192 | 81,920 |

Both profiles use the same 32 training and 40 disjoint evaluation scenarios,
and identical baseline targets. The larger profile is not an independent
test of a model selected from the preview; do not use these evaluation
results for tuning or infer real-world service guarantees. Inspect the
exact scenario and settings without optional dependencies or training:

```bash
sc-inventory-study --profile preview --plan-only
# After installing training dependencies:
sc-inventory-study --profile preview --output /tmp/budget-study-preview
# Source equivalent: python -m src.budget_rl_study --profile preview --output /tmp/budget-study-preview
```

A successful run produces a manifest with the canonical input SHA-256,
profile, agent/scenario seeds, requested and actual steps and summary path.
The benchmark summary and each run's results.json can be opened in the
dashboard. Checkpoints remain local. The manually dispatched GitHub workflow
uploads only the synthetic JSON metrics and manifest, dependency versions
and exact source commit, retained for 14 days. No training is initiated
by pull requests or pushes through this workflow; existing small CI smoke
tests remain separate. No full-profile performance measurements are claimed
until the study actually runs.

See the [archived 28 December 2026 results](budget-study-results.md) for measured
cost, service level, and action projection diagnostics from both profiles.

## Controlled affordable action catalog experiment

The opt-in `affordable` variant filters joint requests whose total purchase
cost, including fixed fees only for positive orders, exceeds the smaller of
the configured daily cap and initial episode cap. It preserves the original
order of retained actions and the zero-order request. For the fixed study,
this reduces the catalog from 27 to 11 actions. It is a static filter, not
state-dependent masking: remaining budget and inventory-position limits can
still require projection during an episode. The subset also removes some
projected orders that were reachable with the original catalog; therefore
the policy classes differ. Lower projection frequency or cost is a hypothesis,
not a guaranteed improvement.

The default `full` variant with `original` evaluation set preserves the exact
historical input hash. The new variant refuses to run on the original set,
which has already been examined. Two disjoint catalog experiment pools each contain 40
evaluation seeds: `catalog_validation` starts at 2,400,000 and
`catalog_test` starts at 2,500,000. Neither overlaps the original evaluation
pool or the existing 32 training seeds. Training uses the same scenario pool,
agent seeds, simulator, reward, hyperparameters and step profile for both
catalogs. The only differing input between variants on a given pool is the
explicit action list.

For controlled CPU comparisons, the manual budget study and training-smoke CI
use Python 3.12.16 on Ubuntu 26.04 and the exact package versions in
`requirements-budget-study.txt`, captured from the full-catalog preview run
52349850852. The installer uses a fresh virtual environment, fetches the
pinned CPU PyTorch wheel from the official CPU index, checks dependency
compatibility and rejects any difference from the recorded freeze. General
package extras and the separate research workflow remain flexible. Package
version pins reduce dependency drift; they do not guarantee bitwise equality
across runner images, hardware or operating systems.

For a matching local Linux x86-64 CPU run with Python 3.12.16, create a fresh
environment and activate it before using the source CLI:

```bash
bash scripts/install_budget_study_env.sh .venv
source .venv/bin/activate
```

To reproduce the recorded December 29 research-profile experiment, use both
catalogs on each of the existing evaluation pools, with fresh output directories:

```bash
python -m src.budget_rl_study --profile research --action-variant full --evaluation-set catalog_validation --output runs/full-validation
python -m src.budget_rl_study --profile research --action-variant affordable --evaluation-set catalog_validation --output runs/affordable-validation
python -m src.budget_rl_study --profile research --action-variant full --evaluation-set catalog_test --output runs/full-test
python -m src.budget_rl_study --profile research --action-variant affordable --evaluation-set catalog_test --output runs/affordable-test
```

These runs reproduce a completed experiment, not a new independent holdout:
both named pools have already been examined. For future tuning and final
evaluation, define fresh disjoint scenario pools before running experiments,
freeze the selected settings before final testing, and do not select
hyperparameters or a winning seed on the final test pool.
The manual workflow exposes the same choices. An affordable run with the
original pool fails before training dependencies are installed. The plan
and manifest identify the variant, split, catalog size and exact input hash;
individual reports retain the action catalog. Compare matched-seed costs,
fill rates, projection frequency and per-SKU allocation in the run reports.
This experiment does not introduce a distinct checkpoint-selection procedure.
See the [29 December 2026 matched catalog results](budget-study-results.md#controlled-action-catalog-comparison--29-december-2026)
for validation and independent test measurements, provenance and limitations.

## State-aware action representative mask (development preview)

The existing greedy projection can map several request indices to the same
executable order vector. The new `canonical_action_mask` helper evaluates
the valid request catalog against the current portfolio state and returns
one Boolean per original index. It retains exactly one representative of
each distinct projected vector: prefer a request that already executes
unchanged; otherwise retain the first index in catalog order. In particular,
the explicit zero-order request remains available even when every paid order
projects to zero. Free orders may still be feasible with zero budget.

The Gymnasium adapter exposes this mask through `action_masks()` before
each decision. The mask changes with inventory position and remaining budget;
it never changes the action-space size, reorders indices, samples demand,
or advances the simulator. It removes aliases without removing reachable
projected orders. Some representatives still require projection if no exact
request exists. The ordinary `step()` behavior and exact simulator budget
checks are unchanged.

The standard SB3 DQN and PPO do not consume this mask, and remain the
unchanged default training and comparison options.

### Opt-in Maskable PPO trainer

Install the separate optional extra with `python -m pip install '.[masked-training]'`.
For a matching locked CPU environment, first run the study installer above,
then install the matching contribution package without changing the original
dependency pins:

```bash
python -m pip install --no-deps --index-url https://pypi.org/simple sb3-contrib==2.9.2
python -m pip check
```

From the repository root, use a fresh input JSON with disjoint training and
evaluation scenario seeds and an unused output directory. The locked setup
installs dependencies only, so use the source module rather than the console
entry point:

```bash
python -m src.budget_rl --algorithm maskable_ppo --input my-fresh-scenarios.json --output runs/masked --timesteps 1024
```

If you installed the project itself using the optional extra instead, the
`sc-inventory-train` console entry point accepts the same arguments.

Maskable PPO uses the same PPO network and rollout settings, reward, original
action indices and projection rules. During training the policy consumes the
environment's mask; evaluation reloads the saved checkpoint and supplies a
fresh mask for each deterministic decision. Any unavailable action during
evaluation fails the run. The JSON report identifies the mask semantics as
`canonical_projected_orders_v1` and records the number of available actions
at each evaluated decision. The standard DQN/PPO reports are unchanged.
Masked reports are supported by the standalone training CLI and the opt-in
three-algorithm benchmark below, not the existing dashboard comparison schema.

This is an integration and smoke-test milestone, not evidence of better
policy performance. A controlled comparison should use newly defined
disjoint validation and final test pools and matched budgets and training
steps; freeze settings before evaluating the final pool.


### Controlled three-algorithm comparison

Use the full 27-request catalog for all three algorithms so masking changes
only policy action selection, not the reachable projected orders. The
opt-in study reuses the synthetic three-SKU, 30-day task and defines new
scenario pools before any full experiment:

| Pool | Seeds | Count |
|---|---|---:|
| Training | 3200000–3200031 | 32 |
| Validation | 3300000–3300039 | 40 |
| Final test | 3400000–3400039 | 40 |

These pools are disjoint from each other and earlier fixed study pools.
All algorithms and agent seeds share the same scenario input per split;
all three policies are trained with matched requested and actual steps
(128-step multiples). Agent seeds and baseline policies stay fixed.
The preview profile uses 6,144 total steps; research uses 122,880.
Preview and research on the same pool are not independent evaluations.
Use validation for diagnostics, freeze the research profile and settings
before final testing, and do not select a winning seed or tune on the test pool.

From the repository root in the locked CPU environment with the pinned
Maskable PPO extension installed as above:

```bash
python -m src.budget_rl_study --include-maskable-ppo --evaluation-set mask_validation --profile research --plan-only
python -m src.budget_rl_study --include-maskable-ppo --evaluation-set mask_validation --profile research --output runs/mask-validation
# After freezing the settings, evaluate the final pool:
python -m src.budget_rl_study --include-maskable-ppo --evaluation-set mask_test --profile research --output runs/mask-test
```

The manual Budget-constrained inventory RL study workflow exposes the same
choices: enable `include_maskable_ppo`, retain `full`, then choose a mask
pool and profile. Invalid combinations fail before dependency installation.
The workflow retains only synthetic reports, dependency versions and source
commit, not checkpoints. The ordinary workflow defaults, historical inputs
and two-algorithm schema remain unchanged.

The opt-in v2 summary includes per-agent and aggregate cost, fill rate,
purchase spend, episode budget utilization (mean spend divided by the initial
episode cap; undefined for zero cap), projected-step rate (mean projected
steps divided by episode horizon), and mean available actions for Maskable PPO.
Pairwise cost differences use matched agent seeds; a negative difference
favors the first policy named. Standard deviations describe agent-seed
variability conditional on fixed episodes, not confidence intervals.
The existing dashboard accepts v1 only; read v2 JSON directly for now.
The completed [29 December 2026 Maskable PPO comparison](budget-study-results.md#state-aware-maskable-ppo-comparison--29-december-2026) records the measured validation and final test results, provenance and limitations. These pools have now been examined and are not fresh holdouts for future tuning. The generic benchmark accepts arbitrary valid input catalogs; the full 27-action requirement applies only to the controlled study wrapper.

## Optional balanced-coverage baseline

The classical comparison CLI supports a fourth policy, `balanced_coverage`,
without changing the default three-policy v1 report:

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json --include-balanced
```

The policy uses only current on-hand stock, outstanding receipts, fixed
targets and the smaller of the daily and remaining episode purchase budgets.
It progressively raises relative target coverage: in each phase, consider
SKUs with an unfilled order gap and an affordable next unit, then find the
highest affordable common threshold on an integer grid of one million levels
plus zero. Required quantities round up so reachable targets actually meet
the tested threshold, subject to per-SKU order and inventory-position limits.
At the next unaffordable grid point, distribute at most one additional unit
per candidate by lowest post-allocation position/target ratio, breaking ties
by higher unit shortage cost then SKU ID. Recompute the threshold for the
remaining affordable SKUs. Each phase fills a gap or makes at least one
candidate unaffordable, so there are at most as many phases as SKUs; the
search is independent of unit quantities and budget size. A zero target
cannot receive an order, and a fixed fee is charged only once per SKU/day.
The policy is a deterministic heuristic, not a proof of optimal allocation.

This is a stock-coverage proxy, not a guarantee of balanced realized service.
It does not forecast demand or optimize episode spending, shortage cost,
lead-time risk, or terminal inventory. It may distribute purchases away
from SKUs with higher shortage costs, and the common threshold is limited
by integer rounding and order fees. Compare measured costs and service
before drawing conclusions.

The opt-in v2 classical report adds per-SKU fill rates (total served divided
by total demand across matched evaluation episodes), their minimum,
unweighted macro average, and max-minus-min gap. SKUs with zero demand
have null rates and are excluded from these three aggregates; all three
are null if no SKU has demand. Aggregate demand-weighted fill and all
existing episode fields remain. The default CLI, API, RL training and
historical benchmarks continue using the v1 policies and report format.
The dashboard is not a v2 viewer; inspect the JSON directly.

### Follow-up controlled allocation study

The controlled same-scenario comparison reserved training scenarios
4,200,000–4,200,031, validation scenarios 4,300,000–4,300,039 and final
test scenarios 4,400,000–4,400,039. These are separate from the previous
study pools. The experiment has now been completed on both pools. Freeze policy settings, targets, simulator
costs and budgets before final testing; use five matched agent seeds
(42–46) and 8,192 actual steps per learned model for the PPO reference.
Compare the three existing classical policies, balanced coverage and PPO
on identical evaluation episodes. Report mean episode cost, aggregate
fill, per-SKU fill, minimum/macro fill, gap and budget compliance. Inspect
validation results before any tuning and use the test pool only after
freezing the selected configuration. Do not treat previously examined
pools as fresh evidence. A smaller service gap alone is not success if
all SKUs are poorly served; assess the cost and minimum-fill trade-off.

With the reserved allocation protocol, use the same fixed CPU environment
as the standard PPO study (no masked extension). Generate and inspect the
plans without accessing episode outcomes:

```bash
python -m src.budget_rl_study --profile research --allocation-study --evaluation-set allocation_validation --plan-only
python -m src.budget_rl_study --profile research --allocation-study --evaluation-set allocation_test --plan-only
```

To reproduce the recorded validation dispatch, run with `--output runs/allocation-validation`
in place of `--plan-only`. The research profile trains only PPO (five agents,
40,960 total steps); the preview profile is a smaller validation execution check and is
rejected for the final test pool. The full catalog,
purchasing limits, targets and PPO training procedure are unchanged. The
four classical policies are evaluated once on the same 40 scenarios per
dispatch. In the workflow, enable `allocation_study`, retain `full`, leave
`include_maskable_ppo` disabled, and select `allocation_validation`.
The choices are mutually exclusive with other study pools. The final `allocation_test` dispatch used the same frozen settings. Both
pools have already been examined: rerunning them reproduces the experiment,
not a new independent test. See the [30 December 2026 allocation results](budget-study-results.md#controlled-five-policy-allocation-study--30-december-2026)
for measured results, provenance and limitations.

Allocation manifests use schema v3; the summary has its own kind,
`budget_inventory_allocation_benchmark` (schema v1). PPO metrics are computed
from each agent's episodes before averaging across seeds, including
minimum/macro SKU fill and service gap; a minimum of averaged SKU rates is
not the same statistic as the mean of per-agent minima. Paired cost
differences use identical evaluation scenario seeds, including the balanced
baseline. The benchmark rejects mismatched training provenance, baseline
reports, per-SKU demand, or inconsistent episode budgets. Maximum episode
purchase spend and the number of checked episodes are reported; daily
spending traces are not retained, so the report does not independently
verify the daily cap. Only metrics and provenance are uploaded by the
workflow, not checkpoints. The existing dashboard does not parse this
new report kind. Historical benchmark and manifest formats remain unchanged.

## Optional horizon-paced coverage baseline

The classical policy comparison supports an opt-in fifth heuristic,
`paced_coverage`, alongside the four earlier policies:

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json --include-paced
```

The policy retains balanced coverage's relative-target allocation and
deterministic tie breaking, but uses a time-dependent spending allowance.
For each SKU with a positive target and order cap, its last potentially
useful order day is the horizon minus the shortest supported lead time.
An actionable gap is positive, still within its order deadline, and
can afford its first unit (including the fee) under the hard budgets.
Let D be the number of decision days remaining through the earliest
last order day among actionable gaps. The policy caps joint purchase spend at
the minimum of the daily cap, remaining episode budget and ceiling of
remaining episode budget divided by D. Unspent episode funds enter the
following day's allowance; unused daily limits do not roll over.
After a SKU's last potentially useful order day, its order gap is zero.
If no actionable gaps remain, the joint order is zero. Gaps on their last
possible order day are balanced first, then later gaps share any remaining
allowance. The policy does not guarantee that all urgent gaps can be filled.

The policy uses the known distribution support, inventory position,
targets and current budgets, not sampled future outcomes. The same
integer allocation routine enforces order caps and fixed fees, including
zero-cost orders. Compared with unpaced coverage, the allowance may
delay useful orders or leave money unused when fixed fees or late
deliveries make purchases unattractive. An order placed before its
deadline can still arrive late if its sampled lead time is longer than
the minimum. This is a budget-pacing and service-coverage heuristic,
not a guarantee of better service, spend utilization or optimal cost.

The flag implies the balanced comparison and produces schema v3 with
the same SKU service metrics as v2. Existing v1/v2 reports, policies,
API defaults, training studies and dashboard behavior are unchanged.
Read v3 JSON directly; it is not supported by the existing dashboard. The
shared [simulation-work limit](budget-policy-baselines.md#input-and-output)
counts both progressive allocation policies in this mode.

The completed controlled comparison used validation
seeds 5,300,000–5,300,039 and final test seeds 5,400,000–5,400,039,
separate from the prior allocation and mask pools. The five classical
policies require no training; use the same 30-day three-SKU configuration,
targets and budgets as the previous allocation experiment. Compare cost,
aggregate and worst-SKU fill, macro fill, gap, purchase spend and budget
compliance on matched episodes. Freeze settings before final testing.
Both pools have now been examined. Reruns reproduce the recorded experiment,
not a fresh holdout. See the [30 December 2026 paced coverage results](budget-study-results.md#horizon-paced-coverage-comparison--30-december-2026)
for exact input files, metrics, provenance and limitations.

## Optional demand- and lead-time-aware allocation baseline

The classical comparison additionally supports `demand_aware`, a sixth
opt-in heuristic:

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json --include-demand
```

For each SKU with a positive fixed-target gap, project the remaining days
with weighted mean daily demand, actual on-hand stock and dated committed
receipts, assuming no further orders. For each possible lead time, estimate
the units a batch could serve as the minimum of its quantity and the
projected cumulative lost units from its arrival day through the horizon.
An arrival after the horizon contributes zero. Weight these capped
shortage reductions by the full lead-time distribution and multiply by the
unit shortage cost. Subtract unit purchase costs and the fixed order fee
to obtain a forecast net benefit.

Candidate quantities are capped by the same target gap, SKU order cap and
inventory-position limit as the earlier policies. The forecast gross
benefit is concave in batch size, so a binary search finds the last unit
with strictly positive marginal benefit after unit purchase cost.
Skip batches whose net benefit after the fixed fee is nonpositive.
Rank feasible batches by positive net benefit per purchasing cent (free,
beneficial batches first), then absolute net benefit, then ascending SKU ID.
After each purchase, recompute other batches' affordable quantities and
net benefits using the remaining minimum of daily and episode funds.
Each SKU is selected at most once per decision. Exact integer-scaled demand
and benefit arithmetic and rational ranking avoid floating-point ties.

The mean-demand projection is an approximation, not an expectation over
all stochastic demand trajectories. It ignores holding costs, future
replenishment decisions and the opportunity cost of spending scarce
episode funds today. A fixed target can still restrict useful orders when
late receipts occupy inventory position. A further limitation is greedy
batch ranking rather than a globally optimal joint allocation. This
heuristic makes no claim of cost or service improvement. It observes no
sampled current/future demand or lead time.

The flag implies all five previous policies and returns schema v4 with the
same per-SKU service metrics as v3. Schemas v1–v3 and API, dashboard and
trainer defaults remain unchanged; the existing dashboard does not consume
v4. The work estimate adds the fluid projections, lead-time weighted
binary search and repeated ranking passes to the prior five-policy bound.

The completed controlled comparison used validation seeds
6,300,000–6,300,039 and final-test seeds 6,400,000–6,400,039, with the same
synthetic 30-day three-SKU settings and budgets as the paced study.
[Results, exact reproduction inputs and limitations](budget-study-results.md#demand--and-lead-time-aware-allocation-comparison--30-december-2026)
show the lowest mean cost and highest aggregate and minimum-SKU fill among
all six policies in both pools, but the gains over order-up-to are small.
Shortage priority has higher macro fill (69.12% versus 68.68% for
demand-aware on the final test). Both pools are now consumed; reruns reproduce
the experiment rather than provide fresh tests. The default remains unchanged;
the single-setting comparison alone does not establish broader robustness.

## Prespecified multi-configuration robustness benchmark

The [robustness protocol](../examples/budget-robustness.json) fixed seven
synthetic configurations before any of their evaluation scenarios were run.
It extends the single-setting demand-aware study without changing the six
classical policies or their targets. Every profile uses the same three SKU
identifiers, 30-day horizon, starting inventory and dated receipts, order
limits, costs and fixed targets as the demand-aware study unless a
distribution or budget is changed as described below.

| Profile | Changes versus reference |
| --- | --- |
| reference | Original demand/lead-time distributions; daily/episode caps 6,000/112,000 synthetic cents |
| higher_demand | Add two units to each daily demand outcome, preserving weights |
| volatile_demand | Mean-preserving demand spread: A outcomes 0/6/13, B 0/4/8, C 0/1/7, each weighted 1/2/1 |
| longer_lead | Add two days to every lead-time outcome, preserving weights |
| tight_budget | Caps 4,500/84,000 synthetic cents (25% lower) |
| relaxed_budget | Caps 7,500/140,000 synthetic cents (25% higher) |
| combined_stress | Volatile demand plus two units per outcome, longer lead times and tighter budgets |

The completed benchmark used validation seeds 7,300,000–7,300,039 and
final-test seeds 7,400,000–7,400,039, both disjoint from the previous studies.
All six classical policies used the same 40 seeds within each profile and pool.
The seed labels are also shared across profiles, but the profiles are
different distributions/configurations; do not count them as independent
replications or pool their costs as a single performance claim. The
combined stress profile is not a factorial decomposition of effects.
The fixed targets intentionally are not reoptimized for each setting and
may favor or restrict some policies.

Validate the entire two-pool protocol without evaluating either pool:

```bash
python -m src.budget_robustness --input examples/budget-robustness.json --validate-only
```

Reproduce one already examined pool at a time using the source commit
and frozen fixture specified in the results archive:

```bash
python -m src.budget_robustness --input examples/budget-robustness.json --pool validation > robustness-validation.json
python -m src.budget_robustness --input examples/budget-robustness.json --pool test > robustness-test.json
```

The runner accepts exactly two named seed pools and 1–8 profile objects,
each with the four usual comparison fields other than seeds. It rejects
duplicate or overlapping seeds, invalid SKU/budget/target inputs, differing
SKU sets or horizons across profiles, and excessive per-profile simulation
work in either pool before evaluating any policy. Each pool allows at most
40 seeds. The existing per-profile five-million work-unit estimate applies,
so at most eight such bounded comparisons run in a single invocation.
The outer report has schema version 1 and kind
`budget_robustness_comparison`, with the selected pool and seeds, and each
named profile stores its configuration and the unchanged schema-v4
six-policy comparison. This is a separate offline study format, not an
API or dashboard schema.

The completed evaluation comprises 1,680 policy-episodes per pool
(3,360 total; 100,800 daily decisions). After PR #63 was reviewed and merged,
validation and final test were run with the same configuration and no
tuning between runs. All seven profile results are reported separately:
mean episode cost, paired per-seed cost differences and sample variability,
aggregate fill, worst-SKU fill, macro fill, SKU service gap and spend.
Maximum daily and episode spend and matched demand were reconciled using
replay; the report itself preserves episode totals rather than per-day
traces. These are synthetic sensitivity tests rather
than evidence of real-world cost savings, statistical superiority, or
operational readiness.

The completed [robustness results and compact episode archive](budget-study-results.md#prespecified-seven-profile-robustness-comparison--30-december-2026)
cover all seven configurations and both pools. Demand-aware has the lowest
mean cost in six final-test profiles, but reference and relaxed budget
are the only final-test profiles where it also leads aggregate and minimum
SKU fill; balanced coverage substantially improves minimum SKU fill over
demand-aware under tight budgets and higher demand. All 100,800 replayed
decisions respected both purchasing caps. Both robustness seed pools are
now consumed. Reruns reproduce the completed experiment; they are not fresh
holdouts. Existing defaults remain unchanged.

## Optional service-aware allocation baseline

The seventh classical policy, `service_aware`, is opt-in:

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json --include-service
```

It uses the demand-aware fluid projection with dated receipts, full
lead-time weights and mean daily demand. Its economic candidate cap is
unchanged: marginal expected shortage-cost reduction must exceed unit
purchase cost, with positive total forecast value after the one-time fee.
For a candidate order quantity, projected SKU fill is the no-order
forecast served quantity plus lead-weighted forecast shortage reduction
from that order, divided by remaining-horizon mean demand. Exact scaled
integers and rational comparisons are used. This is forecast service for
the remaining horizon, not historical realized SKU fill or a guarantee of
a service level. It does not observe any sampled future outcomes.

Each decision first handles all beneficial fully free orders. For other
SKUs that can afford a profitable order under the current joint budget,
binary search finds the smallest positive-net-benefit batch (including
the fee). In ascending forecast no-order fill, with ties by SKU ID,
reserve the minimum worthwhile batch when it fits the remaining funds.
For zero unit cost, the entire economically useful cap is reserved for
the same fee. An unaffordable minimum batch is skipped.

Share remaining funds among already selected SKUs with affordable useful
incremental orders, ranked by projected fill after reservation (lowest
first, then SKU ID). Each receives at most the floor of remaining funds
divided by the number of SKUs left in that pass, subject to its cap.
Recompute the share after every allocation. Finally, rerank those SKUs
by projected fill after sharing and use any remaining funds for additional
economically useful units. The already charged fixed fee is not charged
again for an increment on the same day. The reservation, sharing and
residual passes are bounded by SKU count and the quantity searches by
the logarithm of the inventory limit; no unit-by-unit search is used.

The total daily action still honors the fixed target gap, SKU order cap,
inventory position cap, and both purchasing budgets. The reservation
step favors low expected service, but can spend more on low-value-per-cent
purchases than demand-aware, and every batch must be profitable under the
same simplified forecast. It may skip an expensive fee or unprofitable
SKU, leave cash unused or favor service to some items at the expense of
others. Holding costs, future orders and the opportunity cost of spending
episode budget today remain outside the economic forecast. Neither a hard
minimum fill rate nor superior cost or service is guaranteed.

The `--include-service` flag implies all six existing policies and produces
schema v5 with the same service metrics as v4. The separate robustness
runner supports the same opt-in flag: default outer schema v1 and inner
schema v4 remain unchanged; opt-in produces outer v2 and inner v5.
The work bound includes the separate service-aware fluid projection,
quantity searches and bounded allocation passes, and validates both selected
and unselected robustness seed pools before simulation.

The completed study below used a separate two-pool robustness fixture with
disjoint seed ranges and frozen configurations. The seven-profile fixture
from PR #63 is also consumed; its opt-in preflight can validate work limits
but must not be treated as a fresh holdout. Existing trainer, dashboard
and API defaults remain unchanged.

### Prespecified seven-policy service robustness study (completed)

The [service robustness protocol](../examples/budget-service-robustness.json)
froze the seven configurations of the earlier robustness study unchanged,
including all targets, distributions, initial receipts and budgets. Only
its seed pools differed: validation 8,300,000–8,300,039 and final test
8,400,000–8,400,039. Both ranges were unused for this study at
prespecification and are now consumed. All seven policies were fixed
before either pool was run; no tuning or target optimization occurred
between pools. The initial six-policy robustness outcomes motivated the
new heuristic, so the study provided fresh stochastic draws on known
synthetic configurations, not a test on previously unseen scenarios.

Preflight the frozen fixture without evaluating any episodes:

```bash
python -m src.budget_robustness --input examples/budget-service-robustness.json --include-service --validate-only
```

To reproduce the completed study, use the exact source commit specified
in the results archive and the following commands. These runs reproduce
already examined seed pools; they are not fresh validation or held-out
tests for future policy changes.

```bash
python -m src.budget_robustness --input examples/budget-service-robustness.json --include-service --pool validation > service-validation.json
python -m src.budget_robustness --input examples/budget-service-robustness.json --include-service --pool test > service-test.json
```

The study evaluated 1,960 policy-episodes per pool (3,920 total, 117,600
daily portfolio decisions), using aligned seeds across policies within
each profile. The primary service measure was worst-SKU fill (minimum of
the pooled per-SKU served/demand ratios). The study compared service-aware
against balanced coverage and demand-aware using absolute percentage-point
changes in this measure and mean episode cost differences. The archive
reports each profile and both pools separately, including all seven
policies' mean cost, aggregate and macro fill, worst-SKU fill, service
gap, purchase spend and paired per-seed cost differences and sample
variability. All decisions were replayed to check both purchasing caps,
demand matching and report reconciliation. Both favorable and unfavorable
outcomes are reported; no policy switch occurred based on validation.
Do not treat the profiles as independent replications or claim real-world
savings or statistical superiority from this study. Exact input/source
provenance, compact episode-level data and summary metrics are archived.
The existing defaults remain unchanged.

The completed [seven-policy results](budget-study-results.md#prespecified-seven-policy-service-robustness-comparison--30-december-2026)
compare both now-consumed pools; service-aware improves final-test worst-SKU
fill versus demand-aware in five of seven profiles, with the largest gain
under tight budgets, but remains below balanced coverage there and has
higher cost. All 117,600 replayed decisions respected both purchasing caps.
The release source manifest includes the two archive files; no default
policy or release behavior changes are made.

## Optional budget-adaptive allocation baseline

The eighth classical policy, `budget_adaptive`, is opt-in:

```bash
python -m src.budget_policy_eval --input examples/budget-policy-comparison.json --include-adaptive
```

At each decision, estimate remaining episode purchasing needs using known
mean demand from the current day through the horizon. For each SKU with
positive mean demand, positive target and order cap, and at least one
possible timely arrival, subtract current stock and committed receipts
due within the horizon from mean remaining demand. Round any positive
deficit up to whole units, multiply by unit purchase cost and add one
fixed fee for that SKU. Sum the resulting synthetic-cents estimates.

When remaining episode purchasing funds are strictly below this estimate,
use balanced relative-target coverage within the current daily and
episode purchasing caps, excluding zero-demand SKUs and orders whose
shortest possible lead time is too late. The estimate includes SKUs with
future replenishment need even when today's target gap is zero. Otherwise
(including equality), use the unchanged demand-aware allocation with its
economic benefit gate. Recompute the choice at each observation. Neither
branch has access to sampled future demand or lead times.

This is a deterministic switching heuristic, not a trained policy or a
guaranteed service constraint. The remaining-spend proxy pools existing
and timely committed inventory without modeling receipt timing within the
horizon, assumes only one future fixed fee per SKU, ignores ordering
capacity in the spend estimate and does not charge holding costs. It is
not the exact future spending requirement or an optimal allocation. The
scarcity branch prioritizes relative target coverage rather than projected
fill or economic benefit and may buy economically unfavorable units or
consume episode funds early. The demand-aware branch still uses the
current hard budget and lead-weighted economic gate. Both branches retain
the per-SKU target gap and order/position caps. No superiority or
real-world savings are claimed.

The `--include-adaptive` flag implies all seven prior policies and yields
schema v6 with their existing service metrics. The robustness runner
supports the same opt-in flag (outer schema v3, inner v6), with existing
defaults and schemas unchanged. The work guard charges the remaining
receipt scan plus the larger of the two mutually exclusive branch
work estimates; both robustness pools are preflighted before simulation.
The previous seven-profile fixture would exceed the existing five-million
work-unit limit at 40 seeds per pool with eight policies. A 39-seed
preflight on the same configuration succeeded without simulation
(4,970,160 work units per profile). Do not relax the work limit or reuse
those consumed seeds as a fresh test. Prespecify new disjoint pools and
a comparison protocol before evaluating this heuristic.

### Prespecified eight-policy budget-adaptive robustness study

The [adaptive robustness protocol](../examples/budget-adaptive-robustness.json)
fixes all seven configurations from the earlier service study unchanged.
The new validation seeds are 9,300,000–9,300,038 and the final-test seeds
are 9,400,000–9,400,038. Both ranges are disjoint from the earlier examined
robustness ranges and have not been evaluated for this study. Use 39 seeds
per pool so eight policies fit within the existing five-million per-profile
work guard. No target, policy or scenario tuning between pools is planned.
These are fresh stochastic draws under known synthetic configurations.

Preflight without consuming either pool:

```bash
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --validate-only
```

After independent review and merge of the frozen protocol, run both pools
with the same source commit and fixture:

```bash
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --pool validation > adaptive-validation.json
python -m src.budget_robustness --input examples/budget-adaptive-robustness.json --include-adaptive --pool test > adaptive-test.json
```

The planned study comprises 2,184 policy-episodes per pool (4,368 total,
131,040 daily portfolio decisions). Primary comparisons are the
budget-adaptive worst-SKU fill (minimum of pooled per-SKU served/demand
ratios, percentage-point change) and mean episode cost difference versus
balanced coverage, demand-aware, and service-aware, separately by profile
and pool. Compare all eight policies, using aligned seeds within profiles;
report mean cost, aggregate and macro fill, worst-SKU fill, service gap,
purchase spend, paired per-seed cost differences and sample variability.
Replay all decisions to reconcile daily matched demand, per-SKU and
portfolio totals, both hard caps, and report the number of adaptive
decisions selecting each branch by profile and pool. Branch frequencies
describe heuristic behavior, not evidence of optimality.

Report both favorable and unfavorable observations without switching
policies or tuning targets between pools. No minimum improvement is
assumed. Archive exact fixture/source provenance, compact episode rows
and summary metrics. Shared seed labels across profiles do not make
the profiles independent replicates; no real-world savings, operational
readiness, or statistical superiority is inferred from these synthetic
tests. The existing policy defaults remain unchanged.
