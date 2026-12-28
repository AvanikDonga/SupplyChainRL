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
