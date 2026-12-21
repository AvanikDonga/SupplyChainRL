# Local REST API

The FastAPI service connects the synthetic simulator and SQLite experiment
registry. It supports creating risk runs and reading stored risk or training
reports. Training and external report imports remain CLI operations; the API
does not execute arbitrary commands, accept file paths, or train models.

## Quickstart

From the repository root, with Python 3.10+:

```bash
python -m pip install -r requirements-api.txt
python -m uvicorn src.api:app_from_env --factory --host 127.0.0.1 --port 8000
```

Visit http://127.0.0.1:8000/docs for interactive OpenAPI documentation.

The default database is experiments.sqlite3. Set RL_EXPERIMENT_DB in the
server environment to use another local database. The existing registry CLI
can import training reports into this database so they appear in the API.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /api/v1/health | Verify SQLite access and native availability |
| POST | /api/v1/risk-runs | Generate and save a synthetic risk report |
| GET | /api/v1/runs | List run metadata, optionally filtered by kind |
| GET | /api/v1/runs/{run_id} | Retrieve full stored JSON |
| GET | /api/v1/runs/{run_id}/metrics | Retrieve normalized policy metrics, optionally filtered by scenario |

Example request:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/risk-runs \
  -H 'Content-Type: application/json' \
  -d '{"episodes":20,"seed":42,"bootstrap_samples":50,"service_target":0.95}'
```

The response contains the content-derived run ID and the complete synthetic
report. Submitting the same settings returns the same stored ID. Fetch policy
metrics with the returned ID:

```bash
curl 'http://127.0.0.1:8000/api/v1/runs/RUN_ID/metrics?scenario=combined_stress'
```

## Optional native execution

Build the Rust executable using the instructions in
[native replay](native-replay.md). Set RL_INVENTORY_KERNEL to the executable
on the server before starting Uvicorn. Use request fields backend="rust"
and workers=4. Clients cannot set the executable or database paths.
The health endpoint indicates whether the native executable is available.

## Limits and errors

- 2–500 episodes per scenario and policy, 1–500 bootstrap samples, 1–8 workers.
- Workers greater than one require the Rust backend.
- A single server process admits one synchronous simulation at a time.
  Additional concurrent simulations return HTTP 429.
- Malformed requests return 422, missing records return 404, and unavailable
  execution or storage returns 503 without exposing internal paths.
- Run lists are bounded to 100 records. Report content is not paginated.

This is a **single-user, local development service**, not an authenticated
or production-ready network service. Keep the bind address on loopback,
use one server process, and do not expose it to untrusted users. The
concurrency limit is process-local and is not distributed rate limiting.
There is no body-size middleware, TLS, authentication, tenant isolation,
or authorization for stored reports. Use only synthetic or authorized data.

The API tests exercise actual Python simulation and SQLite storage; CI also
runs the native Rust endpoint and compares results against the reference.
