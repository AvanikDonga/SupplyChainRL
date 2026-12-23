# SupplyChainRL roadmap and adoption plan

## Intended users and use case

Operations researchers, students and supply-chain software engineers can
experiment with inventory policies under uncertain fulfillment and demand.
The intended first release runs on synthetic data without proprietary data,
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

## Release milestones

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

## v0.2.0 and later iterations

The distribution repository is the location for reviewed public development.
Continue to protect main, run the full CI suite, keep synthetic examples
reproducible, and publish versioned source releases only from tested commits.
The next preview adds service-constrained single- and multi-SKU planning,
native performance benchmarking, API/dashboard integration and CSV exchange.
Real-data calibration, correlated supplier risk and production deployment
remain follow-up research or engineering rather than release claims.

## Publication boundary

The active source tree excludes historical research artifacts. A deleted file
can still exist in older commits, branches and pull requests. Publish only a
separate reviewed source snapshot with no private Git history, after confirming
ownership, licensing and explicit release authorization.

Use the [private release candidate review](release-review.md) to prepare a
history-free local candidate and complete the manual publication gate.
