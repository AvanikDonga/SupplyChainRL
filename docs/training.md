# Training and matched-policy evaluation

The project uses Stable-Baselines3 DQN and PPO on the discrete Gymnasium inventory environment. Both use two 64-unit hidden layers, CPU execution, seeded training and explicit algorithm settings. This is a runnable training harness, not evidence of a converged policy or a calibrated deployment.

## Baseline comparison (dependency-free)

```bash
python -m src.policy_eval --episodes 20
```

The fixed no-order and order-up-to policies use identical evaluation scenario seeds. The latter sees nominal requests in transit and never sees future realized supplier receipts. Its target is derived from configured mean demand and lead time, not optimized on the evaluation episodes.

## Train

```bash
python -m pip install -r requirements-training.txt
python -m src.train_rl --algorithm dqn --output-dir runs/dqn-42 --seed 42
python -m src.train_rl --algorithm ppo --output-dir runs/ppo-42 --seed 42
```

Each run writes a model.zip and results.json with the environment configuration, training seed, actual and requested training timesteps, evaluation seeds, versions, elapsed time and episode-level metrics. Run directories must not exist in advance. Keep checkpoints and generated artifacts out of Git. Exact reproducibility also depends on dependency versions, PyTorch and hardware; dependency ranges are not lockfiles. PPO may round requested timesteps up to complete its rollout.

The fixed evaluation scenario seeds start at 100,000 by default, separate from the training initialization seed. All policies are scored against the same simulator and matched exogenous demand and supply random draws. Use a separate fresh test seed range for a final report if tuning choices based on these evaluations.

Metrics include mean cost per episode (integer cents), sample standard deviation of cost, demand-weighted unit fill rate (null when demand is zero), and lost sales. Lower cost and higher service are distinct objectives; no policy is assumed to outperform another. These metrics describe synthetic inventory outcomes, not supplier forecast Brier scores.

CI installs the training dependencies in a dedicated CPU job and runs a short train-save-reload/predict smoke check for both algorithms. Smoke tests do not establish learning convergence or a business benefit. The Rust kernel is validated separately; it is not in the training inner loop.

## Multi-seed experiments

Use the same training dependencies as above:

```bash
python -m src.multi_seed --output-dir runs/rl-study --train-seeds 11 22 33 44 55 --timesteps 10000 --eval-start 100000 --episodes 20
```

Each algorithm/seed pair is trained independently on CPU; all runs use
the same disjoint evaluation seeds and fixed heuristic baselines.
The directory must not exist before the experiment. Each run produces a
checkpoint and its original report, and the final summary references those
reports using relative paths. If training fails partway through, completed
runs remain available but no final summary is written.

The summary gives the mean and sample standard deviation across training
seeds for mean episode cost, unit fill rate and cost difference versus
order-up-to. Undefined fill rates are excluded and the number of defined
runs is recorded. A negative cost difference favors the learned policy on
cost only; service levels must also be examined. The same test scenarios
are reused, so these statistics are descriptive conditional on that set
and are not confidence intervals. Do not tune hyperparameters on held-out
results and then treat them as independent test results.

CI uses 128 requested timesteps and two training seeds per algorithm as a
functional smoke test only, not as evidence of convergence. Use a larger
training budget and additional held-out scenarios for research claims.

## Training diagnostics and learning curves

Use a separate fixed validation seed range to inspect learning behavior
without repeatedly measuring the final held-out evaluation set:

```bash
python -m src.train_rl --algorithm dqn --output-dir runs/dqn-diagnostics --timesteps 10000 --diagnostic-interval 1000 --validation-start 300000 --validation-episodes 20
```

The same optional arguments are available for the multi-seed benchmark.
The automated research study enables diagnostics by default (every 512
steps for preview and 5,000 for research). Final results remain in the
existing evaluation schema; each run adds a diagnostics object with:

- Initial, intermediate and final validation measurements.
- Order-quantity histogram, mean order, zero/max order fractions.
- Average ending stock, lost-sales period frequency and unit fill rate.
- Mean episode holding, shortage and ordering costs, reconciled to the
  original simulator reward.
- Fixed no-order and order-up-to reference metrics on the same validation
  seeds.

Intermediate measurements occur during collection, before the algorithm's
next update. The final point is measured after learning completes; PPO can
round up to a full rollout. Separate simulator instances prevent validation
from advancing or resetting the training environment. Diagnostics do not
alter the reward or hyperparameters. The default checkpoint mode is last;
opt-in validation_best selects a checkpoint using validation measures only.
See [validation-selected checkpoints](research-study.md#validation-selected-checkpoints). Training
wall time includes intermediate evaluation overhead.

Validation seed ranges must not overlap reported training initialization
seeds or nominal evaluation seeds. The study uses 300,000 onward, separate
from its existing nominal and stress evaluation ranges. The validation
curves support diagnosis and optional checkpoint selection, not automatic hyperparameter selection;
if changes are tuned using these curves, reserve a fresh final test range
for subsequent claims. No performance improvement is implied by adding
these measurements.

## Observation encoding and checkpoint inference

Use `--training-variant normalized_observation` to opt in to fixed
training-bound normalization; rewards remain negative synthetic cents.
All learned-policy predictions (training, validation, nominal evaluation,
and stress evaluation) use the same encoder. Baseline and scaled_reward
continue to use raw inputs. Individual and aggregate reports record
`observation_encoding` (`raw_v1` or `bounds_v1`); old raw reports without
that field remain readable. Normalized checkpoints require the matching
encoding metadata and model spaces on reload.

For trusted local model inference, instantiate
`InventoryEnv(training_config, training_variant=report["training_variant"])`
and pass `env.encode(raw_observation)` to the loaded SB3 model's
`predict` method. Always use the original training config, never a
modified stress config. See [controlled normalization experiment](research-study.md#controlled-observation-normalization-experiment).
