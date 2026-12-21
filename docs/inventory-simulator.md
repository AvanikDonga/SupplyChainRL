# Inventory environment and native kernel

Python owns the seeded simulator, inventory ledger, delayed order requests, supplier uncertainty and the optional Gymnasium adapter. Rust implements the deterministic stock/demand settlement kernel and a batch CLI. The Python bridge can invoke the native binary for batched independent settlement scenarios. The simulator defaults to Python; Rust is not yet used in the Gymnasium step loop. No native-speed claim is made.

## Episode model

One SKU, lost sales, fixed configurable lead time, uniform integer demand, binary full/half supplier fulfillment, integer-cent costs. Inventory and pipeline quantities are nonnegative. The policy chooses its action before the current period's due receipts and demand are known. The transition then realizes the request placed at t-lead_time, records the new order and observes demand. Pending quantities are requests, not known future receipts. State contains day, current stock, last demand and pipeline requests. Action is the integer order quantity (zero to max_order). Reward is negative total cost: holding, shortage, ordered units and fixed ordering cost. Orders are charged at placement, including those arriving after the horizon. There is no terminal salvage credit. A fixed-horizon episode terminates.

These are synthetic research assumptions, not a calibrated commercial inventory model. No backlog, perishability or multiple SKUs are modeled. Demand is independent of decisions, and the seeded random draws are aligned across policies using the same seed.

## Run

```bash
python -m unittest discover -s tests -v
python -m pip install -r requirements-rl.txt
python -m unittest discover -s tests -v
cargo test --manifest-path rust/inventory-kernel/Cargo.toml
cargo build --release --manifest-path rust/inventory-kernel/Cargo.toml
INVENTORY_KERNEL=rust/inventory-kernel/target/release/inventory-kernel python -m unittest discover -s tests -v
```

Native batch protocol: stock demand holding shortage per input line; served lost remaining settlement_cost per output line. Inputs are integers from zero to one million. Python and Rust share matching bounds and settlement semantics. The integration test exercises 203 deterministic scenarios when the Rust executable is configured. The Gymnasium adapter is checked with the upstream environment checker when installed.

## Validation status

The Python core and its unit tests are locally executable without external packages. Rust compilation/native parity and Gymnasium contract checks require their respective tools; do not interpret skipped optional tests as passing. CI sets REQUIRE_INTEGRATIONS=1 to fail if the native binary or Gymnasium dependency is missing; local dependency-free runs may still skip these checks. The code is intended for validation in CI or a supported developer environment before integration into training.
