import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type { NetworkRequest, NetworkReport } from "./api";

const demo: NetworkRequest = {
  warehouses: [
    {warehouse_id: "North", capacity: 50, skus: [
      {sku_id: "A", targets: [0,5,10,15,20,25,30,35,40], service_target: .8, space_per_unit: 1, config: {}},
      {sku_id: "B", targets: [0,5,10,15,20,25,30], service_target: .8, space_per_unit: 2, config: {max_demand: 5}},
    ]},
    {warehouse_id: "South", capacity: 40, skus: [
      {sku_id: "A", targets: [0,5,10,15,20,25,30,35,40], service_target: .8, space_per_unit: 1, config: {max_demand: 6, supplier_fill_prob: .65}},
      {sku_id: "C", targets: [0,5,10,15,20,25,30], service_target: .8, space_per_unit: 1, config: {max_demand: 5, shortage: 100}},
    ]},
  ], capacity: 70, episodes: 40, tuning_seed: 1200000, test_seed: 1300000,
};
const template = JSON.stringify(demo.warehouses, null, 2);
const pct = (n: number | null) => n === null ? "—" : (n * 100).toFixed(1) + "%";
const cost = (n: number) => n.toLocaleString("en-US", {maximumFractionDigits: 2}) + "¢";

export function NetworkWorkspace({online, connecting, reconnect, onBusy}: {
  online: boolean; connecting: boolean; reconnect: () => void; onBusy: (busy: boolean) => void;
}) {
  const [settings, setSettings] = useState({capacity: demo.capacity, episodes: demo.episodes,
    tuning_seed: demo.tuning_seed, test_seed: demo.test_seed});
  const [input, setInput] = useState(template);
  const [report, setReport] = useState<NetworkReport | null>(null);
  const [submitted, setSubmitted] = useState<string | null>(null);
  const currentSettings = JSON.stringify({settings, input});
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const locked = useRef(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current) return;
    setError("");
    let warehouses: unknown;
    try { warehouses = JSON.parse(input); }
    catch { setError("Warehouse settings must be valid JSON."); return; }
    if (!Array.isArray(warehouses)) { setError("Enter a JSON array of warehouses."); return; }
    locked.current = true; setBusy(true); onBusy(true);
    try {
      // The API validates nested schemas, identifiers, seed ranges and combined work.
      const result = await api.optimizeNetwork({...settings, warehouses});
      setReport(result.report); setSubmitted(currentSettings); setFilter("");
    } catch (e) { setError(e instanceof Error ? e.message : "Network optimization failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
    const link = document.createElement("a"); link.href = url; link.download = "network-optimization.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const allocation = report?.allocation;
  const visible = allocation?.warehouses.filter(w => !filter || w.warehouse_id === filter) ?? [];
  const fields = [
    ["capacity", "Shared network budget", 0, 10000], ["episodes", "Episodes per evaluation", 2, 500],
    ["tuning_seed", "Tuning seed", 0, 4294967295], ["test_seed", "Held-out seed", 0, 4294967295],
  ] as const;
  return <div className="workspace network-workspace">
    <aside className="sidebar">
      <form onSubmit={submit}><fieldset disabled={!online || busy || connecting}>
        <h2>Network settings</h2>
        {fields.map(([key, label, min, max]) => <label key={key}>{label}<input type="number" required
          min={min} max={max} step={1} value={Number.isNaN(settings[key]) ? "" : settings[key]}
          onChange={e => setSettings(s => ({...s, [key]: e.target.valueAsNumber}))}/></label>)}
        <div className="network-input">
          <div className="section-title"><h2>Warehouse configuration</h2>
            <button className="text-button" type="button" onClick={() => setInput(template)}>Load example</button></div>
          <label>Warehouses (JSON)<textarea required rows={18} maxLength={100000} spellCheck={false}
            value={input} onChange={e => setInput(e.target.value)}/></label>
          <p className="small muted">2–10 warehouses; local budgets and SKU targets. See API docs for schema.</p>
        </div>
        <button className="primary" type="submit">{busy ? "Optimizing network…" : "Optimize network"}</button>
      </fieldset></form>
      {!online && <button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    </aside>
    <main>
      <div className="page-heading"><div><h1>Warehouse network</h1>
        <p className="muted">Joint replenishment planning under local and shared limits.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export network JSON</button></div>
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      {!error && report && submitted !== currentSettings && <p className="notice" role="status">Settings changed. Previous report is still displayed until a successful optimization.</p>}
      {!report ? <section className="empty panel"><h2>No network report</h2>
        <p>Run the example or edit warehouse settings to calculate an allocation.</p></section> : <>
        <div className="kpis">
          <section className="kpi panel"><span>Tuning allocation</span><strong data-testid="network-status">{allocation ? "Feasible" : "Infeasible"}</strong>
            <small>{allocation ? "All tuning constraints met" : "No allocation meets all tuning constraints"}</small></section>
          <section className="kpi panel"><span>Shared budget used</span><strong data-testid="network-capacity">{allocation ? allocation.planning_capacity_used + " / " + report.planning_capacity : "—"}</strong>
            <small>{allocation ? allocation.planning_capacity_remaining + " remaining" : "Not allocated"}</small></section>
          <section className="kpi panel"><span>Held-out mean total cost</span><strong>{allocation ? cost(allocation.held_out_mean_total_cost_cents) : "—"}</strong>
            <small>{allocation ? allocation.all_held_out_service_targets_met ? "All held-out floors met" : "One or more held-out floors missed" : "Not evaluated"}</small></section>
        </div>
        {allocation && <>
          <section className="panel chart frontier-panel"><h2>Warehouse planning budgets</h2>
            <p className="small muted">Select a warehouse to inspect its allocation.</p>
            <div className="network-nodes">
              {allocation.warehouses.map(w => <button key={w.warehouse_id} type="button"
                className="network-node" aria-pressed={filter === w.warehouse_id}
                onClick={() => setFilter(f => f === w.warehouse_id ? "" : w.warehouse_id)}>
                <strong>{w.warehouse_id}</strong><span>{w.planning_capacity_used} / {w.planning_capacity}</span>
                <div className="bar-track" aria-hidden="true"><div className="bar-fill accent"
                  style={{width: (w.planning_capacity ? w.planning_capacity_used / w.planning_capacity * 100 : 0) + "%"}}/></div>
                <small>{w.all_held_out_service_targets_met ? "Service floors met" : "Service floor missed"}</small>
              </button>)}
            </div>
            <button className="text-button" disabled={!filter} onClick={() => setFilter("")}>Show all warehouses</button>
          </section>
          <section className="panel table-panel"><div className="panel-heading"><h2>Selected location-SKU allocation</h2></div>
            <div className="table-scroll"><table><thead><tr><th>Warehouse / SKU</th><th>Target</th><th>Weighted budget</th><th>Tuning fill</th><th>Held-out fill</th><th>Held-out cost</th><th>Floor met</th></tr></thead>
              <tbody>{visible.flatMap(w => w.items.map(i => <tr key={w.warehouse_id + "/" + i.sku_id}>
                <th scope="row">{w.warehouse_id} / {i.sku_id}</th><td>{i.selected_tuning.target_units}</td>
                <td>{i.selected_tuning.planning_capacity}</td><td>{pct(i.selected_tuning.metrics.aggregate_fill_rate)}</td>
                <td>{pct(i.held_out.metrics.aggregate_fill_rate)}</td><td>{cost(i.held_out.metrics.mean_cost_cents)}</td>
                <td>{i.held_out.meets_service_target ? "Yes" : "No"}</td></tr>))}</tbody>
            </table></div>
          </section>
        </>}
        <section className="panel chart frontier-panel"><h2>Tuning candidates</h2>
          {report.warehouses.flatMap(w => w.skus.map(s => <details className="portfolio-candidates" key={w.warehouse_id + "/" + s.sku_id}>
            <summary>{w.warehouse_id} / {s.sku_id} · {s.candidates.length} targets · floor {pct(s.service_target)}</summary>
            <div className="table-scroll"><table><thead><tr><th>Target</th><th>Weighted budget</th><th>Tuning fill</th><th>Mean cost</th><th>Floor met</th></tr></thead>
              <tbody>{s.candidates.map(c => <tr key={c.target_units}><th scope="row">{c.target_units}</th><td>{c.planning_capacity}</td>
                <td>{pct(c.metrics.aggregate_fill_rate)}</td><td>{cost(c.metrics.mean_cost_cents)}</td><td>{c.meets_service_target ? "Yes" : "No"}</td></tr>)}</tbody>
            </table></div></details>))}
        </section>
        <p className="scope">Synthetic independent location-SKU simulations. Weighted budgets are not physical stock limits. No transfers or guaranteed service.</p>
      </>}
    </main>
  </div>;
}
