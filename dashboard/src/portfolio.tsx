import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type { PortfolioReport, PortfolioSKU } from "./api";

type DraftSKU = {
  key: number; id: string; targets: string; service: number; space: number;
  demand: number; fill: number; lead: number;
};
const initialSKU = (key: number): DraftSKU => ({
  key, id: "SKU-" + key, targets: "0, 10, 20, 30, 40", service: .85,
  space: 1, demand: 8, fill: .8, lead: 2,
});
// Match MAX_WORK and both work estimates in src/portfolio_optimization.py.
const MAX_WORK = 5_000_000;
const defaults = { capacity: 90, episodes: 40, horizon: 30, tuning: 500000, test: 600000 };
const pct = (n: number | null) => n == null ? "—" : (n * 100).toFixed(1) + "%";
const cost = (n: number) => n.toLocaleString("en-US", {maximumFractionDigits: 2}) + "¢";
function Numeric({ label, value, min, max, step = 1, change }: {
  label: string; value: number; min: number; max: number; step?: number; change: (n: number) => void;
}) {
  return <label>{label}<input type="number" required min={min} max={max} step={step}
    value={Number.isNaN(value) ? "" : value} onChange={e => change(e.target.valueAsNumber)}/></label>;
}

export function PortfolioWorkspace({online, connecting, reconnect, onBusy}: {
  online: boolean; connecting: boolean; reconnect: () => void; onBusy: (busy: boolean) => void;
}) {
  const [settings, setSettings] = useState(defaults);
  const [skus, setSkus] = useState<DraftSKU[]>([
    initialSKU(1), {...initialSKU(2), space: 2, demand: 10, fill: .7},
  ]);
  const nextKey = useRef(3);
  const [report, setReport] = useState<PortfolioReport | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const update = (key: keyof typeof defaults) => (value: number) =>
    setSettings(s => ({...s, [key]: value}));
  const edit = <K extends keyof DraftSKU>(key: number, field: K, value: DraftSKU[K]) =>
    setSkus(rows => rows.map(row => row.key === key ? {...row, [field]: value} : row));
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current) return;
    setError("");
    const ids = new Set<string>();
    const payload: PortfolioSKU[] = [];
    let count = 0;
    let simulationWork = 0;
    for (const sku of skus) {
      const values = sku.targets.split(",").map(x => x.trim());
      const targets = values.map(Number);
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(sku.id) || ids.has(sku.id)
          || !values.every(x => /^[0-9]+$/.test(x)) || !targets.every(n => Number.isSafeInteger(n) && n <= 1000000)
          || new Set(targets).size !== targets.length) {
        setError("Use unique SKU IDs and comma-separated, distinct integer targets from 0 to 1,000,000.");
        return;
      }
      ids.add(sku.id);
      count += targets.length;
      simulationWork += (targets.length + 1) * settings.episodes * settings.horizon * sku.lead;
      payload.push({sku_id: sku.id, targets, service_target: sku.service, space_per_unit: sku.space,
        config: {horizon: settings.horizon, max_demand: sku.demand, supplier_fill_prob: sku.fill, lead_time: sku.lead}});
    }
    if (count > 500 || Math.abs(settings.test - settings.tuning) < settings.episodes * skus.length) {
      setError("Use at most 500 total targets and nonoverlapping tuning/test seed blocks for every SKU.");
      return;
    }
    if ((settings.capacity + 1) * count > MAX_WORK) {
      setError("Allocation search exceeds the work limit. Reduce the weighted target budget or total candidate targets.");
      return;
    }
    if (simulationWork > MAX_WORK) {
      setError("Simulation exceeds the work limit. Reduce episodes, horizon, lead times, SKUs or candidate targets.");
      return;
    }
    locked.current = true; setBusy(true); onBusy(true);
    try {
      const result = await api.optimizePortfolio({skus: payload, capacity: settings.capacity,
        episodes: settings.episodes, tuning_seed: settings.tuning, test_seed: settings.test});
      setReport(result.report);
    } catch (e) { setError(e instanceof Error ? e.message : "Portfolio optimization failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}));
    const link = document.createElement("a"); link.href = url; link.download = "portfolio-optimization.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const allocation = report?.allocation;
  return <div className="workspace portfolio-workspace">
    <aside className="sidebar">
      <form onSubmit={submit}><fieldset disabled={!online || busy || connecting}>
        <h2>Planning settings</h2>
        <Numeric label="Weighted target budget" value={settings.capacity} min={0} max={10000} change={update("capacity")}/>
        <Numeric label="Episodes per evaluation" value={settings.episodes} min={2} max={500} change={update("episodes")}/>
        <Numeric label="Shared horizon (periods)" value={settings.horizon} min={1} max={1000000} change={update("horizon")}/>
        <Numeric label="Tuning seed" value={settings.tuning} min={0} max={4294967295} change={update("tuning")}/>
        <Numeric label="Held-out seed" value={settings.test} min={0} max={4294967295} change={update("test")}/>
        <div className="portfolio-skus">
          <div className="section-title"><h2>SKUs ({skus.length})</h2>
            <button type="button" className="text-button" disabled={skus.length >= 20}
              onClick={() => {const row = initialSKU(nextKey.current++); setSkus(s => [...s, row]);}}>Add SKU</button></div>
          {skus.map((sku, index) => <div key={sku.key} role="group" aria-label={"SKU " + (index + 1)} className="portfolio-sku">
            <div className="section-title"><strong>SKU {index + 1}</strong>
              <button type="button" className="text-button" aria-label={"Remove SKU " + (index + 1)}
                disabled={skus.length === 1} onClick={() => setSkus(s => s.filter(row => row.key !== sku.key))}>Remove</button></div>
            <label>SKU ID<input required maxLength={64} value={sku.id} onChange={e => edit(sku.key, "id", e.target.value)}/></label>
            <label>Candidate targets<textarea required rows={2} maxLength={5000} value={sku.targets}
              onChange={e => edit(sku.key, "targets", e.target.value)}/></label>
            <Numeric label="Service target (0–1)" value={sku.service} min={0} max={1} step={.01} change={v => edit(sku.key,"service",v)}/>
            <Numeric label="Capacity weight per unit" value={sku.space} min={1} max={10000} change={v => edit(sku.key,"space",v)}/>
            <details className="scenario-settings"><summary>Demand and supplier</summary><div className="scenario-fields">
              <Numeric label="Maximum demand (units)" value={sku.demand} min={0} max={1000000} change={v => edit(sku.key,"demand",v)}/>
              <Numeric label="Supplier full shipment probability" value={sku.fill} min={0} max={1} step={.01} change={v => edit(sku.key,"fill",v)}/>
              <Numeric label="Lead time (periods)" value={sku.lead} min={1} max={1000000} change={v => edit(sku.key,"lead",v)}/>
            </div></details>
          </div>)}
        </div>
        <button className="primary" type="submit">{busy ? "Optimizing…" : "Optimize portfolio"}<span aria-hidden="true">→</span></button>
      </fieldset></form>
      <p className="small muted optimization-note">Other simulator parameters use API defaults. Results are not saved to experiment history.</p>
    </aside>
    <main>
      {!online && <div className="notice" role="alert"><span>Local API unavailable.</span><button disabled={connecting} onClick={reconnect}>Reconnect</button></div>}
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      <div className="page-heading"><div><h1>Multi-SKU planning</h1>
        <p className="muted">Compare independent SKU targets under a shared weighted planning budget.</p></div>
        <button className="secondary" disabled={!report || busy} onClick={download}>Export portfolio JSON ↓</button></div>
      {busy && <p role="status" className="muted">Running portfolio optimization on the local API…</p>}
      {!report ? <section className="panel empty"><h2>No portfolio report</h2>
        <p>Configure your SKUs and their service floors, then optimize a shared allocation.</p></section> : <>
        <div className="run-context"><span>{report.skus.length} SKUs · {report.episodes_per_evaluation} episodes per evaluation</span>
          <span>{report.skus.reduce((n, sku) => n + sku.candidates.length, 0)} tuning candidates</span></div>
        <div className="kpis">
          <section className="kpi panel"><span>Tuning allocation</span><strong data-testid="portfolio-status">{allocation ? "Feasible" : "Infeasible"}</strong>
            <small>{allocation ? "Joint service floors met on tuning seeds" : "No allocation meets all tuning constraints"}</small></section>
          <section className="kpi panel"><span>Weighted budget used</span><strong data-testid="portfolio-capacity">{allocation ? allocation.planning_capacity_used + " / " + report.planning_capacity : "—"}</strong>
            <small>{allocation ? allocation.planning_capacity_remaining + " remaining" : "Not allocated"}</small></section>
          <section className="kpi panel"><span>Held-out mean total cost</span><strong>{allocation ? cost(allocation.held_out_mean_total_cost_cents) : "—"}</strong>
            <small>{allocation ? allocation.all_held_out_service_targets_met ? "All held-out floors met" : "One or more held-out floors missed" : "Not evaluated"}</small></section>
        </div>
        {allocation && <>
          <section className="panel chart frontier-panel"><h2>Held-out service by SKU</h2>
            <p className="small muted">Dashed markers show individual service floors; undefined fill is not plotted.</p>
            <div className="bar-chart">{allocation.items.map(item => {
              const fill = item.held_out.metrics.aggregate_fill_rate;
              const floor = report.skus.find(sku => sku.sku_id === item.sku_id)!.service_target;
              return <div key={item.sku_id}><div className="bar-label"><span>{item.sku_id} · target {pct(floor)}</span><strong>{pct(fill)}</strong></div>
                {fill !== null && <div className="bar-track" aria-hidden="true"><div className={"bar-fill " + (item.held_out.meets_service_target ? "accent" : "blue")} style={{width: (fill * 100) + "%"}}/><span className="target" style={{left: (floor * 100) + "%"}}/></div>}</div>;
            })}</div>
          </section>
          <section className="panel table-panel"><div className="panel-heading"><h2>Selected SKU allocation</h2></div>
            <div className="table-scroll"><table><thead><tr><th>SKU</th><th>Target (units)</th><th>Weighted capacity</th><th>Tuning fill</th><th>Held-out fill</th><th>Held-out mean cost</th><th>Held-out floor met</th></tr></thead>
              <tbody>{allocation.items.map(item => <tr key={item.sku_id}><th scope="row">{item.sku_id}</th><td>{item.selected_tuning.target_units}</td>
                <td>{item.selected_tuning.planning_capacity}</td><td>{pct(item.selected_tuning.metrics.aggregate_fill_rate)}</td>
                <td>{pct(item.held_out.metrics.aggregate_fill_rate)}</td><td>{cost(item.held_out.metrics.mean_cost_cents)}</td>
                <td>{item.held_out.meets_service_target ? "Yes" : "No"}</td></tr>)}</tbody>
            </table></div></section>
        </>}
        <section className="panel chart frontier-panel"><h2>Tuning candidates</h2>
          {report.skus.map(sku => <details className="portfolio-candidates" key={sku.sku_id}><summary>{sku.sku_id} · {sku.candidates.length} targets · floor {pct(sku.service_target)}</summary>
            <div className="table-scroll"><table><thead><tr><th>Target (units)</th><th>Weighted capacity</th><th>Fill</th><th>Mean cost</th><th>Floor met</th></tr></thead>
              <tbody>{sku.candidates.map(row => <tr key={row.target_units}><th scope="row">{row.target_units}</th><td>{row.planning_capacity}</td><td>{pct(row.metrics.aggregate_fill_rate)}</td>
                <td>{cost(row.metrics.mean_cost_cents)}</td><td>{row.meets_service_target ? "Yes" : "No"}</td></tr>)}</tbody>
            </table></div></details>)}
        </section>
        <p className="scope">Synthetic independent SKU simulations. The weighted target budget is not a physical storage limit or a production service guarantee.</p>
      </>}
    </main>
  </div>;
}
