# SQLite experiment registry

The registry provides a local, dependency-free database for results from the
Monte Carlo risk analysis and DQN/PPO training CLI. It stores the full JSON
document for reproducibility and normalized policy metrics for querying.
It does not store model binaries, run training itself, or require a server.

## Quickstart (Python 3.10+)

Generate a synthetic report and import it into a local database:

```bash
python -m src.risk_analysis --episodes 200 > risk.json
python -m src.experiment_registry --db experiments.sqlite3 import risk.json
python -m src.experiment_registry --db experiments.sqlite3 list
```

The import returns the SHA-256 run ID. Substitute that ID in the following commands:

```bash
python -m src.experiment_registry --db experiments.sqlite3 show RUN_ID
python -m src.experiment_registry --db experiments.sqlite3 compare RUN_ID --scenario combined_stress
```

Training outputs can be imported using the same import command with the path to a
training run's results.json. Training metrics are normalized under scenario
`heldout`; risk-specific metrics not present in these reports remain null.
For example:

```bash
python -m src.experiment_registry --db experiments.sqlite3 list --kind training
```

## Database design

- `runs`: canonical JSON, SHA-256 content ID, report kind, backend, algorithm,
  evaluation episode count and UTC import timestamp.
- `policy_metrics`: one row per run/scenario/policy, including cost in cents,
  fill rate, lost units and available risk statistics.
- SQL foreign keys and checks enforce core relational and numeric constraints.
  An index supports sorted policy queries. The schema is versioned using
  SQLite's user_version; unknown schemas are rejected.

Imports normalize and validate metrics, then atomically insert run and policy
rows. Concurrent re-imports of the exact same canonical JSON are idempotent.
The ID describes the report content, including any recorded training runtime,
not a guarantee of deterministic model weights. Queries are parameterized and
use read-only connections; a missing database is not created by a read.

Comparisons are confined to a single run and scenario, sorted by ascending
mean episode cost. Lower cost is not alone a recommendation: assess fill rate
and service failure probability as well. Runs may have different configurations,
seeds and objectives, so the registry does not rank unrelated experiments.

No client data or credentials are required; databases and generated reports
are local outputs and should not be committed. Only import reports you are
authorized to store. This is a local SQLite registry, not a multi-tenant
production service; an API is a future layer.
