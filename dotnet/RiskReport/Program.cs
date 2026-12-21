using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

return Run(args);

static int Run(string[] args)
{
    if (args.Length == 1 && args[0] == "--help")
    {
        Console.WriteLine("RiskReport REPORT.json [--policy NAME] [--max-failure-prob 0..1]");
        return 0;
    }

    try
    {
        if (args.Length == 0 || (args.Length - 1) % 2 != 0)
            throw new ArgumentException("Expected report path followed by option/value pairs.");

        string? policy = null;
        double? gate = null;
        for (var i = 1; i < args.Length; i += 2)
        {
            switch (args[i])
            {
                case "--policy" when policy is null:
                    policy = Identifier(args[i + 1]);
                    break;
                case "--max-failure-prob" when gate is null:
                    if (!double.TryParse(args[i + 1], NumberStyles.Float, CultureInfo.InvariantCulture,
                        out var value) || !double.IsFinite(value) || value < 0 || value > 1)
                        throw new ArgumentException("Failure probability must be in [0, 1].");
                    gate = value;
                    break;
                default:
                    throw new ArgumentException($"Unknown or repeated option: {args[i]}");
            }
        }
        if (gate.HasValue && policy is null)
            throw new ArgumentException("A service gate requires --policy.");

        using var stream = File.OpenRead(args[0]);
        using var doc = JsonDocument.Parse(stream);
        var root = doc.RootElement;
        var target = Probability(root.GetProperty("service_target"));
        if (target is null) throw new FormatException("Missing service target.");
        var rows = new List<Row>();

        foreach (var scenario in root.GetProperty("scenarios").EnumerateObject())
        {
            var scenarioName = Identifier(scenario.Name);
            var policyFound = false;
            foreach (var item in scenario.Value.GetProperty("policies").EnumerateObject())
            {
                var name = Identifier(item.Name);
                if (policy is not null && name != policy) continue;
                policyFound = true;
                var metric = item.Value;
                var eligible = metric.GetProperty("service_eligible_episodes").GetInt32();
                var fill = Probability(metric.GetProperty("aggregate_fill_rate"));
                var failure = Probability(metric.GetProperty("service_failure_probability"));
                if (eligible < 0 || (eligible == 0 && (fill.HasValue || failure.HasValue))
                    || (eligible > 0 && (!fill.HasValue || !failure.HasValue)))
                    throw new FormatException("Inconsistent service metrics.");
                rows.Add(new Row(scenarioName, name, target.Value,
                    Cost(metric.GetProperty("mean_cost_cents")),
                    Cost(metric.GetProperty("p95_cost_cents")),
                    Cost(metric.GetProperty("worst_5pct_mean_cost_cents")),
                    fill, failure, eligible));
            }
            if (!policyFound)
                throw new FormatException($"No matching policy in scenario {scenarioName}.");
        }
        if (rows.Count == 0) throw new FormatException("No scenario/policy rows.");

        // All input is validated before output. Restrict names to safe CSV identifiers.
        Console.WriteLine("scenario,policy,service_target,mean_cost_cents,p95_cost_cents,worst_5pct_mean_cost_cents,aggregate_fill_rate,service_failure_probability,eligible_episodes");
        foreach (var row in rows.OrderBy(r => r.Scenario, StringComparer.Ordinal)
                                 .ThenBy(r => r.Policy, StringComparer.Ordinal))
            Console.WriteLine(string.Join(",", new[] { row.Scenario, row.Policy,
                Format(row.Target), Format(row.MeanCost), Format(row.P95Cost),
                Format(row.TailCost), Format(row.Fill), Format(row.Failure),
                row.Eligible.ToString(CultureInfo.InvariantCulture) }));

        if (gate.HasValue && rows.Any(r => !r.Failure.HasValue || r.Failure.Value > gate.Value))
        {
            Console.Error.WriteLine("Service-risk gate failed or had no eligible demand.");
            return 3;
        }
        return 0;
    }
    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException
        or ArgumentException or FormatException or InvalidOperationException or KeyNotFoundException
        or OverflowException)
    {
        Console.Error.WriteLine($"RiskReport: {ex.Message}");
        return 2;
    }
}

static string Identifier(string value)
{
    if (!Regex.IsMatch(value, @"\A[A-Za-z][A-Za-z0-9_-]{0,127}\z"))
        throw new FormatException("Invalid scenario or policy identifier.");
    return value;
}

static double? Probability(JsonElement e)
{
    if (e.ValueKind == JsonValueKind.Null) return null;
    var value = e.GetDouble();
    if (!double.IsFinite(value) || value < 0 || value > 1)
        throw new FormatException("Invalid probability.");
    return value;
}

static double Cost(JsonElement e)
{
    var value = e.GetDouble();
    if (!double.IsFinite(value) || value < 0)
        throw new FormatException("Invalid nonnegative cost.");
    return value;
}

static string Format(double? value) => value?.ToString("R", CultureInfo.InvariantCulture) ?? "";

record Row(string Scenario, string Policy, double Target, double MeanCost, double P95Cost,
    double TailCost, double? Fill, double? Failure, int Eligible);
