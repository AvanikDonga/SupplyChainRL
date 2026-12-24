import {useMemo, useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {TransferReport, TransferRequest} from "./api";

const example: TransferRequest = {
  sites: [
    {warehouse_id:"North", stock:70, target:40, shortage_cost_cents:100},
    {warehouse_id:"West", stock:45, target:25, shortage_cost_cents:100},
    {warehouse_id:"South", stock:10, target:35, shortage_cost_cents:150},
    {warehouse_id:"East", stock:5, target:35, shortage_cost_cents:130},
  ],
  lanes: [
    {origin:"North", destination:"South", capacity:20, unit_cost_cents:20},
    {origin:"North", destination:"East", capacity:30, unit_cost_cents:35},
    {origin:"West", destination:"South", capacity:15, unit_cost_cents:10},
    {origin:"West", destination:"East", capacity:10, unit_cost_cents:50},
  ],
};
const template = JSON.stringify(example, null, 2);
const integer = (n: number) => n.toLocaleString("en-US");
const cents = (n: number) => integer(n) + "¢";

// JSON object order and formatting do not affect the submitted settings.
// Preserve array order, and treat invalid or unrepresentable input as changed.
function configurationFingerprint(input: string): string | null {
  try {
    return JSON.stringify(JSON.parse(input), (_key, value: unknown) => {
      if (value !== null && typeof value === "object" && !Array.isArray(value)) {
        const record = value as Record<string, unknown>;
        return Object.fromEntries(Object.keys(record).sort().map(key => [key, record[key]]));
      }
      return value;
    });
  } catch { return null; }
}

export function TransferWorkspace({online, connecting, reconnect, onBusy}: {
  online: boolean; connecting: boolean; reconnect: () => void; onBusy: (busy: boolean) => void;
}) {
  const [input, setInput] = useState(template);
  const [report, setReport] = useState<TransferReport | null>(null);
  const [submitted, setSubmitted] = useState<string | null>(null);
  const currentSettings = useMemo(() => configurationFingerprint(input), [input]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current) return;
    setError("");
    let payload: unknown;
    try { payload = JSON.parse(input); }
    catch { setError("Transfer settings must be valid JSON."); return; }
    if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
      setError("Enter a JSON object with sites and lanes."); return;
    }
    locked.current = true; setBusy(true); onBusy(true);
    try {
      const result = await api.optimizeTransfers(payload);
      setReport(result.report); setSubmitted(currentSettings); setFilter("");
    } catch (e) { setError(e instanceof Error ? e.message : "Transfer optimization failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}));
    link.href = url; link.download = "stock-transfers.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const scale = Math.max(1, ...(report?.sites.flatMap(s => [s.stock_before, s.stock_after, s.target]) ?? []));
  const routeScale = Math.max(1, ...(report?.transfers.map(t => t.units) ?? []));
  const routes = report?.transfers.filter(t => !filter || t.origin === filter || t.destination === filter) ?? [];
  return <div className="workspace transfer-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online || connecting || busy}>
      <h2>Stock snapshot</h2>
      <div className="transfer-input">
        <div className="section-title"><strong>Sites and lanes</strong><button className="text-button" type="button"
          onClick={() => setInput(template)}>Load example</button></div>
        <label>Transfer configuration (JSON)<textarea required rows={22} maxLength={100000} spellCheck={false}
          value={input} onChange={e => setInput(e.target.value)}/></label>
        <p className="small muted">Single SKU; 2–12 warehouses, directed lane capacities and costs in cents.</p>
      </div>
      <button className="primary" type="submit">{busy ? "Planning transfers…" : "Optimize transfers"}</button>
    </fieldset></form>
    {!online && <button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    </aside>
    <main>
      <div className="page-heading"><div><h1>Stock transfer recommendations</h1>
        <p className="muted">Balance surplus and shortage using least-cost direct shipments.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export transfer JSON</button></div>
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      {!error && report && submitted !== currentSettings && <p className="notice" role="status">Settings changed. Previous report is still displayed until a successful optimization.</p>}
      {!report ? <section className="empty panel"><h2>No transfer report</h2>
        <p>Run the example or provide a stock snapshot and allowed shipping lanes.</p></section> : <>
        <div className="kpis">
          <section className="kpi panel"><span>Units transferred</span><strong data-testid="transfer-units">{integer(report.total_units_transferred)}</strong><small>Recommended, not executed</small></section>
          <section className="kpi panel"><span>Optimized cost</span><strong data-testid="transfer-cost">{cents(report.optimized_cost_cents)}</strong><small>Shipping + remaining shortage penalty</small></section>
          <section className="kpi panel"><span>Modeled reduction</span><strong>{cents(report.modeled_savings_cents)}</strong><small>Relative to no transfers</small></section>
        </div>
        <section className="panel chart frontier-panel"><h2>Recommended shipping lanes</h2>
          <label>Filter routes by warehouse<select value={filter} onChange={e => setFilter(e.target.value)}>
            <option value="">All warehouses</option>{report.sites.map(s => <option key={s.warehouse_id}>{s.warehouse_id}</option>)}
          </select></label>
          {routes.length ? <div className="transfer-routes">{routes.map(t =>
            <div className="transfer-route" key={t.origin + "/" + t.destination}>
              <strong>{t.origin}</strong><div className="route-arrow"><span>{integer(t.units)} units · {cents(t.cost_cents)}</span>
                <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:(t.units / routeScale * 100) + "%"}}/></div></div>
              <strong>{t.destination}</strong>
            </div>)}</div> : <p className="muted small">{filter ? "No recommended shipments for this warehouse." : "No beneficial transfers identified."}</p>}
          <div className="table-scroll"><table><thead><tr><th>Origin</th><th>Destination</th><th>Units</th><th>Shipping cost</th></tr></thead>
            <tbody>{routes.map(t => <tr key={t.origin + "/" + t.destination}><th scope="row">{t.origin}</th><td>{t.destination}</td><td>{integer(t.units)}</td><td>{cents(t.cost_cents)}</td></tr>)}</tbody></table></div>
        </section>
        <div className="charts">
          <section className="panel chart"><h2>Warehouse inventory</h2><p className="small muted">Before and after recommended transfers; common unit scale.</p>
            <div className="bar-chart">{report.sites.map(s => <div key={s.warehouse_id}>
              <div className="bar-label"><strong>{s.warehouse_id}</strong><span>Target {integer(s.target)}</span></div>
              {[["Before", s.stock_before], ["After", s.stock_after]].map(([label, value]) =>
                <div key={label} className="transfer-stock-bar"><div className="bar-label"><span>{label}</span><strong>{integer(Number(value))}</strong></div>
                  <div className="bar-track" aria-hidden="true"><div className={"bar-fill " + (label === "Before" ? "neutral" : "accent")} style={{width:(Number(value) / scale * 100) + "%"}}/><span className="target" style={{left:(s.target / scale * 100) + "%"}}/></div></div>)}
              </div>)}</div></section>
          <section className="panel chart"><h2>Cost comparison</h2><p className="small muted">Modeled penalty and shipping cost in cents.</p>
            <div className="bar-chart">{[["No transfers", report.baseline_shortage_cost_cents], ["Shipping",report.shipping_cost_cents],["Remaining shortage",report.remaining_shortage_cost_cents],["Optimized total",report.optimized_cost_cents]].map(([label,value]) =>
              <div key={label}><div className="bar-label"><span>{label}</span><strong>{cents(Number(value))}</strong></div><div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:(Number(value) / Math.max(1, report.baseline_shortage_cost_cents) * 100) + "%"}}/></div></div>)}</div></section>
        </div>
        <section className="panel table-panel"><div className="panel-heading"><h2>Stock and shortages</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Warehouse</th><th>Before</th><th>After</th><th>Target</th><th>Shortage before</th><th>Shortage after</th></tr></thead>
            <tbody>{report.sites.map(s => <tr key={s.warehouse_id}><th scope="row">{s.warehouse_id}</th><td>{integer(s.stock_before)}</td><td>{integer(s.stock_after)}</td><td>{integer(s.target)}</td><td>{integer(s.unmet_target_before)}</td><td>{integer(s.unmet_target_after)}</td></tr>)}</tbody></table></div></section>
        <p className="scope">Deterministic single-SKU snapshot; immediate direct transfers only. Recommendations do not modify stock records or execute shipments. Modeled costs are not realized savings.</p>
      </>}
    </main>
  </div>;
}
