import {parseBudgetReport} from "../src/budget-report";
import {parseBudgetBenchmark,stats} from "../src/budget-benchmark-report";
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

test("optimization uses real API results without saving risk history", async ({ page, request }) => {
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name: "Inventory optimization", exact: true}).click();
  await page.getByLabel("Episodes per evaluation").fill("5");
  await page.getByLabel("Target step").fill("10");
  await page.getByLabel("Service target (0–1)").fill("0");
  const responsePromise = page.waitForResponse(r => r.url().endsWith("/api/v1/optimize") && r.request().method() === "POST");
  await page.getByRole("button", {name: "Optimize inventory"}).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const { report } = await response.json();
  await expect(page.getByTestId("selected-target")).toHaveText(report.selected_tuning.target_units + " units");
  await expect(page.getByTestId("held-out-fill")).toHaveText((report.held_out.metrics.aggregate_fill_rate * 100).toFixed(1) + "%");
  await expect(page.getByRole("row")).toHaveCount(report.candidates.length + 1);
  await expect(page.getByRole("heading", {name: "Cost–service frontier (tuning)"})).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name: "Export optimization JSON"}).click();
  expect((await downloadPromise).suggestedFilename()).toBe("inventory-optimization.json");
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);

  // The previous report remains visible after invalid parameters or a busy API.
  await page.getByLabel("Held-out seed").fill("300001");
  await page.getByRole("button", {name: "Optimize inventory"}).click();
  await expect(page.getByRole("alert")).toContainText("nonoverlapping");
  await expect(page.getByTestId("selected-target")).toHaveText(report.selected_tuning.target_units + " units");
  await page.getByLabel("Held-out seed").fill("400000");
  await page.route("**/api/v1/optimize", route => route.fulfill({
    status: 429, json: {detail: "Another simulation is running."},
  }));
  await page.getByRole("button", {name: "Optimize inventory"}).click();
  await expect(page.getByRole("alert")).toContainText("Another simulation is running.");
  await page.unroute("**/api/v1/optimize");

  // Exercise the real API's redacted 422 response, including a non-finite
  // number sent on the wire rather than a browser-side input error.
  await page.route("**/api/v1/optimize", route => route.continue({
    postData: '{"targets":[10],"episodes":2,"service_target":1e309}',
  }));
  const invalidPromise = page.waitForResponse(r => r.url().endsWith("/api/v1/optimize") && r.request().method() === "POST");
  await page.getByRole("button", {name: "Optimize inventory"}).click();
  const invalid = await invalidPromise;
  expect(invalid.status()).toBe(422);
  await expect(page.getByRole("alert")).toContainText("Check the simulation settings and try again.");
  await expect(page.getByTestId("selected-target")).toHaveText(report.selected_tuning.target_units + " units");
  await page.unroute("**/api/v1/optimize");
  await page.getByText("Scenario and cost parameters").click();
  await page.getByLabel("Maximum demand (units)").fill("0");
  await page.getByRole("button", {name: "Optimize inventory"}).click();
  await expect(page.getByTestId("selected-target")).toHaveText("None");
  await expect(page.getByText("No defined fill rates to plot.")).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", {name:"Risk simulations",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Inventory performance"})).toBeVisible();
});

