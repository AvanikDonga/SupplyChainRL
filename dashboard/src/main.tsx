import React, { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api";
import type { Health, Metric, RiskRequest, RunSummary, Selected } from "./api";
import { OptimizationWorkspace } from "./optimization";
import { PortfolioWorkspace } from "./portfolio";
import { NetworkWorkspace } from "./network";
import { TransferWorkspace } from "./transfers";
import { EchelonWorkspace } from "./echelon";
import { DisruptionWorkspace } from "./disruption";
import { RecoveryWorkspace } from "./recovery";
import { ForecastWorkspace } from "./forecast";
import { ProcurementWorkspace } from "./procurement";
import { ReplenishmentWorkspace } from "./replenishment";
import { BudgetPolicyWorkspace } from "./budget-policy";
import "./styles.css";

const defaults: RiskRequest = { episodes: 200, seed: 200000, bootstrap_samples: 200,
  service_target: 0.95, backend: "python", workers: 1 };
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const percentage = (value: number | null | undefined) => value == null ? "—" : (value * 100).toFixed(1) + "%";
const cents = (value: number | null | undefined) => value == null ? "—" : number.format(value) + "¢";
const label = (value: string) => ({ no_order: "No order", nominal_target: "Nominal target",
  buffered_target: "Buffered target", order_up_to: "Order up to", dqn: "DQN", ppo: "PPO",
  nominal: "Nominal", supplier_disruption: "Supplier disruption", demand_surge: "Demand surge",
  combined_stress: "Combined stress", initial_stock_shortage: "Initial stock shortage", heldout: "Held-out evaluation",
  python: "Python", rust_replay: "Rust", sb3: "SB3" }[value] ??
  value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()));
const errorText = (error: unknown) => error instanceof Error ? error.message : "An unexpected error occurred.";
const policyColor = (name: string) => name === "no_order" ? "neutral" : name.startsWith("buffered") ? "accent" : "blue";

