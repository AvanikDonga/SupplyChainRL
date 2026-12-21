# Observation normalization — preview, 18 December 2026

Two manual research-study preview runs compared raw and fixed-bound
normalized observations for DQN and PPO. Both used the same source revision
(`49b24bb3f05e9129e21cc8ea3684b5e0b7d035ac`), baseline reward divisor 1,
validation-selected checkpoints, identical training seeds 11 and 22, and
2,048 requested training steps per model. Only observation encoding changed.

Nominal evaluation used 20 episodes starting at 900000, stress evaluation
used 30 episodes per scenario/policy starting at 1000000, and validation
used 20 episodes starting at 1100000. Checkpoint candidates were sampled
every 512 steps and at completion.

The [local benchmark archive](benchmarks/2026-12-18-normalization/manifest.json)
records ZIP SHA-256 digests, dependency
versions, training summaries and stress metrics. Both downloaded ZIP hashes
matched the artifact metadata. All 100 aggregate metrics per job were
cross-checked against per-training-seed reports. Dependency lists matched.
The original private workflow artifacts may not be accessible to readers
of a separate public snapshot and may expire.

## Results

Equal-weight mean across five synthetic stress scenario means. Learned
policies are averaged across the two training seeds within each scenario.
Fill rate is aggregate served demand fraction; service failure rate is the
fraction of episodes below the 95% service target. Costs are synthetic cents.

| Policy | Fill rate (%) | Mean cost (cents) | Service failure (%) | Tail cost (cents) |
| --- | ---: | ---: | ---: | ---: |
| DQN raw | 90.99 | 6,529.72 | 54.33 | 8,298.75 |
| DQN normalized | 89.09 | 8,247.74 | 41.00 | 11,523.10 |
| PPO raw | 70.21 | 6,811.01 | 82.67 | 9,611.50 |
| PPO normalized | 81.55 | 6,037.66 | 73.00 | 8,296.20 |
| Buffered heuristic | 91.75 | 4,791.73 | 47.33 | 6,015.80 |

Normalization improved PPO's mean fill rate by 11.34 percentage points and
reduced mean cost by approximately 11.35%. DQN's fill rate decreased by
1.91 points and mean cost increased by 26.31%, despite fewer episodes
below the service threshold. The buffered target remains a strong
reference. These are descriptive results, not evidence of statistical
significance or operational superiority.

## Follow-up

Run both variants on the research profile with identical configuration
and `validation_best`, five training seeds per algorithm, 50,000 requested
steps and 200 stress episodes per scenario/policy. The preview suite
has already been observed; any larger run on it is a descriptive
confirmation, not a fresh final test after tuning. No larger normalization
results are claimed here. Use another untouched test suite after selecting
or adjusting the model.