test("multi-SKU planning displays actual allocations and handles infeasibility", async ({page, request}) => {
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Multi-SKU planning", exact:true}).click();
  await page.getByRole("button", {name:"Add SKU", exact:true}).click();
  await expect(page.getByRole("group", {name:"SKU 3", exact:true})).toBeVisible();
  await page.getByRole("button", {name:"Remove SKU 3", exact:true}).click();
  await expect(page.getByRole("group", {name:"SKU 3", exact:true})).toHaveCount(0);
  await page.getByLabel("Episodes per evaluation").fill("5");
  for (const i of [1, 2]) {
    const sku = page.getByRole("group", {name:"SKU " + i, exact:true});
    await sku.getByLabel("Candidate targets").fill("10, 20, 30");
    await sku.getByLabel("Service target (0–1)").fill("0");
  }
  const responsePromise = page.waitForResponse(r => r.url().endsWith("/api/v1/portfolio-optimize") && r.request().method() === "POST");
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  expect(report.status).toBe("feasible");
  await expect(page.getByTestId("portfolio-status")).toHaveText("Feasible");
  await expect(page.getByTestId("portfolio-capacity"))
    .toHaveText(report.allocation.planning_capacity_used + " / " + report.planning_capacity);
  const table = page.locator("section").filter({has: page.getByRole("heading", {name:"Selected SKU allocation"})});
  for (const item of report.allocation.items) {
    const row = table.getByRole("row").filter({hasText:item.sku_id});
    await expect(row.getByRole("cell").nth(0)).toHaveText(String(item.selected_tuning.target_units));
    await expect(row.getByRole("cell").nth(3)).toHaveText((item.held_out.metrics.aggregate_fill_rate * 100).toFixed(1) + "%");
  }
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name:"Export portfolio JSON"}).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("portfolio-optimization.json");
  const {readFile} = await import("node:fs/promises");
  expect(JSON.parse(await readFile((await download.path())!, "utf-8"))).toEqual(report);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.getByRole("group", {name:"SKU 2", exact:true}).getByLabel("SKU ID").fill("SKU-1");
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByRole("alert")).toContainText("unique SKU IDs");
  await expect(page.getByTestId("portfolio-status")).toHaveText("Feasible");
  await page.getByRole("group", {name:"SKU 2", exact:true}).getByLabel("SKU ID").fill("SKU-2");
  await page.getByLabel("Held-out seed").fill("500009");
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByRole("alert")).toContainText("nonoverlapping");
  await page.getByLabel("Held-out seed").fill("600000");
  let portfolioRequests = 0;
  await page.route("**/api/v1/portfolio-optimize", route => {
    portfolioRequests++;
    return route.fulfill({status:429, json:{detail:"Another simulation is running."}});
  });
  // Individually valid settings can exceed the combined simulation budget.
  await page.getByLabel("Episodes per evaluation").fill("500");
  await page.getByLabel("Shared horizon (periods)").fill("1000");
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByRole("alert")).toContainText("Simulation exceeds the work limit");
  await expect(page.getByTestId("portfolio-status")).toHaveText("Feasible");
  expect(portfolioRequests).toBe(0);
  await page.getByLabel("Episodes per evaluation").fill("5");
  await page.getByLabel("Shared horizon (periods)").fill("30");
  // 500 targets and capacity 10,000 exceed the allocation search budget.
  await page.getByLabel("Weighted target budget").fill("10000");
  for (const i of [1, 2]) {
    await page.getByRole("group", {name:"SKU " + i, exact:true}).getByLabel("Candidate targets")
      .fill(Array.from({length:250}, (_, n) => n).join(","));
  }
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByRole("alert")).toContainText("Allocation search exceeds the work limit");
  expect(portfolioRequests).toBe(0);
  await page.getByLabel("Weighted target budget").fill("90");
  for (const i of [1, 2]) {
    await page.getByRole("group", {name:"SKU " + i, exact:true}).getByLabel("Candidate targets").fill("10, 20, 30");
  }
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByRole("alert")).toContainText("Another simulation is running.");
  expect(portfolioRequests).toBe(1);
  await page.unroute("**/api/v1/portfolio-optimize");
  await page.getByLabel("Weighted target budget").fill("0");
  await page.getByRole("button", {name:"Optimize portfolio"}).click();
  await expect(page.getByTestId("portfolio-status")).toHaveText("Infeasible");
  await expect(page.getByRole("heading", {name:"Selected SKU allocation"})).toHaveCount(0);
  await expect(page.getByText("Not evaluated", {exact:true})).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", {name:"Risk simulations",exact:true}).click();
  await page.getByRole("button", {name:"Multi-SKU planning",exact:true}).click();
  await expect(page.getByRole("heading", {name:"No portfolio report"})).toBeVisible();
});

