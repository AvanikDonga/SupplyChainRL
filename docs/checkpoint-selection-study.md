# Checkpoint selection study — 17 December 2026

## Question

Does selecting a checkpoint on a separate nominal validation set improve
held-out inventory performance relative to exporting the final training
checkpoint? This experiment compares two predeclared selection rules, not
two different training algorithms.

- Source: `13a9fb604de2692724381ea05133eb2004e6bb25`.
- Both completed successfully. Artifact hashes, inputs, dependency versions,
  original aggregate CSVs and training summaries are retained in
  [the benchmark archive](benchmarks/2026-12-17-checkpoints/manifest.json).
  Original private Actions artifacts may expire or be inaccessible to readers of a separate public snapshot.

## Experimental design

Both jobs used the research profile, baseline reward (divisor 1),
`checkpoint_test` evaluation set and training seeds 11, 22, 33, 44, 55 for
DQN and PPO. Each requested 50,000 timesteps per model (PPO actually
completed 50,048 because of rollout rounding). The nominal evaluation uses
100 episodes starting at seed 600000. Stress evaluation uses 200 episodes
per scenario/policy starting at 700000. Validation uses 20 episodes starting
at 800000; diagnostics occur at 5,000-step intervals and at the final
checkpoint. Validation selection chooses the lowest-cost eligible checkpoint
that achieves a 95% aggregate validation fill rate; when none qualifies,
it maximizes fill then minimizes cost, with earlier checkpoints winning ties.

Reproduce in separate output directories using the workflow inputs documented
in [research study](research-study.md): profile `research`, training variant
`baseline`, evaluation set `checkpoint_test`, and checkpoint mode
`last` or `validation_best`.

The downloaded ZIPs matched their GitHub artifact SHA-256 digests. All 100
stress summary metrics per job were recomputed from the per-seed reports;
heuristics were identical across seeds and modes. Diagnostic curves and
hyperparameters matched exactly for corresponding models in the two jobs,
although the diagnostic scope metadata differed. Dependency lists also
matched. The reported cost units are synthetic cents, not actual prices.

## Held-out results

Equal-weight mean of the five scenario means (each learned-policy scenario
mean averages five independently seeded training runs). Failure rate is the
fraction of episodes below 95% fill, averaged over runs and scenarios.
Tail cost is the scenario mean of the worst 5% episode cost metric.
These are descriptive averages, not estimates over a known real-world
scenario mixture.

| Policy | Fill (%) | Mean cost (cents) | Service failure (%) | Tail cost (cents) |
| --- | ---: | ---: | ---: | ---: |
| DQN, last | 44.18 | 8,931.27 | 81.46 | 11,545.24 |
| DQN, validation-selected | 84.28 | 6,960.06 | 67.74 | 9,389.10 |
| PPO, last | 49.49 | 7,678.30 | 100.00 | 9,889.90 |
| PPO, validation-selected | 51.02 | 7,640.37 | 99.78 | 9,955.16 |
| Nominal target | 75.89 | 5,655.55 | 95.60 | 7,593.28 |
| Buffered target | 91.49 | 4,847.17 | 50.60 | 6,106.54 |

### Scenario fill rates (%)

| Scenario | DQN last | DQN selected | PPO last | PPO selected | Buffered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nominal | 52.60 | 96.47 | 59.77 | 62.97 | 99.24 |
| Supplier disruption | 45.78 | 87.03 | 49.90 | 51.70 | 95.68 |
| Demand surge | 41.42 | 79.28 | 44.66 | 44.89 | 88.26 |
| Initial stock shortage | 48.21 | 93.09 | 56.48 | 59.20 | 96.93 |
| Combined stress | 32.89 | 65.52 | 36.63 | 36.36 | 77.33 |

### Selected checkpoint steps

| Train seed | DQN | PPO |
| --- | ---: | ---: |
| 11 | 25,000 | 50,048 |
| 22 | 15,000 | 50,048 |
| 33 | 35,000 | 25,000 |
| 44 | 50,000 | 50,048 |
| 55 | 40,000 | 5,000 |

## Interpretation

- DQN selection increased the equal-weight fill average by 40.10 percentage
  points and lowered average cost by 22.07% versus the last checkpoint.
  Nominal stress fill seed variability decreased from 42.77 to 3.35
  percentage points (sample standard deviation).
- Four DQN runs selected earlier checkpoints. Seed 55 did not meet the
  nominal validation fill target even at its selected checkpoint (91.75%).
  The selected policy is not a guarantee of service across other scenarios.
- PPO improved only modestly on aggregate fill, experienced worse tail cost,
  and had no validation checkpoint meeting the 95% target in any of its five
  runs. The nominal validation criterion did not resolve PPO underordering.
- Buffered order-up-to still achieves higher fill and lower mean cost than
  both selected learned policies in every scenario. In combined stress, it
  also fails the episode service target in every episode.
- Validation and test seeds are separate, but these test results are now
  observed and must not be reused as the final test for future tuning.
  Five training seeds are insufficient for broad claims of statistical
  significance, convergence, calibration or real-world superiority.

## Next experiment

Investigate observation scaling as a separate, opt-in training variant
with identical preprocessing at training and checkpoint inference. Use
a predeclared validation rule, reserve a fresh held-out test set, compare
against unchanged heuristic and learned baselines, and verify checkpoint
compatibility and stress evaluation before interpreting outcomes.
