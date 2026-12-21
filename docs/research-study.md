# Reproducible RL research study

Run the existing multi-seed trainer and evaluate every DQN/PPO checkpoint
on the fixed synthetic robustness scenarios. No client data, GPU or API key
is required.

| Profile | Training seeds per algorithm | Timesteps per model (requested) | Nominal evaluation episodes | Stress episodes per scenario/policy |
| --- | ---: | ---: | ---: | ---: |
| smoke (CI only) | 2 | 128 | 2 | 3 |
| preview | 2 | 2,048 | 20 | 30 |
| research | 5 | 50,000 | 100 | 200 |

PPO may finish a complete rollout after the requested budget. These are
fixed research budgets, not guarantees of convergence.

## Local run

```bash
python -m pip install -r requirements-training.txt
python -m src.research_study --profile preview --output-dir runs/study-preview
```

Choose a new output directory for each study. A failed study can leave
partial artifacts; only a completed run writes study.json.

## GitHub Actions

After the workflow is on the default branch, navigate to Actions,
select **Reproducible RL research study**, click **Run workflow**, and
choose preview first. The research profile is more compute intensive.
The workflow uses hosted CPU minutes subject to the account's usage and
billing limits; it does not run automatically on pull requests or pushes.
The job has a 60-minute timeout. Successful runs expose a downloadable
artifact containing JSON reports, CSV summaries, dependency versions and
the source commit. Checkpoints remain local to the runner and are not
uploaded. Artifacts are retained for 14 days.

## Output and interpretation

- training/summary.json and per-model results.json: training configurations,
  metrics and version metadata.
- stress/<training seed>.json: matched per-model and heuristic episode results
  and paired cost intervals on the fresh stress seed range.
- stress-summary.csv: mean and sample standard deviation of per-model
  risk metrics across independent training seeds. Fixed heuristic metrics
  are included once; repeating them does not increase the sample size.
- study.json: complete-run index, budgets and aggregate metrics.

Both algorithms use the same training seed list. Nominal and stress
evaluations use separate fixed seed ranges, and within each scenario all
policies encounter matched draws. The sample deviations describe training
variability conditional on the evaluation set; they are not confidence
intervals or significance tests. Model quality and real-world applicability
are not established by these synthetic results. Do not tune on the stress
set and subsequently call it an untouched final test set.

Import each stress JSON into the existing experiment registry to view it
in the dashboard. The aggregated study JSON is an index rather than a
registry-compatible single-run report. Reproducing exact model weights
requires matching software and hardware; the workflow records dependencies
but does not lock them in advance.

## Controlled reward scaling experiment

The new training variant changes only the reward values supplied to the
learner. Baseline uses negative synthetic cents; scaled_reward divides
those values by 100. Both use the same simulator states, requested
actions, economic cost components, settings and deterministic evaluation.
Scaling is a hypothesis to test, not a claimed improvement.

Run the preview profile twice, with identical code and evaluation sets:

```bash
python -m src.research_study --profile preview --training-variant baseline --evaluation-set fresh --output-dir runs/reward-baseline
python -m src.research_study --profile preview --training-variant scaled_reward --evaluation-set fresh --output-dir runs/reward-scaled
```

Alternatively select the respective training_variant values in the manual
GitHub Actions form. Choose fresh in both runs; it uses evaluation seeds
400,000+ and stress seeds 500,000+, apart from the prior study and the fixed
300,000+ validation range. The default CLI evaluation set remains original
for reproducibility; choose fresh explicitly in the workflow for the earlier reward experiment. Compare both fill rate
and unscaled cost, plus seed variability and validation learning curves.
Do not infer superiority from two seeds; run a larger study if useful.
A subsequent tuned model needs another untouched test set.

The variant and divisor are recorded in individual model reports, study
summaries and checkpoint provenance. Previously saved reports without
these fields are interpreted as baseline. Evaluation costs remain in
synthetic cents, including all diagnostic and stress reports.

## Validation-selected checkpoints

Use the same training budget and baseline rewards to compare final-model
evaluation with validation-based selection. No training is stopped early.
The predeclared rule prefers a trained candidate with at least 95% aggregate
validation fill rate, then lower mean cost and earlier timesteps. If no
candidate meets the target, prefer higher fill rate, then lower cost and
earlier timesteps. Undefined fill rates rank after defined rates.
The untrained initialization is recorded for diagnostics but excluded from
selection. Intermediate candidates are measured during collection before
the next training update; the last candidate is measured after training.

```bash
python -m src.research_study --profile preview --training-variant baseline --evaluation-set checkpoint_test --checkpoint-mode last --output-dir runs/last-preview
python -m src.research_study --profile preview --training-variant baseline --evaluation-set checkpoint_test --checkpoint-mode validation_best --output-dir runs/best-preview
```

Use identical settings in the manual workflow. The checkpoint_test suite
uses fresh nominal evaluation seeds starting at 600,000, stress seeds at
700,000 and separate validation seeds at 800,000. This avoids reusing
previously examined results for the new comparison. Select checkpoint_test explicitly to reproduce this experiment; older suites remain selectable.
Results on a reused test suite after experimenting should be described
as exploratory.

The selected model is saved as model.zip; last_model.zip preserves the
final training checkpoint locally when selection is enabled. Individual
reports distinguish actual training timesteps from checkpoint timesteps,
and stress evaluations reload the selected model and verify its recorded
timestep. Neither checkpoint is uploaded to Actions. The rule does not
guarantee an improvement, and the 95% validation aggregate fill target
is not the same as the per-episode stress service failure metric.

## Controlled observation normalization experiment

The opt-in normalized_observation variant uses the same original rewards,
actions, simulator transitions and hyperparameters as baseline. It divides
each observation coordinate by its fixed nominal training bound (day by
horizon, stock by initial stock plus horizon times max order, previous
demand by max demand, each pipeline entry by max order). A zero bound uses
a divisor of one. No running statistics, fitting on test data, or clipping
is used. Under stress, demand can exceed the training bound and the encoded
value can exceed one; it is intentionally not rescaled to the scenario.

Use the same validation-selected checkpoint rule for both variants:

```bash
python -m src.research_study --profile preview --training-variant baseline --evaluation-set normalization_test --checkpoint-mode validation_best --output-dir runs/norm-baseline
python -m src.research_study --profile preview --training-variant normalized_observation --evaluation-set normalization_test --checkpoint-mode validation_best --output-dir runs/norm-scaled
```

The workflow now defaults to normalization_test, using nominal evaluation
seeds 900,000+, stress seeds 1,000,000+, and separate validation seeds
1,100,000+. Choose the same profile and checkpoint mode for both runs.
A preview is exploratory; a subsequent research profile on this same
suite is a larger descriptive comparison, not an untouched test after
tuning. The original baseline remains the default variant. No improvement
is assumed until measured.
