import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type { InventoryConfig, OptimizationReport } from "./api";

const configDefaults: InventoryConfig = {
  horizon: 30, initial_stock: 12, max_order: 10, max_demand: 8, lead_time: 2,
  supplier_fill_prob: .8, holding: 5, shortage: 80, unit_order: 12, fixed_order: 20,
};
const configFields: [keyof InventoryConfig, string, number, number, number][] = [
  ["horizon", "Horizon (periods)", 1, 1000000, 1],
  ["initial_stock", "Initial stock (units)", 0, 1000000, 1],
  ["max_order", "Maximum order (units)", 1, 1000000, 1],
  ["max_demand", "Maximum demand (units)", 0, 1000000, 1],
  ["lead_time", "Lead time (periods)", 1, 1000000, 1],
  ["supplier_fill_prob", "Supplier full shipment probability", 0, 1, .01],
  ["holding", "Holding cost (¢)", 0, 1000000, 1],
  ["shortage", "Shortage cost (¢)", 0, 1000000, 1],
  ["unit_order", "Unit order cost (¢)", 0, 1000000, 1],
  ["fixed_order", "Fixed order cost (¢)", 0, 1000000, 1],
];
const pct = (value: number | null | undefined) => value == null ? "—" : (value * 100).toFixed(1) + "%";
const cost = (value: number | undefined) => value == null ? "—" : value.toLocaleString("en-US", {maximumFractionDigits: 2}) + "¢";
const defaults = { min: 0, max: 50, step: 2, episodes: 100, tuning: 300000, test: 400000, service: .95 };

function NumericField({ label, value, min, max, step = 1, change }: {
  label: string; value: number; min: number; max: number; step?: number; change: (n: number) => void;
}) {
  return <label>{label}<input type="number" required value={Number.isNaN(value) ? "" : value}
    min={min} max={max} step={step} onChange={e => change(e.target.valueAsNumber)}/></label>;
}

