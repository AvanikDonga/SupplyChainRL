# Contributing

Start with [installation](docs/installation.md) and [research limitations](docs/research-audit.md).
This toolkit uses synthetic data and is not a production purchasing system.

- Open an issue describing the problem, expected behavior and reproducible steps.
- Keep changes focused; add deterministic tests and update affected documentation.
- Use a feature branch and pull request. Run `python -m unittest discover -s tests -v`.
  For native, dashboard, and training changes, also run the relevant integration checks.
- Include actual commands, versions, seeds, and validation results. Distinguish measured outcomes from hypotheses.
- Update `release/source-files.txt` for new or removed tracked paths. The candidate check is not a license or confidentiality approval.
- Never submit confidential datasets, credentials, unlicensed material, trained models or private logs.
- Submit only contributions you are authorized to license under the project's MIT terms.

Reviewers should check correctness, test coverage, reproducibility and scope. Do not merge solely because a bot approves.
