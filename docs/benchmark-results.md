# Verified synthetic RL benchmarks — 16 December 2026

Two manual GitHub Actions runs completed on the same source commit. These
are measured outcomes, including unfavorable results, not claims that a
learned policy outperforms inventory heuristics.

- Source commit: `0c456ae26286ae915dce8c760fedf29d5a90ee69`
- Compact original training summaries, stress CSVs and dependency lists
  are in [2026-12-16/](benchmarks/2026-12-16/). The [manifest](benchmarks/2026-12-16/manifest.json)
  records the source revision, seed ranges and ZIP hashes. Original Actions
  artifacts are time-limited and may be inaccessible to readers of a separate
  public snapshot. The committed summaries remain available.
- Aggregates were cross-checked against the downloaded per-seed stress
  reports and CSV files. Only synthetic summary data was retained here.

## Design

| Profile | Models | Training steps requested per model | Nominal evaluation episodes | Stress episodes per scenario/policy |
| --- | ---: | ---: | ---: | ---: |
| Preview | 4 | 2,048 | 20 | 30 |
| Research | 10 | 50,000 | 100 | 200 |

Research DQN completed 50,000 steps per run; PPO completed 50,048 due to
rollout rounding. The research profile uses seeds 11, 22, 33, 44 and 55 for each
algorithm. Evaluations use common scenarios; the two profiles have different
sample sizes and overlapping seeds, so differences between profiles are
descriptive, not independent estimates of the effect of the training budget.

## Research profile results

Mean of per-trained-model aggregate fill rates (%); heuristic metrics are
reported once because their outcomes are identical across model seeds.

| Scenario | DQN | PPO | Nominal target | Buffered target | No order |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nominal | 52.4 | 59.4 | 89.4 | 99.4 | 10.0 |
| Supplier disruption | 45.5 | 49.7 | 77.8 | 95.9 | 10.0 |
| Demand surge | 41.8 | 45.4 | 69.4 | 89.3 | 6.7 |
| Initial stock shortage | 48.0 | 56.3 | 87.4 | 97.2 | 5.0 |
| Combined stress | 33.0 | 36.8 | 56.7 | 77.5 | 6.7 |

Mean episode cost (synthetic cents; lower is better):

| Scenario | DQN | PPO | Nominal target | Buffered target | No order |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nominal | 7,670.43 | 5,535.39 | 3,630.89 | 3,829.76 | 8,743.42 |
| Supplier disruption | 7,338.62 | 6,468.82 | 4,722.05 | 4,090.18 | 8,743.42 |
| Demand surge | 10,305.69 | 9,568.91 | 6,969.10 | 5,174.02 | 13,509.42 |
| Initial stock shortage | 7,783.80 | 5,811.85 | 3,835.77 | 4,020.66 | 9,167.40 |
| Combined stress | 11,286.60 | 10,817.13 | 8,799.80 | 6,814.27 | 13,509.42 |

## Preview versus research

| Scenario | Preview DQN fill | Research DQN fill | Preview PPO fill | Research PPO fill |
| --- | ---: | ---: | ---: | ---: |
| Nominal | 98.3% | 52.4% | 20.4% | 59.4% |
| Supplier disruption | 94.1% | 45.5% | 15.9% | 49.7% |
| Demand surge | 88.2% | 41.8% | 13.2% | 45.4% |
| Initial stock shortage | 95.4% | 48.0% | 15.2% | 56.3% |
| Combined stress | 77.4% | 33.0% | 10.1% | 36.8% |

## Interpretation and next steps

- The buffered target achieves higher fill and lower mean cost than both
  learned policies in every research stress scenario shown. The nominal
  target is cheaper than the buffered target in nominal and initial-stock
  shortage conditions, but serves fewer units.
- PPO improves on the preview's low fill rate but still fails the 95%
  per-episode service target in every research stress episode. Longer
  training alone is not sufficient evidence of operational quality.
- DQN exhibits large seed sensitivity: nominal stress fill averages 52.4%
  with a sample standard deviation of 42.7 percentage points. The preview
  average was 98.3% but only two models were trained. The research run does
  not establish that a longer training budget caused the deterioration.
- Under combined stress, even the buffered baseline misses the 95% target
  in 99% of episodes. This is a challenging hypothetical configuration,
  not a calibrated future-service forecast.

Next: diagnose action distributions and reward/cost components, track
learning curves at predeclared checkpoints, select hyperparameters on
separate validation scenarios, and reserve fresh final test seeds. Keep
the heuristic baselines as reference policies. No convergence, statistical
significance, real-world performance or production-readiness claims follow
from these runs.

For the subsequent matched-seed checkpoint experiment, see the
[checkpoint selection study](checkpoint-selection-study.md).
