import { test, expect } from "@playwright/test";

test("real simulation persists, switches scenarios and exports JSON", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await expect(page.getByRole("heading", { name: "No experiment selected" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Export JSON" })).toBeDisabled();
  await page.getByLabel("Episodes per policy").fill("8");
  await page.getByLabel("Random seed").fill("123");
  await page.getByLabel("Bootstrap samples").fill("10");
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByRole("heading", { name: "Policy comparison" })).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(4);
  await page.getByRole("button", { name: "Combined stress", exact: true }).click();
  await expect(page.getByRole("button", { name: "Combined stress", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Scenario inputs")).toBeVisible();

  const response = await request.get("http://127.0.0.1:8000/api/v1/runs");
  expect(response.ok()).toBeTruthy();
  const runs = await response.json();
  expect(runs).toHaveLength(1);
  const metricsResponse = await request.get("http://127.0.0.1:8000/api/v1/runs/" + runs[0].run_id + "/metrics?scenario=combined_stress");
  const metrics = await metricsResponse.json();
  const buffered = metrics.find((m: { policy: string }) => m.policy === "buffered_target");
  await expect(page.getByRole("row").filter({ hasText: "Buffered target" }))
    .toContainText((buffered.unit_fill_rate * 100).toFixed(1) + "%");

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JSON" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("experiment-" + runs[0].run_id.slice(0, 12) + ".json");

  await page.reload();
  await expect(page.getByRole("heading", { name: "Policy comparison" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Risk simulation Python/ })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("heading", { name: "Inventory performance" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if (process.env.DASHBOARD_SCREENSHOT) {
    await page.setViewportSize({ width: 1440, height: 1080 });
    await page.screenshot({ path: process.env.DASHBOARD_SCREENSHOT, fullPage: true });
  }
});

test("unavailable API has a recoverable error state", async ({ page }) => {
  await page.route("**/api/v1/health", route => route.fulfill({
    status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Experiment storage unavailable." }),
  }));
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Experiment storage unavailable.");
  await expect(page.getByRole("button", { name: "Run simulation" })).toBeDisabled();
  await page.unroute("**/api/v1/health");
  await page.getByRole("button", { name: "Reconnect" }).click();
  await expect(page.getByText("Local API online")).toBeVisible();
});

test("saved learned-policy report shows paired comparisons", async ({ page }) => {
  const runId = "a".repeat(64);
  const paired = { mean_candidate_minus_reference_cents: -15,
    bootstrap_95pct_interval_cents: [-20, -10], candidate_cheaper_fraction: 0.75,
    matched_episodes: 4 };
  const metrics = ["dqn", "ppo", "nominal_target"].map(policy => ({
    scenario: "initial_stock_shortage", policy, mean_cost_cents: 100,
    p95_cost_cents: 120, worst_tail_cost_cents: 120, unit_fill_rate: 0.8,
    service_failure_probability: 0.5, service_eligible_episodes: 4, total_lost_units: 5,
  }));
  // UI-only fixture: real checkpoint and registry integration are covered in Python CI.
  await page.route(/\/api\/v1\/runs(?:[/?]|$)/, route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/metrics")) return route.fulfill({ json: metrics });
    if (path.endsWith("/" + runId)) return route.fulfill({ json: {
      run_id: runId, report: { backend: "sb3", episodes_per_scenario_policy: 4,
        service_target: 0.95, scenarios: { initial_stock_shortage: {
          config: { supplier_fill_prob: 0.8, max_demand: 8, lead_time: 2, initial_stock: 6 },
          buffered_vs_nominal: paired, learned_vs_nominal: { dqn: paired, ppo: paired },
        } } },
    } });
    return route.fulfill({ json: [{ run_id: runId, kind: "risk", backend: "sb3",
      algorithm: null, episode_count: 4, imported_at: "2026-01-01T00:00:00Z" }] });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Learned policies vs. nominal target" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Initial stock shortage" })).toBeVisible();
  const table = page.locator("section").filter({ has: page.getByRole("heading", { name: "Learned policies vs. nominal target" }) });
  await expect(table.getByRole("row").filter({ hasText: "DQN" })).toContainText("-15¢");
  await expect(table.getByRole("row").filter({ hasText: "PPO" })).toContainText("75.0%");
});
