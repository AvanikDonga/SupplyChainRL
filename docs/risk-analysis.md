# Monte Carlo supplier-risk stress testing

Run the dependency-free stress analysis:

```bash
python -m src.risk_analysis --episodes 200 --seed 200000 --service-target 0.95 --bootstrap-samples 1000
```

The JSON report records scenario configurations, seed range, fixed inventory
position targets, service target, empirical risk metrics and paired bootstrap
intervals. Redirect stdout to a local file if an experiment record is needed.

## Experiment design

Each scenario has 200 independent seeded 30-period episodes by default.
Within a scenario, all three policies share the same demand and supplier draws.
The no-order policy is a sanity baseline; fixed targets of 16 and 24 units
represent nominal and buffered inventory position policies. Targets are fixed
before seeing results and are not retuned per scenario.

| Scenario | Full shipment probability | Maximum daily demand |
| --- | ---: | ---: |
| Nominal | 0.8 | 8 |
| Supplier disruption | 0.4 | 8 |
| Demand surge | 0.8 | 12 |
| Combined stress | 0.4 | 12 |

Demand is discrete uniform from zero through the maximum; incomplete shipments
deliver half the requested quantity, rounded down. Scenario settings are
hypothetical; the probabilities are not estimated from supplier records.
Seed matching supports within-scenario comparisons only. Demand distributions
change between scenarios, so cross-scenario results are not paired estimates.

## Metrics

- Mean episode cost and empirical nearest-rank 95th percentile cost, in cents.
- Worst 5% mean cost: average of the largest ceil(0.05 * n) episode costs.
  This is a discrete empirical tail statistic, not a fitted population CVaR.
- Aggregate fill rate: total units served divided by total demand.
- Service failure probability: fraction of nonzero-demand episodes with unit
  fill rate strictly below the specified target; zero-demand episodes are excluded.
  If no episode has demand, service metrics are null.
- Paired cost delta (buffered minus nominal target), fraction of episodes with
  strictly lower buffered cost, and a percentile 95% bootstrap interval.
  Bootstrap draws resample complete matched pairs rather than each policy separately.

## Example results

Measured with the default command above (200 episodes per policy and scenario,
2,400 policy-episodes total). Rounded values; see command output for full precision.

| Scenario | Nominal target fill rate | Buffered target fill rate | Buffered minus nominal mean cost (cents) |
| --- | ---: | ---: | ---: |
| Nominal | 89.4% | 99.4% | +198.87 |
| Supplier disruption | 77.8% | 95.9% | -631.87 |
| Demand surge | 69.4% | 89.3% | -1795.09 |
| Combined stress | 56.7% | 77.5% | -1985.52 |

The larger buffer adds cost in nominal conditions while reducing cost under
these stress assumptions. Under combined stress, even the buffered policy
misses the 95% service target in 99% of eligible episodes. These are synthetic
heuristic comparisons, not trained DQN/PPO results or predictions of actual
supplier reliability. The intervals quantify simulated paired sampling variation;
they do not account for model uncertainty or external validity.

## Learned-policy robustness

After training local DQN and PPO checkpoints with the same configuration,
evaluate their fixed policies without further training or tuning:

```bash
python -m src.learned_stress --dqn runs/dqn-42 --ppo runs/ppo-42 --trusted-checkpoints --episodes 200 --seed 200000 > runs/learned-stress.json
python -m src.experiment_registry --db experiments.sqlite3 import runs/learned-stress.json
```

Only load model archives you created or independently trust. SB3 checkpoint
deserialization is not sandboxed. The command verifies the recorded nominal
configuration and observation/action spaces, rejects overlap with reported
training initialization and evaluation seeds, and records checkpoint SHA-256
digests and seed metadata without embedding filesystem paths.

All five scenarios (nominal, lower supplier fill, increased demand, low
initial stock, and combined supply/demand stress) use matched seeds within
each scenario. Baseline inventory targets remain fixed. The demand shift
may take observations outside the original training bounds; this is an
intentional out-of-distribution test, not retraining. Lead time stays fixed
because its length determines the network input dimension. A variable-delay
model requires a different observation design.

The report contains episode outcomes, empirical tail cost and service
metrics for each policy, plus matched bootstrap cost differences against
the nominal heuristic. Intervals describe episode variation for fixed
checkpoints, not variation across independent model training seeds. Repeat
on separately trained checkpoints to assess training variability.
Import the report into the same local SQLite database configured for the
API, then reload the dashboard to select the saved experiment and inspect
DQN/PPO paired comparisons. Smoke training in CI is not convergence
evidence or a claim of policy superiority.
