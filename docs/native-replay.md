# Parallel Rust Monte Carlo replay

The risk analysis CLI can run fixed inventory-position policies using the Rust
episode engine, with no third-party Rust dependencies. Python generates the
exact same seeded supplier and demand draws as the reference simulator.
The Rust engine receives explicit traces rather than implementing a different
random-number generator. It selects the action before revealing that period's
receipt or demand, preserving the reference information boundary.

```bash
cargo build --release --manifest-path rust/inventory-kernel/Cargo.toml
python -m src.risk_analysis --episodes 200 --kernel rust/inventory-kernel/target/release/inventory-kernel --workers 4
```

Omit the kernel flag for the original Python backend. On Windows, use the
native executable ending in .exe. The JSON schema retains the same scenario
metrics, paired bootstrap intervals and policy targets; backend and worker
metadata identify the execution path. The .NET consumer remains compatible.

The Rust implementation partitions episodes into contiguous chunks, uses
scoped worker threads and restores original input order. Each episode owns its
state; no shared mutable inventory or random streams exist. It maintains the
outstanding request total in constant time and processes the delayed pipeline
with a deque. Native limits are 1–64 workers, 20,000 episodes and two million
periods per batch, target at most one million units, and the existing reference
configuration limits. Learned policies still run through Python.

## Verification and performance

CI compares all episode metrics and the complete scenario report against the
reference Python implementation, including zero-demand, full/half shipment,
nonsequential seed order and several worker counts.

```bash
python -m src.benchmark_replay --kernel rust/inventory-kernel/target/release/inventory-kernel --episodes 400 --repeats 3 --workers 4
```

The end-to-end benchmark includes Python trace generation, subprocess
serialization, Rust execution, report aggregation and bootstrap intervals.
It measures Python, serial Rust and parallel Rust on the same report and
checks equality on every run. Parallel execution does not guarantee a
speedup: transport and Python-side statistics may dominate runtime, especially
for small batches. Do not interpret CI-runner timings as production latency.