test("two-echelon planning shows verified service and exports exact reports", async ({page, request}) => {
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Two-echelon planning", exact:true}).click();
  const input = page.getByLabel("Echelon configuration (JSON)");
  const optimize = page.getByRole("button", {name:"Optimize echelon", exact:true});
  await input.fill("{");
  await optimize.click();
  await expect(page.getByRole("alert")).toContainText("valid JSON");
  await page.getByRole("button", {name:"Load example"}).click();
  const responsePromise = page.waitForResponse(r => r.url().endsWith("/api/v1/echelon-optimize") && r.request().method() === "POST");
  await optimize.click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  expect(report.selected_tuning.depot_target).toBe(15);
  await expect(page.getByTestId("echelon-status")).toHaveText("Feasible");
  await expect(page.getByTestId("echelon-target")).toHaveText("15");
  const service = page.locator("section").filter({has:page.getByRole("heading", {name:"Held-out retailer service"})});
  await expect(service.getByRole("row")).toHaveCount(3);
  for (const retailer of report.held_out.retailers) {
    await expect(service.getByRole("row").filter({hasText:retailer.retailer_id}))
      .toContainText((retailer.aggregate_fill_rate * 100).toFixed(1) + "%");
  }
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name:"Export echelon JSON"}).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("echelon-optimization.json");
  const {readFile} = await import("node:fs/promises");
  expect(JSON.parse(await readFile((await download.path())!, "utf-8"))).toEqual(report);
  await page.route("**/api/v1/echelon-optimize", route => route.fulfill({
    status:429, json:{detail:"Another simulation is running."},
  }));
  await optimize.click();
  await expect(page.getByRole("alert")).toContainText("Another simulation is running.");
  await expect(page.getByTestId("echelon-status")).toHaveText("Feasible");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByRole("button", {name:"Export echelon JSON"})).toBeEnabled();
  await page.unroute("**/api/v1/echelon-optimize");
  const config = JSON.parse(await input.inputValue());
  await input.fill(JSON.stringify({...config,targets:[]}));
  await optimize.click();
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("echelon-target")).toHaveText("15");
  for (const retailer of config.retailers) retailer.max_demand = 0;
  await input.fill(JSON.stringify(config));
  await optimize.click();
  await expect(page.getByTestId("echelon-status")).toHaveText("Infeasible");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(service).toHaveCount(0);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("supplier disruption compares actual matched API results and exports report", async ({page,request}) => {
  const before=await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button",{name:"Supplier disruption planning",exact:true}).click();
  const submit=page.getByRole("button",{name:"Compare scenarios",exact:true});
  await page.getByLabel("Event start period").fill("29");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("fit within");
  await page.getByRole("button",{name:"Load example"}).click();
  const pending=page.waitForResponse(r=>r.url().endsWith("/api/v1/echelon-disruption")&&r.request().method()==="POST");
  await submit.click();
  const response=await pending;
  expect(response.ok()).toBeTruthy();
  const {report}=await response.json();
  await expect(page.getByTestId("normal-fill")).toHaveText("99.09%");
  await expect(page.getByTestId("disrupted-fill")).toHaveText("87.63%");
  await expect(page.getByTestId("lost-delta")).toHaveText("+23.75");
  await expect(page.getByTestId("cost-delta")).toHaveText("+1,079.85¢");
  await expect(page.locator(".outage-period")).toHaveCount(6);
  await expect(page.locator(".disruption-missing")).toHaveCount(0);
  await page.getByText("Period metrics (rounded)").click();
  await expect(page.locator(".disruption-workspace table").first().getByRole("row")).toHaveCount(31);
  const downloadPending=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export disruption JSON"}).click();
  const download=await downloadPending;
  expect(download.suggestedFilename()).toBe("supplier-disruption.json");
  const {readFile}=await import("node:fs/promises");
  expect(JSON.parse(await readFile((await download.path())!,"utf-8"))).toEqual(report);
  await page.getByLabel("Event purchase cap").fill("31");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Event purchase cap cannot exceed the depot max_order.");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("disruption-context")).toContainText("purchase cap 0");
  await expect(page.getByTestId("disrupted-fill")).toHaveText("87.63%");
  await page.getByLabel("Event purchase cap").fill("30");
  await submit.click();
  await expect(page.getByTestId("lost-delta")).toHaveText("0");
  await expect(page.getByTestId("disrupted-fill")).toHaveText("99.09%");
  const input=page.getByLabel("Depot and retailers (JSON)");
  const network=JSON.parse(await input.inputValue());
  for(const retailer of network.retailers)retailer.max_demand=0;
  await input.fill(JSON.stringify(network));
  await submit.click();
  await expect(page.getByTestId("normal-fill")).toHaveText("—");
  await expect(page.getByTestId("disrupted-fill")).toHaveText("—");
  await expect(page.locator(".disruption-missing")).toHaveCount(60);
  await expect(page.locator(".disruption-missing").first()).toBeVisible();
  await expect(page.getByText("N/A (no demand)")).toBeVisible();
  // No inventory or replenishment, positive demand: true zero fill is not N/A.
  network.depot.initial_stock=0;network.depot.max_order=0;
  for(const retailer of network.retailers){retailer.initial_stock=0;retailer.max_demand=8;}
  await input.fill(JSON.stringify(network));
  await page.getByLabel("Event purchase cap").fill("0");
  await submit.click();
  await expect(page.getByTestId("normal-fill")).toHaveText("0.00%");
  await expect(page.getByTestId("disrupted-fill")).toHaveText("0.00%");
  await expect(page.locator(".disruption-missing")).toHaveCount(0);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("recovery optimization renders validated held-out metrics and labels retained reports",async({page,request})=>{
  const before=await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button",{name:"Recovery optimization",exact:true}).click();
  const input=page.getByLabel("Recovery configuration (JSON)");
  const submit=page.getByRole("button",{name:"Optimize recovery",exact:true});
  const pending=page.waitForResponse(r=>r.url().endsWith("/api/v1/recovery-optimize")&&r.request().method()==="POST");
  await submit.click();
  const response=await pending;
  expect(response.ok()).toBeTruthy();
  const {report}=await response.json();
  await expect(page.getByTestId("recovery-status")).toHaveText("Feasible");
  await expect(page.getByTestId("recovery-policy")).toHaveText("+5 units × 2 periods");
  await expect(page.getByTestId("recovery-lost-delta")).toHaveText("-2.525");
  await expect(page.getByTestId("recovery-cost-delta")).toHaveText("-69.8¢");
  await expect(page.getByTestId("recovery-held-service")).toContainText("All held-out");
  await expect(page.locator("section").filter({has:page.getByRole("heading",{name:"Complete tuning grid"})}).getByRole("row")).toHaveCount(18);
  const downloadPending=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export recovery JSON"}).click();
  const download=await downloadPending;
  expect(download.suggestedFilename()).toBe("recovery-optimization.json");
  const {readFile}=await import("node:fs/promises");
  expect(JSON.parse(await readFile((await download.path())!,"utf-8"))).toEqual(report);
  const settings=JSON.parse(await input.inputValue());
  await input.fill(JSON.stringify({...settings,boosts:[1,2,3,4,5,6,7,8,9,10],recovery_periods:[1,2,3,4,5,6,7,8,9,10]}));
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("At most 99 uplift-duration combinations");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("recovery-policy")).toHaveText("+5 units × 2 periods");
  await input.fill(JSON.stringify(settings));
  await submit.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(submit).toBeEnabled();
  await input.fill(JSON.stringify({...settings,boosts:[]}));
  await expect(page.getByRole("status")).toContainText("Previous report");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("recovery-policy")).toHaveText("+5 units × 2 periods");
  await expect(page.getByRole("button",{name:"Export recovery JSON"})).toBeEnabled();
  for(const r of settings.retailers)r.max_demand=0;
  await input.fill(JSON.stringify(settings));
  await submit.click();
  await expect(page.getByTestId("recovery-status")).toHaveText("Infeasible");
  await expect(page.getByRole("heading",{name:"Independent held-out comparison"})).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("warehouse network renders real API report, filters and exports, handles errors and infeasibility", async ({page, request}) => {
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Warehouse network", exact:true}).click();
  const json = page.getByLabel("Warehouses (JSON)");
  await json.fill("not JSON");
  await page.getByRole("button", {name:"Optimize network"}).click();
  await expect(page.getByRole("alert")).toContainText("valid JSON");
  await page.getByRole("button", {name:"Load example"}).click();
  const responsePromise = page.waitForResponse(r => r.url().endsWith("/api/v1/network-optimize") && r.request().method() === "POST");
  await page.getByRole("button", {name:"Optimize network"}).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  expect(report.status).toBe("feasible");
  await expect(page.getByTestId("network-capacity")).toHaveText("70 / 70");
  const table = page.locator("section").filter({has:page.getByRole("heading", {name:"Selected location-SKU allocation"})});
  await expect(table.getByRole("row")).toHaveCount(5);
  const north = page.getByRole("button", {name:/North 40 \/ 50/});
  await north.click();
  await expect(north).toHaveAttribute("aria-pressed", "true");
  await expect(table.getByRole("row")).toHaveCount(3);
  await expect(table.getByRole("row").filter({hasText:"South"})).toHaveCount(0);
  await page.getByRole("button", {name:"Show all warehouses"}).click();
  await expect(table.getByRole("row")).toHaveCount(5);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name:"Export network JSON"}).click();
  const download = await downloadPromise;
  const {readFile} = await import("node:fs/promises");
  expect(download.suggestedFilename()).toBe("network-optimization.json");
  expect(JSON.parse(await readFile((await download.path())!, "utf-8"))).toEqual(report);
  const desktop = page.viewportSize()!;
  await page.setViewportSize({width:390,height:844});
  await expect(table).toBeVisible();
  await expect(table.getByRole("row")).toHaveCount(5);
  await expect(page.getByTestId("network-status")).toHaveText("Feasible");
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize(desktop);
  const seed = page.getByLabel("Held-out seed");
  const originalSeed = await seed.inputValue();
  await seed.fill("1300001");
  await expect(page.getByRole("status")).toContainText("Previous report");
  await seed.fill(originalSeed);
  await expect(page.getByRole("status").filter({hasText:"Previous report"})).toHaveCount(0);
  const originalJson = await json.inputValue();
  await json.fill("[]");
  await expect(page.getByRole("status")).toContainText("Previous report");
  await json.fill(originalJson);
  await expect(page.getByRole("status").filter({hasText:"Previous report"})).toHaveCount(0);
  await page.route("**/api/v1/network-optimize", route => route.fulfill({status:429, json:{detail:"Another simulation is running."}}));
  await page.getByRole("button", {name:"Optimize network"}).click();
  await expect(page.getByRole("alert")).toContainText("Another simulation is running.");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("network-status")).toHaveText("Feasible");
  await page.unroute("**/api/v1/network-optimize");
  await page.getByLabel("Shared network budget").fill("0");
  await page.getByRole("button", {name:"Optimize network"}).click();
  await expect(page.getByTestId("network-status")).toHaveText("Infeasible");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status").filter({hasText:"Previous report"})).toHaveCount(0);
  await expect(table).toHaveCount(0);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("stock transfers displays real recommendation, filters lanes, exports and handles no shipments", async ({page, request}) => {
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Stock transfers", exact:true}).click();
  const input = page.getByLabel("Transfer configuration (JSON)");
  const example = await input.inputValue();
  await input.fill("invalid");
  await page.getByRole("button", {name:"Optimize transfers"}).click();
  await expect(page.getByRole("alert")).toContainText("valid JSON");
  await page.getByRole("button", {name:"Load example"}).click();
  const responsePromise = page.waitForResponse(r => r.url().endsWith("/api/v1/stock-transfers") && r.request().method() === "POST");
  await page.getByRole("button", {name:"Optimize transfers"}).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  expect(report.total_units_transferred).toBe(50);
  await expect(page.getByTestId("transfer-units")).toHaveText("50");
  await expect(page.getByTestId("transfer-cost")).toHaveText("1,950¢");
  const section = page.locator("section").filter({has:page.getByRole("heading", {name:"Recommended shipping lanes"})});
  await expect(section.getByRole("row")).toHaveCount(1 + report.transfers.length);
  await page.getByLabel("Filter routes by warehouse").selectOption("North");
  await expect(section.getByRole("row")).toHaveCount(1 + report.transfers.filter((t: {origin:string; destination:string}) =>
    t.origin === "North" || t.destination === "North").length);
  await page.getByLabel("Filter routes by warehouse").selectOption("South");
  await expect(section.getByRole("row")).toHaveCount(3);
  await expect(section.getByRole("row").filter({hasText:"South"})).toHaveCount(2);
  await expect(section.getByRole("row").filter({hasText:"East"})).toHaveCount(0);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name:"Export transfer JSON"}).click();
  const download = await downloadPromise;
  const {readFile} = await import("node:fs/promises");
  expect(download.suggestedFilename()).toBe("stock-transfers.json");
  expect(JSON.parse(await readFile((await download.path())!, "utf-8"))).toEqual(report);
  const desktop = page.viewportSize()!;
  await page.setViewportSize({width:390,height:844});
  await expect(section.getByRole("row")).toHaveCount(3);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize(desktop);
  const parsed = JSON.parse(example);
  const previous = page.getByRole("status").filter({hasText:"Previous report"});
  await input.fill(JSON.stringify(parsed));
  await expect(previous).toHaveCount(0);
  await input.fill(JSON.stringify({lanes:parsed.lanes,sites:parsed.sites.map((site:Record<string,unknown>) =>
    Object.fromEntries(Object.entries(site).reverse()))}));
  await expect(previous).toHaveCount(0);
  await input.fill("invalid JSON");
  await expect(previous).toHaveCount(1);
  await input.fill(JSON.stringify({...parsed, lanes:[]}));
  await expect(page.getByRole("status")).toContainText("Previous report");
  await input.fill(example);
  await expect(page.getByRole("status").filter({hasText:"Previous report"})).toHaveCount(0);
  // Exercise the real schema-error response; do not expose the rejected key.
  await input.fill(JSON.stringify({...parsed, lanes:[{...parsed.lanes[0], capacty:20}]}));
  const invalidResponse = page.waitForResponse(r => r.url().endsWith("/api/v1/stock-transfers") && r.request().method() === "POST");
  await page.getByRole("button", {name:"Optimize transfers"}).click();
  expect((await invalidResponse).status()).toBe(422);
  await expect(page.getByRole("alert")).toContainText("Check the stock transfer configuration: sites, lanes and their fields.");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByRole("alert")).not.toContainText("capacty");
  await expect(page.getByTestId("transfer-units")).toHaveText("50");
  await input.fill(example);
  await page.route("**/api/v1/stock-transfers", route => route.fulfill({status:429,json:{detail:"Another simulation is running."}}));
  await page.getByRole("button", {name:"Optimize transfers"}).click();
  await expect(page.getByRole("alert")).toContainText("Another simulation is running.");
  await expect(page.getByRole("alert")).toContainText("Previous report is still displayed.");
  await expect(page.getByTestId("transfer-units")).toHaveText("50");
  await page.unroute("**/api/v1/stock-transfers");
  await input.fill(JSON.stringify({...JSON.parse(example), lanes:[]}));
  await page.getByRole("button", {name:"Optimize transfers"}).click();
  await expect(page.getByTestId("transfer-units")).toHaveText("0");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status").filter({hasText:"Previous report"})).toHaveCount(0);
  await expect(page.getByText("No beneficial transfers identified.")).toBeVisible();
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("demand forecast uses real API and separates holdout from future", async ({page, request}) => {
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Demand forecasting", exact:true}).click();
  const csv = await page.getByLabel("Daily demand CSV").inputValue();
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  await page.getByRole("button", {name:"Compare forecasts"}).click();
  await expect(page.getByRole("heading", {name:"Holdout accuracy"})).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"Seasonal naive"})).toContainText("0%");
  await expect(page.getByText("Future predictions (refit on all observations)")).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"2026-01-29"})).toContainText("10");
  await page.getByLabel("Warehouse / SKU").selectOption("1");
  await expect(page.getByRole("row").filter({hasText:"2026-01-29"})).toContainText("5");
  const response = await request.post("http://127.0.0.1:8000/api/v1/demand-forecast", {data:{csv_text:csv}});
  expect(response.ok()).toBeTruthy();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", {name:"Export forecast JSON"}).click();
  expect((await downloadPromise).suggestedFilename()).toBe("demand-forecast.json");
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByLabel("Daily demand CSV").fill("bad input");
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByRole("button", {name:"Compare forecasts"}).click();
  await expect(page.getByRole("alert")).toContainText("Previous report");
  await expect(page.getByRole("heading", {name:"Holdout accuracy"})).toBeVisible();
  await page.getByRole("button", {name:"Load example"}).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("heading", {name:"Holdout accuracy"})).toBeVisible();
  await page.getByLabel("Daily demand CSV").fill("bad input");
  await page.getByRole("button", {name:"Compare forecasts"}).click();
  await expect(page.getByRole("alert")).toContainText("Previous report");
  await page.getByLabel("Forecast horizon (days)").fill("8");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByLabel("Daily demand CSV").fill(csv);
  await page.getByRole("button", {name:"Compare forecasts"}).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("procurement workspace matches real allocation and retains reports on errors", async ({page, request}) => {
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button", {name:"Procurement optimization",exact:true}).click();
  const editor = page.getByLabel("Procurement configuration (JSON)");
  const raw = await editor.inputValue();
  const payload = JSON.parse(raw);
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  const response = await request.post("http://127.0.0.1:8000/api/v1/procurement-optimize",{data:payload});
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  await page.getByRole("button",{name:"Optimize procurement",exact:true}).click();
  await expect(page.getByTestId("procurement-ordered")).toHaveText(String(report.ordered_units));
  await expect(page.getByTestId("procurement-cost")).toHaveText("800¢");
  await expect(page.getByRole("row").filter({hasText:"Overseas"})).toContainText("Late");
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button",{name:"Export procurement JSON"}).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("procurement-allocation.json");
  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  expect(JSON.parse(Buffer.concat(chunks).toString("utf8"))).toEqual(report);
  await editor.fill(JSON.stringify({...payload, deadline_days:0}));
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByRole("button",{name:"Optimize procurement",exact:true}).click();
  await expect(page.getByTestId("procurement-unmet")).toHaveText("100");
  await expect(page.getByTestId("procurement-ordered")).toHaveText("0");
  await editor.fill(raw.replace(/"required_units"\s*:\s*100/, '"required_units": 100, "required_units": 0'));
  await page.getByRole("button",{name:"Optimize procurement",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("Invalid or ambiguous procurement JSON");
  await expect(page.getByTestId("procurement-unmet")).toHaveText("100");
  await editor.fill("界".repeat(6000));
  await expect(page.getByRole("alert")).toContainText("Input exceeds 16,384 UTF-8 bytes");
  await expect(page.getByRole("button",{name:"Optimize procurement",exact:true})).toBeDisabled();
  await editor.fill("{}");
  await page.getByRole("button",{name:"Optimize procurement",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("Previous report");
  await expect(page.getByTestId("procurement-unmet")).toHaveText("100");
  await page.getByRole("button",{name:"Load example"}).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByRole("button",{name:"Optimize procurement",exact:true}).click();
  await expect(page.getByTestId("procurement-ordered")).toHaveText("100");
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
});

test("replenishment workspace connects real forecasts, netting and supplier allocation", async ({page,request}) => {
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button",{name:"Replenishment planning",exact:true}).click();
  const csv = page.getByLabel("Planning demand CSV");
  const editor = page.getByLabel("Replenishment configuration (JSON)");
  const csv_text = await csv.inputValue();
  const rawConfig = await editor.inputValue();
  const config = JSON.parse(rawConfig);
  const before = await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  const response = await request.post("http://127.0.0.1:8000/api/v1/replenishment-plan",{data:{csv_text,config}});
  expect(response.ok()).toBeTruthy();
  const {report} = await response.json();
  await page.getByRole("button",{name:"Calculate replenishment plan"}).click();
  await expect(page.getByTestId("replenishment-net")).toHaveText(String(report.replenishment.net_requirement_units));
  await expect(page.getByTestId("replenishment-ordered")).toHaveText("80");
  await expect(page.getByTestId("replenishment-cost")).toHaveText("620¢");
  await expect(page.getByRole("heading",{name:"Future daily point forecasts"})).toBeVisible();
  await expect(page.getByRole("row").filter({hasText:"Overseas"})).toContainText("Late");
  const downloadPromise=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export replenishment JSON"}).click();
  const download=await downloadPromise;
  expect(download.suggestedFilename()).toBe("replenishment-plan.json");
  const stream=await download.createReadStream();
  const chunks:Buffer[]=[];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  expect(JSON.parse(Buffer.concat(chunks).toString("utf8"))).toEqual(report);
  await editor.fill(JSON.stringify({...config,on_hand_units:200}));
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByRole("button",{name:"Calculate replenishment plan"}).click();
  await expect(page.getByTestId("replenishment-net")).toHaveText("0");
  await expect(page.getByTestId("replenishment-ordered")).toHaveText("0");
  const submit = page.getByRole("button",{name:"Calculate replenishment plan"});
  for (const duplicate of [
    rawConfig.replace('"on_hand_units": 20', '"on_hand_units": 200, "on_hand_units": 20'),
    rawConfig.replace('"capacity": 60', '"capacity": 0, "capacity": 60'),
  ]) {
    expect(duplicate).not.toEqual(rawConfig);
    await editor.fill(duplicate);
    const rejected = page.waitForResponse(r=>r.url().endsWith("/api/v1/replenishment-plan")&&r.request().method()==="POST");
    await submit.click();
    const response = await rejected;
    expect(response.status()).toBe(422);
    expect(response.request().postData()).toBe(`{"csv_text":${JSON.stringify(csv_text)},"config":${duplicate}}`);
    await expect(page.getByRole("alert")).toContainText("Invalid or ambiguous replenishment JSON.");
    await expect(page.getByRole("alert")).toContainText("Previous report");
    await expect(page.getByTestId("replenishment-net")).toHaveText("0");
  }
  // Padding survives transport and counts toward the actual encoded body.
  await editor.fill(rawConfig.padEnd(16000," "));
  let requests = 0;
  const countRequest = (r:import("@playwright/test").Request) => {
    if(r.url().endsWith("/api/v1/replenishment-plan") && r.method()==="POST") requests++;
  };
  page.on("request",countRequest);
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Encoded request exceeds 16,384 bytes");
  await expect(page.getByTestId("replenishment-net")).toHaveText("0");
  expect(requests).toBe(0);
  page.off("request",countRequest);
  await editor.fill(rawConfig);
  await csv.fill("invalid history");
  await page.getByRole("button",{name:"Calculate replenishment plan"}).click();
  await expect(page.getByRole("alert")).toContainText("Previous report");
  await expect(page.getByTestId("replenishment-net")).toHaveText("0");
  await page.getByRole("button",{name:"Load example"}).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("Previous report");
  await page.getByRole("button",{name:"Calculate replenishment plan"}).click();
  await expect(page.getByTestId("replenishment-net")).toHaveText("80");
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
});

test("budget workspace compares real baseline policies and imports local training fixtures", async ({page,request}) => {
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button",{name:"Budget policy comparison",exact:true}).click();
  const editor=page.getByLabel("Budget policy configuration (JSON)");
  const raw=await editor.inputValue(), payload=JSON.parse(raw);
  const endpoint="http://127.0.0.1:8000/api/v1/budget-policy-comparison";
  const before=await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json();
  const response=await request.post(endpoint,{data:payload});
  expect(response.ok()).toBeTruthy();
  const {report}=await response.json();
  const submit=page.getByRole("button",{name:"Compare baseline policies"});
  await submit.click();
  await expect(page.getByTestId("budget-cap")).toHaveText("41¢");
  const cost=new Intl.NumberFormat("en-US",{maximumFractionDigits:2}).format(report.policies.order_up_to.mean_cost_cents)+"¢";
  await expect(page.getByTestId("budget-cost-order_up_to")).toHaveText(cost);
  await page.getByLabel("Policy detail").selectOption("order_up_to");
  await expect(page.getByRole("heading",{name:"SKU and episode detail"})).toBeVisible();
  const downloadPromise=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export budget report JSON"}).click();
  const download=await downloadPromise;
  expect(download.suggestedFilename()).toBe("budget-policy-comparison.json");
  const stream=await download.createReadStream();
  const chunks:Buffer[]=[];
  for await(const chunk of stream)chunks.push(Buffer.from(chunk));
  expect(JSON.parse(Buffer.concat(chunks).toString("utf8"))).toEqual(report);
  await editor.fill(raw.replace('"daily_budget_cents": 20','"daily_budget_cents": 20, "daily_budget_cents": 0'));
  await expect(page.getByRole("status")).toContainText("Previous report");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Invalid or ambiguous budget policy JSON");
  await expect(page.getByTestId("budget-cap")).toHaveText("41¢");
  await editor.fill(JSON.stringify({...payload, daily_budget_cents:0, episode_budget_cents:0}));
  await submit.click();
  await expect(page.getByTestId("budget-cap")).toHaveText("0¢");
  // Browser-only fixture: use a heuristic's genuine episode data to test the imported shape,
  // not as a claim about any trained PPO checkpoint.
  const {seeds,...input}=payload;
  const fixture={schema_version:1,scenario_version:1,kind:"budget_inventory_training",
    algorithm:"ppo",agent_seed:42,train_seeds:[7,8],eval_seeds:seeds,
    input:{...input,train_seeds:[7,8],eval_seeds:seeds},
    evaluation:{...report.policies,ppo:report.policies.order_up_to}};
  let requests=0;
  page.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/api/"))requests++;});
  const file=page.getByLabel("Training results JSON");
  const upload=async(data:unknown)=>file.setInputFiles({name:"results.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(data))});
  expect(parseBudgetReport(fixture).policies).toHaveLength(4);
  // Keep all original episode accounting valid while making the claimed daily
  // cap incompatible with the existing positive purchases.
  for(const cap of [0,1]){
    const impossible={...fixture,input:{...fixture.input,daily_budget_cents:cap}};
    expect(()=>parseBudgetReport(impossible)).toThrow("Invalid or unsupported budget report");
  }
  const badComponent=structuredClone(fixture);
  badComponent.evaluation.ppo.episodes[0].per_sku.A.holding_cost_cents+=1;
  expect(()=>parseBudgetReport(badComponent)).toThrow("Invalid or unsupported budget report");
  const mixedHorizon=structuredClone(fixture);
  mixedHorizon.input.skus[0].config.horizon=5;
  expect(()=>parseBudgetReport(mixedHorizon)).toThrow("Invalid or unsupported budget report");
  await upload(fixture);
  await expect(page.getByTestId("budget-source")).toContainText("Imported PPO");
  await expect(page.getByTestId("budget-cost-ppo")).toHaveText(cost);
  await page.getByLabel("Policy detail").selectOption("ppo");
  expect(requests).toBe(0);
  const invalid=JSON.parse(JSON.stringify(fixture));
  invalid.evaluation.ppo.episodes[0].remaining_episode_budget_cents=-1;
  await upload(invalid);
  await expect(page.getByRole("alert")).toContainText("Invalid or unsupported budget report");
  await expect(page.getByTestId("budget-cost-ppo")).toHaveText(cost);
  await upload({kind:"budget_inventory_benchmark"});
  await expect(page.getByRole("alert")).toContainText("Invalid or unsupported budget report");
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(await (await request.get("http://127.0.0.1:8000/api/v1/runs")).json()).toEqual(before);
});

test("budget report keeps precision for large integer costs and paired deltas", async ({request}) => {
  const payload={daily_budget_cents:0,episode_budget_cents:0,targets:{A:0},
    seeds:Array.from({length:20},(_,i)=>i),
    skus:[{sku_id:"A",config:{horizon:201,initial_stock:0,max_order:0,holding:0,
      shortage:999983,unit_order:0,fixed_order:0,initial_receipts:[]},
      demand:[{value:999979,weight:1}],lead_time:[{value:1,weight:1}]}]};
  const response=await request.post("http://127.0.0.1:8000/api/v1/budget-policy-comparison",{data:payload});
  expect(response.ok()).toBeTruthy();
  const {report}=await response.json();
  const expected=201*999979*999983;
  expect(expected).toBe(200992362071757);
  expect(parseBudgetReport(report).policies.every(policy=>policy.meanCost===expected)).toBeTruthy();
  // Expand the deterministic episode into a synthetic, matched 100-seed fixture.
  // Each cost is safe, but the sum exceeds the safe integer range, exercising
  // exact accumulation separately from the smaller real API regression above.
  const fixture=structuredClone(report);
  fixture.seeds=Array.from({length:100},(_,i)=>i);
  for(const name of Object.keys(fixture.policies)){
    const episode=fixture.policies[name].episodes[0];
    fixture.policies[name].episodes=fixture.seeds.map((seed:number)=>({...structuredClone(episode),seed}));
  }
  expect(Number.isSafeInteger(expected)).toBeTruthy();
  expect(BigInt(expected)*BigInt(fixture.seeds.length)>BigInt(Number.MAX_SAFE_INTEGER)).toBeTruthy();
  expect(parseBudgetReport(fixture).policies.every(policy=>policy.meanCost===expected)).toBeTruthy();
  // Zero the cost components of one policy to exercise a large negative paired
  // difference whose sum also exceeds the safe integer range.
  for(const row of fixture.policies.order_up_to.episodes){
    row.total_cost_cents=0;row.shortage_cost_cents=0;
    row.per_sku.A.total_cost_cents=0;row.per_sku.A.shortage_cost_cents=0;
  }
  const policy=parseBudgetReport(fixture).policies.find(p=>p.name==="order_up_to")!;
  expect(policy.meanCost).toBe(0);
  expect(policy.delta).toBe(-expected);
});

// Derive fixture baseline rows from the real API. The learned run aggregates
// are synthetic (not a claim of trained model performance).
async function benchmarkFixture(request:import("@playwright/test").APIRequestContext,zeroDemand=false){
  const config={daily_budget_cents:20,episode_budget_cents:41,targets:{A:7},
    seeds:[90,91],skus:[{sku_id:"A",config:{horizon:4,initial_stock:3,max_order:6,holding:2,
      shortage:12,unit_order:3,fixed_order:2,initial_receipts:[]},
      demand:[{value:zeroDemand?0:4,weight:1}],lead_time:[{value:1,weight:1}]}]};
  const response=await request.post("http://127.0.0.1:8000/api/v1/budget-policy-comparison",{data:config});
  expect(response.ok()).toBeTruthy();
  const {report}=await response.json();
  const {seeds:eval_seeds,...input}=config;
  const agent_seeds=[7,8],train_seeds=[10,11];
  const algorithms=Object.fromEntries(["dqn","ppo"].map((name,i)=>[name,{runs:agent_seeds.map((seed,j)=>{
    const base=report.policies.no_order;
    const cost=base.mean_cost_cents+2*i+4*j;
    return {agent_seed:seed,actual_timesteps:128,mean_cost_cents:cost,mean_purchase_spend_cents:0,
      unit_fill_rate:base.unit_fill_rate,mean_projected_steps:j,
      paired_cost_delta_vs_baselines_cents:Object.fromEntries(Object.entries(report.policies).map(([key,value])=>
        [key,cost-(value as {mean_cost_cents:number}).mean_cost_cents]))};
  })}]));
  return {schema_version:1,kind:"budget_inventory_benchmark",input:{...input,train_seeds,eval_seeds},
    train_seeds,eval_seeds,agent_seeds,requested_timesteps_per_run:128,baselines:report.policies,algorithms};
}

test("benchmark parser validates matched run rows and recomputes statistics",async({request})=>{
  const fixture=await benchmarkFixture(request);
  const parsed=parseBudgetBenchmark(fixture);
  expect(parsed.algorithms[0].cost.mean).toBe(fixture.algorithms.dqn.runs[0].mean_cost_cents+2);
  expect(parsed.algorithms[0].cost.sampleStd).toBeCloseTo(Math.sqrt(8));
  expect(parsed.pairedStats).toEqual({mean:2,sampleStd:0,definedRuns:2});
  expect(stats([null,null])).toEqual({mean:null,sampleStd:null,definedRuns:0});
  expect(stats([null,0.5])).toEqual({mean:0.5,sampleStd:null,definedRuns:1});
  const zeroDemand=await benchmarkFixture(request,true);
  expect(parseBudgetBenchmark(zeroDemand).algorithms[0].fill).toEqual({mean:null,sampleStd:null,definedRuns:0});
  const mutations:((value:typeof fixture)=>void)[]=[
    data=>{data.agent_seeds[1]=data.agent_seeds[0];},
    data=>{data.algorithms.ppo.runs.reverse();},
    data=>{data.algorithms.dqn.runs[0].actual_timesteps=127;},
    data=>{data.algorithms.dqn.runs[0].mean_purchase_spend_cents=42;},
    data=>{data.algorithms.dqn.runs[0].paired_cost_delta_vs_baselines_cents.no_order+=100;},
    data=>{data.algorithms.dqn.runs[0].mean_projected_steps=5;},
    data=>{data.input.eval_seeds[0]=10;},
    data=>{data.baselines.no_order.episodes[0].remaining_episode_budget_cents=-1;},
  ];
  for(const mutate of mutations){
    const invalid=structuredClone(fixture);mutate(invalid);
    expect(()=>parseBudgetBenchmark(invalid)).toThrow();
  }
});

test("benchmark summary imports locally, displays five policies, and exports the original",async({page,request})=>{
  const fixture=await benchmarkFixture(request);
  await page.goto("/");
  await expect(page.getByText("Local API online")).toBeVisible();
  await page.getByRole("button",{name:"Budget policy comparison",exact:true}).click();
  let posts=0;
  page.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/api/"))posts++;});
  const file=page.getByLabel("Benchmark summary JSON");
  const upload=async(data:unknown)=>file.setInputFiles({name:"summary.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(data))});
  await upload(fixture);
  await expect(page.getByTestId("budget-source")).toContainText("Imported multi-seed benchmark");
  await expect(page.getByTestId("benchmark-runs")).toHaveText("4");
  await expect(page.getByTestId("benchmark-paired-mean")).toHaveText("2¢");
  for(const name of ["no_order","order_up_to","shortage_priority","dqn","ppo"])
    await expect(page.getByTestId(`benchmark-cost-${name}`)).toBeVisible();
  await expect(page.getByRole("heading",{name:"Policy statistics"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Matched agent-seed comparison"})).toBeVisible();
  const downloadPromise=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export budget report JSON"}).click();
  const download=await downloadPromise;
  expect(download.suggestedFilename()).toBe("budget-benchmark-summary.json");
  const stream=await download.createReadStream();const chunks:Buffer[]=[];
  for await(const chunk of stream)chunks.push(Buffer.from(chunk));
  expect(JSON.parse(Buffer.concat(chunks).toString("utf8"))).toEqual(fixture);
  await upload({...fixture,agent_seeds:[7,7]});
  await expect(page.getByRole("alert")).toContainText("Previous report");
  await expect(page.getByTestId("benchmark-runs")).toHaveText("4");
  expect(posts).toBe(0);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button",{name:"Compare baseline policies"}).click();
  await expect(page.getByTestId("budget-source")).toHaveText("Baseline simulation");
  await expect(page.getByTestId("benchmark-runs")).toHaveCount(0);
});