export function OptimizationWorkspace({ online, connecting, reconnect, onBusy }: {
  online: boolean; connecting: boolean; reconnect: () => void; onBusy: (busy: boolean) => void;
}) {
  const [settings, setSettings] = useState(defaults);
  const [config, setConfig] = useState(configDefaults);
  const [report, setReport] = useState<OptimizationReport | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const update = (key: keyof typeof defaults) => (value: number) => setSettings(s => ({ ...s, [key]: value }));
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current) return;
    setError("");
    const {min, max, step, episodes, tuning, test, service} = settings;
    const count = Math.floor((max - min) / step) + 1;
    if (![min, max, step, episodes, tuning, test].every(Number.isSafeInteger)
        || min < 0 || max < min || step < 1 || count < 1 || count > 100
        || Math.abs(test - tuning) < episodes) {
      setError("Use 1–100 targets in an ascending grid and nonoverlapping tuning/test seeds.");
      return;
    }
    locked.current = true; setBusy(true); onBusy(true);
    try {
      const result = await api.optimize({targets: Array.from({length: count}, (_, i) => min + i * step),
        config, episodes, tuning_seed: tuning, test_seed: test, service_target: service});
      setReport(result.report);
    } catch (e) { setError(e instanceof Error ? e.message : "Optimization failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}));
    const link = document.createElement("a"); link.href = url; link.download = "inventory-optimization.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const selected = report?.selected_tuning;
  const held = report?.held_out;
  return <div className="workspace optimization-workspace">
    <aside className="sidebar">
      <form onSubmit={submit}><fieldset disabled={!online || busy || connecting}>
        <h2>Target search</h2>
        <NumericField label="Minimum target" value={settings.min} min={0} max={1000000} change={update("min")}/>
        <NumericField label="Maximum target" value={settings.max} min={0} max={1000000} change={update("max")}/>
        <NumericField label="Target step" value={settings.step} min={1} max={1000000} change={update("step")}/>
        <NumericField label="Episodes per evaluation" value={settings.episodes} min={2} max={500} change={update("episodes")}/>
        <NumericField label="Service target (0–1)" value={settings.service} min={0} max={1} step={.01} change={update("service")}/>
        <NumericField label="Tuning seed" value={settings.tuning} min={0} max={4294967295} change={update("tuning")}/>
        <NumericField label="Held-out seed" value={settings.test} min={0} max={4294967295} change={update("test")}/>
        <details className="scenario-settings"><summary>Scenario and cost parameters</summary>
          <div className="scenario-fields">{configFields.map(([key, label, min, max, step]) =>
            <NumericField key={key} label={label} value={config[key]} min={min} max={max} step={step}
              change={v => setConfig(c => ({ ...c, [key]: v }))}/>)}</div>
        </details>
        <button className="primary" type="submit">{busy ? "Optimizing…" : "Optimize inventory"}<span aria-hidden="true">→</span></button>
      </fieldset></form>
      <p className="small muted optimization-note">Synthetic data · Python reference · Results are not saved to experiment history.</p>
    </aside>
    <main>
      {!online && <div className="notice" role="alert"><span>Local API unavailable.</span>
        <button disabled={connecting} onClick={reconnect}>Reconnect</button></div>}
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      <div className="page-heading"><div><h1>Inventory optimization</h1>
        <p className="muted">Find the lowest simulated cost meeting the tuning service target.</p></div>
        <button className="secondary" disabled={!report || busy} onClick={download}>Export optimization JSON ↓</button></div>
      {busy && <p role="status" className="muted">Running optimization on the local API…</p>}
      {!report ? <section className="panel empty"><h2>No optimization report</h2>
        <p>Set the target range, scenario parameters and service target, then run the search.</p></section> : <>
        <div className="run-context"><span>{report.candidates.length} targets · {report.episodes_per_evaluation} episodes per evaluation</span>
          <span>Service target {pct(report.service_target)} · Tuning seed {report.tuning_seed_start} · Held-out seed {report.test_seed_start}</span></div>
        <div className="kpis">
          <section className="kpi panel"><span>Selected inventory target</span><strong data-testid="selected-target">{selected ? selected.target_units + " units" : "None"}</strong>
            <small>{selected ? "Lowest feasible tuning cost" : "No feasible tuning candidate"}</small></section>
          <section className="kpi panel"><span>Held-out aggregate fill</span><strong data-testid="held-out-fill">{pct(held?.metrics.aggregate_fill_rate)}</strong>
            <small>{held ? held.meets_aggregate_fill_target ? "Meets aggregate target" : "Below aggregate target or undefined fill" : "Not evaluated"}</small></section>
          <section className="kpi panel"><span>Held-out mean cost</span><strong>{cost(held?.metrics.mean_cost_cents)}</strong>
            <small>Episode service failure: {pct(held?.metrics.service_failure_probability)}</small></section>
        </div>
        <Frontier report={report}/>
        <section className="panel table-panel"><div className="panel-heading"><h2>Tuning candidate comparison</h2><span className="small muted">{report.pareto_frontier_tuning.length} frontier targets</span></div>
          <div className="table-scroll"><table><thead><tr><th>Target (units)</th><th>Fill rate</th><th>Mean cost</th><th>Service failure</th><th>Meets target</th><th>Frontier</th></tr></thead>
            <tbody>{report.candidates.map(row => <tr key={row.target_units}><th>{row.target_units}{row.target_units === selected?.target_units ? " (selected)" : ""}</th>
              <td>{pct(row.metrics.aggregate_fill_rate)}</td><td>{cost(row.metrics.mean_cost_cents)}</td>
              <td>{pct(row.metrics.service_failure_probability)}</td><td>{row.meets_aggregate_fill_target ? "Yes" : "No"}</td>
              <td>{report.pareto_frontier_tuning.some(r => r.target_units === row.target_units) ? "Yes" : "—"}</td></tr>)}</tbody>
          </table></div></section>
        <p className="scope">Tuning results are synthetic and do not guarantee future performance. Only the selected policy is evaluated on held-out seeds.</p>
      </>}
    </main>
  </div>;
}

function Frontier({report}: {report: OptimizationReport}) {
  const eligible = report.candidates.filter(r => r.metrics.aggregate_fill_rate !== null);
  const targets = new Set(report.pareto_frontier_tuning.map(r => r.target_units));
  const maxCost = Math.max(1, ...eligible.map(r => r.metrics.mean_cost_cents));
  return <section className="panel chart frontier-panel"><h2>Cost–service frontier (tuning)</h2>
    <p className="small muted">Lower cost and higher fill are preferred. Green: nondominated targets; blue: other candidates. Exact values in the table below.</p>
    {eligible.length === 0 ? <p className="optimization-note">No defined fill rates to plot.</p> : <>
      <div className="frontier-layout" role="img" aria-label="Scatter plot of tuning mean cost and aggregate fill rate">
        <div className="frontier-y">{[100,75,50,25,0].map(n => <span key={n}>{n}%</span>)}</div>
        <div className="frontier-plot">
          <span className="frontier-service" style={{bottom: (report.service_target * 100) + "%"}}/>
          {eligible.map(r => <span key={r.target_units}
            className={"frontier-point " + (targets.has(r.target_units) ? "frontier-optimal" : "")}
            style={{left: (r.metrics.mean_cost_cents / maxCost * 100) + "%", bottom: ((r.metrics.aggregate_fill_rate ?? 0) * 100) + "%"}}
            title={r.target_units + " units: " + cost(r.metrics.mean_cost_cents) + ", " + pct(r.metrics.aggregate_fill_rate)}/>)}
        </div>
        <div className="frontier-x"><span>0¢</span><span>Mean simulated cost (¢)</span><span>{cost(maxCost)}</span></div>
      </div>
      <p className="small muted">Dashed line: {pct(report.service_target)} aggregate service target.</p>
    </>}
  </section>;
}
