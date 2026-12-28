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