function App() {
  const [mode, setMode] = useState<"risk" | "optimize" | "portfolio" | "echelon" | "disruption" | "recovery" | "network" | "transfers" | "forecast" | "procurement" | "replenishment" | "budget">("risk");
  const [optimizing, setOptimizing] = useState(false);
  const [settings, setSettings] = useState(defaults);
  const [health, setHealth] = useState<Health | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selected, setSelected] = useState<Selected | null>(null);
  const [scenario, setScenario] = useState("");
  const [busy, setBusy] = useState<"connect" | "run" | "load" | null>("connect");
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<"all" | "risk" | "training">("all");
  const locked = useRef(false);

  function display(data: Selected) {
    setSelected(data);
    setScenario(data.metrics.some(m => m.scenario === "nominal") ? "nominal" : data.metrics[0]?.scenario ?? "");
  }
  async function read(id: string): Promise<Selected> {
    const [run, metrics] = await Promise.all([api.run(id), api.metrics(id)]);
    return { ...run, metrics };
  }
  async function connect() {
    if (locked.current) return;
    locked.current = true; setBusy("connect"); setError("");
    try {
      const [status, list] = await Promise.all([api.health(), api.runs()]);
      setHealth(status); setRuns(list);
      if (status.native_backend === false) setSettings(s => ({ ...s, backend: "python", workers: 1 }));
      if (list.length && !selected) display(await read(list[0].run_id));
    } catch (e) {
      setHealth(null); setError(errorText(e) + " Check that the local API is running.");
    } finally { locked.current = false; setBusy(null); }
  }
  useEffect(() => { void connect(); }, []);
  async function choose(id: string) {
    if (locked.current) return;
    locked.current = true; setBusy("load"); setError("");
    try { display(await read(id)); } catch (e) { setError(errorText(e)); }
    finally { locked.current = false; setBusy(null); }
  }
  async function simulate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked.current || !health) return;
    locked.current = true; setBusy("run"); setError("");
    try {
      const run = await api.create(settings);
      const metrics = await api.metrics(run.run_id);
      display({ ...run, metrics });
      setRuns(await api.runs());
    } catch (e) { setError(errorText(e)); }
    finally { locked.current = false; setBusy(null); }
  }
  function download() {
    if (!selected) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(selected.report, null, 2)],
      { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url; link.download = "experiment-" + selected.run_id.slice(0, 12) + ".json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const scenarios = [...new Set(selected?.metrics.map(m => m.scenario) ?? [])];
  const metrics = selected?.metrics.filter(m => m.scenario === scenario) ?? [];
  const bestFill = [...metrics].filter(m => m.unit_fill_rate !== null)
    .sort((a, b) => (b.unit_fill_rate ?? 0) - (a.unit_fill_rate ?? 0))[0];
  const lowestCost = [...metrics].sort((a, b) => a.mean_cost_cents - b.mean_cost_cents)[0];
  const scenarioData = selected?.report.scenarios?.[scenario];
  const meta = runs.find(r => r.run_id === selected?.run_id);
  const visibleRuns = runs.filter(r => filter === "all" || r.kind === filter);
  const update = <K extends keyof RiskRequest>(key: K, value: RiskRequest[K]) =>
    setSettings(prev => ({ ...prev, [key]: value }));

  return <div className="shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true"><i/><i/><i/></span>
        <div><strong>SupplyChainRL</strong><span>Inventory risk &amp; policy evaluation</span></div>
      </div>
      <div className="header-right"><span className={"connection " + (health ? "online" : "")}>
        <i/>{busy === "connect" ? "Connecting…" : health ? "Local API online" : "API offline"}</span>
        <a href="/docs" target="_blank" rel="noreferrer">API docs ↗</a></div>
    </header>
    <nav className="workspace-nav" aria-label="Workspace">
      <button type="button" aria-pressed={mode === "risk"} disabled={!!busy || optimizing}
        onClick={() => setMode("risk")}>Risk simulations</button>
      <button type="button" aria-pressed={mode === "optimize"} disabled={!!busy || optimizing}
        onClick={() => setMode("optimize")}>Inventory optimization</button>
      <button type="button" aria-pressed={mode === "portfolio"} disabled={!!busy || optimizing}
        onClick={() => setMode("portfolio")}>Multi-SKU planning</button>
      <button type="button" aria-pressed={mode === "network"} disabled={!!busy || optimizing}
        onClick={() => setMode("network")}>Warehouse network</button>
      <button type="button" aria-pressed={mode === "transfers"} disabled={!!busy || optimizing}
        onClick={() => setMode("transfers")}>Stock transfers</button>
      <button type="button" aria-pressed={mode === "echelon"} disabled={!!busy || optimizing}
        onClick={() => setMode("echelon")}>Two-echelon planning</button>
      <button type="button" aria-pressed={mode === "disruption"} disabled={!!busy || optimizing}
        onClick={() => setMode("disruption")}>Supplier disruption planning</button>
      <button type="button" aria-pressed={mode === "recovery"} disabled={!!busy || optimizing}
        onClick={() => setMode("recovery")}>Recovery optimization</button>
      <button type="button" aria-pressed={mode === "forecast"} disabled={!!busy || optimizing}
        onClick={() => setMode("forecast")}>Demand forecasting</button>
      <button type="button" aria-pressed={mode === "procurement"} disabled={!!busy || optimizing}
        onClick={() => setMode("procurement")}>Procurement optimization</button>
      <button type="button" aria-pressed={mode === "replenishment"} disabled={!!busy || optimizing}
        onClick={() => setMode("replenishment")}>Replenishment planning</button>
      <button type="button" aria-pressed={mode === "budget"} disabled={!!busy || optimizing}
        onClick={() => setMode("budget")}>Budget policy comparison</button>
    </nav>
    {mode === "optimize" ? <OptimizationWorkspace online={!!health} connecting={busy === "connect"}
      reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "portfolio" ? <PortfolioWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "network" ? <NetworkWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "transfers" ? <TransferWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "echelon" ? <EchelonWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "disruption" ? <DisruptionWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "recovery" ? <RecoveryWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "forecast" ? <ForecastWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "procurement" ? <ProcurementWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "replenishment" ? <ReplenishmentWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : mode === "budget" ? <BudgetPolicyWorkspace online={!!health}
      connecting={busy === "connect"} reconnect={() => void connect()} onBusy={setOptimizing}/> : <div className="workspace">
      <aside className="sidebar">
        <section className="control-panel">
          <h2>New simulation</h2>
          <p className="muted">Configure a seeded stress test.</p>
          <form onSubmit={simulate}>
            <fieldset disabled={!!busy || !health}>
              <label>Compute engine<select value={settings.backend} onChange={e => {
                const backend = e.target.value as RiskRequest["backend"];
                setSettings(s => ({ ...s, backend, workers: backend === "python" ? 1 : 4 }));
              }}><option value="python">Python reference</option><option value="rust" disabled={!health?.native_backend}>Rust parallel{!health?.native_backend ? " (unavailable)" : ""}</option></select></label>
              {settings.backend === "rust" && <label>Workers<input type="number" min="1" max="8" step="1" required value={settings.workers}
                onChange={e => update("workers", e.target.valueAsNumber)}/></label>}
              <label>Episodes per policy<input type="number" min="2" max="500" step="1" required value={Number.isNaN(settings.episodes) ? "" : settings.episodes}
                onChange={e => update("episodes", e.target.valueAsNumber)}/></label>
              <label>Random seed<input type="number" min="0" max="4294967295" step="1" required value={Number.isNaN(settings.seed) ? "" : settings.seed}
                onChange={e => update("seed", e.target.valueAsNumber)}/></label>
              <label>Bootstrap samples<input type="number" min="1" max="500" step="1" required value={Number.isNaN(settings.bootstrap_samples) ? "" : settings.bootstrap_samples}
                onChange={e => update("bootstrap_samples", e.target.valueAsNumber)}/></label>
              <label>Service target <span className="field-value">{percentage(settings.service_target)}</span>
                <input type="range" min="0" max="1" step="0.01" value={settings.service_target}
                  onChange={e => update("service_target", e.target.valueAsNumber)}/></label>
              <button className="primary" type="submit">{busy === "run" ? "Running simulation…" : "Run simulation"}<span aria-hidden="true">→</span></button>
            </fieldset>
          </form>
          <p className="small muted">Synthetic scenarios · no external data required</p>
        </section>
        <section className="history">
          <div className="section-title"><h2>Experiments</h2><button className="text-button" onClick={() => void connect()} disabled={!!busy}>Refresh</button></div>
          <label className="sr-only" htmlFor="kind">Filter experiments</label>
          <select id="kind" value={filter} onChange={e => setFilter(e.target.value as typeof filter)}>
            <option value="all">All runs</option><option value="risk">Risk simulations</option><option value="training">Training runs</option>
          </select>
          <div className="history-list">
            {visibleRuns.map(run => <button key={run.run_id} className={"history-item " + (run.run_id === selected?.run_id ? "active" : "")}
              disabled={!!busy} onClick={() => void choose(run.run_id)} aria-pressed={run.run_id === selected?.run_id}>
                <div><strong>{run.kind === "training" ? label(run.algorithm ?? "training") + " training" : "Risk simulation"}</strong><span>{label(run.backend)} · {run.episode_count} episodes</span></div>
                <small>{run.run_id.slice(0, 7)}</small></button>)}
            {!visibleRuns.length && <p className="muted small">No saved experiments yet.</p>}
          </div>
        </section>
      </aside>

      <main>
        {error && <div className="notice" role="alert"><span>{error}</span><button onClick={() => void connect()} disabled={!!busy}>Reconnect</button></div>}
        <div className="page-heading"><div><p className="eyebrow">Experiment workspace</p><h1>Inventory performance</h1>
          <p className="muted">Compare service levels, operating cost and disruption risk.</p></div>
          <button className="secondary" disabled={!selected} onClick={download}>Export JSON <span aria-hidden="true">↓</span></button>
        </div>
        {!selected ? <section className="empty panel"><div className="empty-icon">▥</div><h2>{busy === "connect" ? "Connecting to experiments…" : "No experiment selected"}</h2>
          <p>Run a synthetic simulation using the settings on the left, or select a saved experiment to explore its results.</p></section> :
          <>
            <div className="run-context"><span><strong>{selected.report.report_type === "learned_stress_v1" ? "Learned-policy stress test" : selected.report.algorithm ? label(selected.report.algorithm) + " training" : "Monte Carlo simulation"}</strong> · {label(selected.report.backend ?? meta?.backend ?? "python")}</span>
              <span className="context-id">Run {selected.run_id.slice(0, 10)} · {meta?.episode_count ?? selected.report.episodes_per_scenario_policy ?? selected.report.eval_seeds?.length ?? "—"} episodes / policy</span>
            </div>
            <div className="scenario-tabs" role="group" aria-label="Scenario">
              {scenarios.map(name => <button key={name} aria-pressed={name === scenario} className={name === scenario ? "chosen" : ""}
                onClick={() => setScenario(name)}>{label(name)}</button>)}
            </div>
            <div className="kpis">
              <section className="kpi panel"><span>Highest fill rate</span><strong>{percentage(bestFill?.unit_fill_rate)}</strong>
                <small>{bestFill ? label(bestFill.policy) : "No eligible demand"}</small></section>
              <section className="kpi panel"><span>Lowest mean cost</span><strong>{cents(lowestCost?.mean_cost_cents)}</strong>
                <small>{lowestCost ? label(lowestCost.policy) : "Not available"}</small></section>
              <section className="kpi panel"><span>Service failure rate</span><strong className={(bestFill?.service_failure_probability ?? 0) > 0 ? "risk-text" : ""}>{percentage(bestFill?.service_failure_probability)}</strong>
                <small>{bestFill ? label(bestFill.policy) : "Not available"}{selected.report.service_target !== undefined ? " · " + percentage(selected.report.service_target) + " target" : ""}</small></section>
            </div>
            <div className="charts">
              <section className="panel chart"><div><h2>Unit fill rate</h2><p className="muted small">Demand served across episodes</p></div>
                <BarChart rows={metrics} metric="unit_fill_rate" target={selected.report.service_target}/></section>
              <section className="panel chart"><div><h2>Mean episode cost</h2><p className="muted small">Synthetic cost in cents · lower is better</p></div>
                <BarChart rows={metrics} metric="mean_cost_cents"/></section>
            </div>
            <section className="panel table-panel"><div className="panel-heading"><h2>Policy comparison</h2><span className="muted small">{label(scenario)}</span></div>
              <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Fill rate</th><th>Mean cost (¢)</th><th>P95 cost (¢)</th><th>Service failure</th><th>Lost units</th></tr></thead>
                <tbody>{metrics.map(row => <tr key={row.policy}>
                  <th><span className={"dot " + policyColor(row.policy)}/>{label(row.policy)}</th><td>{percentage(row.unit_fill_rate)}</td>
                  <td>{number.format(row.mean_cost_cents)}</td><td>{row.p95_cost_cents == null ? "—" : number.format(row.p95_cost_cents)}</td>
                  <td className={(row.service_failure_probability ?? 0) > 0 ? "risk-text" : ""}>{percentage(row.service_failure_probability)}</td><td>{integer.format(row.total_lost_units)}</td>
                </tr>)}</tbody></table></div></section>
            {scenarioData && <section className="panel scenario-detail"><div><h2>Scenario inputs</h2><dl>
              <div><dt>Supplier full shipment</dt><dd>{percentage(scenarioData.config.supplier_fill_prob)}</dd></div>
              <div><dt>Maximum period demand</dt><dd>{scenarioData.config.max_demand} units</dd></div>
              <div><dt>Lead time</dt><dd>{scenarioData.config.lead_time} periods</dd></div>
              {scenarioData.config.initial_stock !== undefined && <div><dt>Initial stock</dt><dd>{scenarioData.config.initial_stock} units</dd></div>}</dl></div>
              <div><h2>Buffered vs. nominal cost</h2><dl>
                <div><dt>Mean paired difference</dt><dd>{cents(scenarioData.buffered_vs_nominal.mean_candidate_minus_reference_cents)}</dd></div>
                <div><dt>95% bootstrap interval</dt><dd>{scenarioData.buffered_vs_nominal.bootstrap_95pct_interval_cents.map(cents).join(" to ")}</dd></div>
                <div><dt>Buffered cheaper</dt><dd>{percentage(scenarioData.buffered_vs_nominal.candidate_cheaper_fraction)}</dd></div></dl></div>
            </section>}
            {scenarioData?.learned_vs_nominal && <section className="panel table-panel">
              <div className="panel-heading"><h2>Learned policies vs. nominal target</h2></div>
              <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Mean cost difference</th><th>95% bootstrap interval</th><th>Cheaper episodes</th></tr></thead>
                <tbody>{Object.entries(scenarioData.learned_vs_nominal).map(([policy, difference]) => <tr key={policy}>
                  <th>{label(policy)}</th><td>{cents(difference.mean_candidate_minus_reference_cents)}</td>
                  <td>{difference.bootstrap_95pct_interval_cents.map(cents).join(" to ")}</td>
                  <td>{percentage(difference.candidate_cheaper_fraction)}</td>
                </tr>)}</tbody></table></div></section>}
            <p className="scope">Synthetic research results only. Cost and service tradeoffs are not production recommendations.</p>
          </>}
        {busy === "run" && <p className="sr-only" role="status">Simulation running</p>}
      </main>
    </div>}
  </div>;
}

function BarChart({ rows, metric, target }: { rows: Metric[]; metric: "unit_fill_rate" | "mean_cost_cents"; target?: number }) {
  const isFill = metric === "unit_fill_rate";
  const max = isFill ? 1 : Math.max(1, ...rows.map(r => r.mean_cost_cents));
  return <div className="bar-chart">{rows.map(row => {
    const value = row[metric];
    return <div className="bar-row" key={row.policy}>
      <div className="bar-label"><span>{label(row.policy)}</span><strong>{isFill ? percentage(value) : cents(value)}</strong></div>
      <div className="bar-track"><div className={"bar-fill " + policyColor(row.policy)}
        style={{ width: (value === null ? 0 : Math.max(0, Math.min(100, value / max * 100))) + "%" }}/>
        {isFill && target !== undefined && <span className="target" style={{ left: Math.min(100, Math.max(0, target * 100)) + "%" }} />}</div>
    </div>;
  })}{isFill && target !== undefined && <div className="chart-key"><i/> {percentage(target)} service target</div>}</div>;
}

createRoot(document.getElementById("root")!).render(<App />);
