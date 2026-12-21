# C# risk report consumer

A dependency-free .NET 10 console application exports the Python Monte Carlo
report to CSV. It is intended for .NET-based analytics workflows or automated
risk checks; it does not train models or replace the Python simulation.

From the repository root, with Python 3.10+ and .NET 10 SDK installed:

```bash
python -m src.risk_analysis > risk.json
dotnet build dotnet/RiskReport/RiskReport.csproj -c Release
dotnet run --project dotnet/RiskReport/RiskReport.csproj -c Release --no-build -- risk.json > risk.csv
```

For a specific policy, optionally fail when any scenario exceeds the configured
maximum probability of missing the service target:

```bash
dotnet run --project dotnet/RiskReport/RiskReport.csproj -c Release --no-build -- risk.json --policy buffered_target --max-failure-prob 0.5
```

Exit codes: 0 success, 2 invalid input or arguments, 3 service gate failure
(including no eligible demand). The gate produces CSV on stdout and reports
failure on stderr. The input report's service target defines the service
failure metric; the CLI threshold limits the observed fraction of failures.
This is a synthetic engineering check, not a production business approval.

The consumer preserves scenario and policy identifiers, costs in cents, fill
rates and failure probabilities as fractions, and eligible episode counts.
Numbers use invariant culture; missing service metrics have empty CSV fields.
Identifiers are restricted to simple ASCII names to prevent CSV formula
injection in those columns. Invalid metrics are rejected.

Run the integration check, which generates a real Python report and verifies
C# output parity, policy filtering, gate exit codes and malformed inputs:

```bash
python -m scripts.test_dotnet_report
```
