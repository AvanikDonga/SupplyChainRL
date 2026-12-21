# Local Docker Compose deployment

Run the dashboard, FastAPI service, native Rust engine and SQLite registry
without installing Python, Node.js or Rust on the host. Docker Engine or
Docker Desktop with the Compose v2 plugin is required.

From the repository root:

```bash
docker compose up --build -d --wait
```

Open **http://127.0.0.1:8080** in your browser. The dashboard can launch
Python or Rust simulations and retrieve saved runs. The API documentation
is available at http://127.0.0.1:8080/docs. The first build downloads base
images and dependencies; subsequent builds can reuse layers.

Inspect or stop the stack:

```bash
docker compose ps
docker compose logs -f
docker compose down
```

A named volume holds the SQLite registry. Stopping or recreating the
containers preserves experiments. Do not use `docker compose down -v`
unless you explicitly intend to delete the stored experiments.

## Architecture and boundaries

- The API image builds the Rust executable in a separate build stage and
  contains the Python runtime and SQL schema. It creates a writable data
  directory owned by the non-root runtime UID.
- The dashboard image builds TypeScript/React using the npm lockfile, then
  serves static files with non-root Nginx. Same-origin API and OpenAPI
  requests are forwarded to the API container through the Compose network.
- The API is not published on the host. Only the dashboard's IPv4 loopback
  port 8080 is published. The reverse proxy rejects other host names and
  applies a 16 KiB request-body limit.
- Containers use read-only root filesystems, temporary filesystems, dropped
  capabilities and no-new-privileges. The API has one process, retaining its
  process-local simulation concurrency guard.
- The build context uses an allowlist and excludes Git history, local databases,
  notebooks and generated data.

This deployment is for trusted single-user local experiments. It is not an
authenticated public web service. No TLS, tenant isolation, or distributed
admission control is provided. Do not change the published address to a
public interface without an appropriate security design.

Docker packages the simulator and dashboard. Full DQN/PPO training and
the optional C# reporting CLI remain separate documented workflows; the
images do not contain PyTorch, Stable-Baselines3 or the .NET SDK.

## Verification

The deployment CI job checks the Compose model, builds both images, verifies
the dashboard assets and API docs through the reverse proxy, executes equal
Python and Rust scenarios, and proves that saved runs survive removing
and recreating the containers without deleting the volume.

For a local smoke test on a running stack (Python is only needed for this
test script):

```bash
python -m scripts.test_compose --write-state /tmp/compose-state.json
docker compose down
docker compose up -d --wait
python -m scripts.test_compose --verify-state /tmp/compose-state.json
```
