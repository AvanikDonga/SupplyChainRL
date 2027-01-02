# SupplyChainRL roadmap and adoption plan

## Intended users and use case

Operations researchers, students and supply-chain software engineers can
experiment with inventory policies under uncertain fulfillment and demand.
The synthetic core runs without proprietary data,
a GPU or an API key. It is a research sandbox, not a production purchasing
or forecasting system.

## Architecture

- Python: data contracts, simulation, baseline/RL experiments and risk estimates.
- Rust: native integer settlement kernels; expand into measured simulation
  acceleration only where a benchmark justifies it.
- C#: an offline risk-report CSV consumer and policy service-risk quality gate
  for .NET analytics/automation workflows.
- SQLite experiment registry, local REST API and dashboard are implemented;
  the Python core now has a local development package and isolated wheel checks. Avoid extra languages without a user-facing reason.

## Initial publication milestones

1. Publish a clean, reviewed source snapshot without the original notebook,
   its Git history, stored output, client identifiers or credentials.
2. Confirm ownership and permission to distribute each file; choose a license
   only after that review. Make the public repository understandable and
   runnable with a quickstart, examples, supported versions and test commands.
3. Add native and managed interoperability checks, deterministic synthetic
   examples and a transparent benchmark with reproducibility instructions.
4. Add contribution, security reporting and issue templates; protect main with
   pull requests, passing CI and resolved review conversations. For a solo
   maintainer avoid mandatory independent approval until a collaborator exists.
5. Tag a tested v0.1.0 preview, provide release notes and known limitations,
   and invite users to try the specific quickstart and file real issues.
6. Iterate from real feedback. Track successful installations, reproducibility
   reports and substantive outside contributions rather than pursuing star counts.

## Development beyond the initial preview

The distribution repository is the location for reviewed public development.
Continue to protect main, run the full CI suite, keep synthetic examples
reproducible, and publish versioned source releases only from tested commits.
The v0.2.0 preview adds service-constrained single- and multi-SKU planning,
native performance benchmarking, API/dashboard integration and CSV exchange.
The v0.3.0 preview extends the research scope to correlated supplier risk,
warehouse networks, direct single-SKU stock transfers, two-echelon planning,
supplier disruption and temporary recovery buffers. Start with the
[warehouse planning walkthrough](warehouse-planning-walkthrough.md) to
reproduce a complete synthetic example using the installed CLI or checkout.
The v0.4.0 release candidate adds daily demand CSV validation, chronological
baseline comparisons, single-deadline multi-supplier procurement and
aggregate forecast-driven replenishment in the CLI, local API and dashboard.
Follow the [forecast-to-procurement walkthrough](forecast-procurement-walkthrough.md)
for a reproducible synthetic example. The candidate also includes deterministic
and seeded stochastic daily inventory, shared daily and episode purchasing
caps for multiple SKUs, budget-aware classical policies and optional DQN,
PPO and Maskable PPO research workflows. See the [budget research guide](budget-rl.md)
and [archived study results](budget-study-results.md) for the evidence and
limitations. The adaptive policy remains optional; no default change or
real-world performance claim follows from the synthetic studies.
See the [changelog](../CHANGELOG.md) for model boundaries.

Subsequent development should prioritize real user feedback and reproducible
experiments: shared multi-SKU shipping limits, nonzero transfer lead times,
uncertain recovery dates and authorized data calibration. Benchmark these
extensions against the existing simpler solvers. No real-data validation,
production deployment or package-registry publication is implied.

## Publication boundary

The public source tree excludes historical research artifacts. A deleted file
can still exist in older commits, branches and pull requests. Do not transfer
private development history or unpublished client assets into the distribution
repository. The initial private-to-public snapshot requires separate review;
subsequent public release tags must identify the exact tested, reviewed commit.
Follow the [release review checklist](release-review.md) for confidentiality,
distribution rights, final CI, version consistency and release authorization.
