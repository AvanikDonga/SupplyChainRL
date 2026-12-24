import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {EchelonReport, EchelonRequest} from "./api";

const example: EchelonRequest = {
  depot: {initial_stock:20, lead_time:2, max_order:30, holding_cents:1, purchase_cents:8, shipment_cents:2},
  retailers: [
    {retailer_id:"North", initial_stock:10, target:20, max_demand:8, lead_time:2, holding_cents:3, shortage_cents:80, service_target:.8},
    {retailer_id:"South", initial_stock:8, target:16, max_demand:6, lead_time:1, holding_cents:3, shortage_cents:90, service_target:.8},
  ],
  targets: Array.from({length:13}, (_,i) => i * 5),
  horizon:30, episodes:40, tuning_seed:1400000, test_seed:1500000,
};
const template = JSON.stringify(example, null, 2);
const pct = (n:number | null) => n === null ? "—" : (n * 100).toFixed(1) + "%";
const num = (n:number) => n.toLocaleString("en-US", {maximumFractionDigits:3});
const cost = (n:number) => num(n) + "¢";

export function EchelonWorkspace({online, connecting, reconnect, onBusy}: {
  online:boolean; connecting:boolean; reconnect:()=>void; onBusy:(busy:boolean)=>void;
}) {
  const [input,setInput] = useState(template);
  const [report,setReport] = useState<EchelonReport | null>(null);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const locked = useRef(false);
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current) return;
    setError("");
    let payload:unknown;
    try { payload = JSON.parse(input); }
    catch { setError("Echelon settings must be valid JSON."); return; }
    if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
      setError("Enter a JSON object with depot, retailers and targets."); return;
    }
    locked.current = true; setBusy(true); onBusy(true);
    try { const result = await api.optimizeEchelon(payload); setReport(result.report); }
    catch (e) { setError(e instanceof Error ? e.message : "Echelon optimization failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    const link = document.createElement("a"); link.href=url; link.download="echelon-optimization.json";
    link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const held = report?.held_out;
  const selected = report?.selected_tuning;
  const maxCost = Math.max(1,...(report?.candidates.map(c=>c.mean_cost_cents) ?? []));
  return <div className="workspace echelon-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online || connecting || busy}>
      <h2>Replenishment settings</h2>
      <div className="echelon-input">
        <div className="section-title"><strong>Depot &amp; retailers</strong><button type="button" className="text-button"
          onClick={()=>setInput(template)}>Load example</button></div>
        <label>Echelon configuration (JSON)<textarea required rows={24} maxLength={100000} spellCheck={false}
          value={input} onChange={e=>setInput(e.target.value)}/></label>
        <p className="small muted">One depot, 1–10 retailers, fixed downstream targets and a central target grid.</p>
      </div>
      <button type="submit" className="primary">{busy?"Optimizing echelon…":"Optimize echelon"}</button>
    </fieldset></form>
    {!online && <button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    </aside>
    <main>
      <div className="page-heading"><div><h1>Two-echelon replenishment</h1>
        <p className="muted">Choose a central target while respecting retailer service floors.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export echelon JSON</button></div>
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      {!report ? <section className="empty panel"><h2>No echelon report</h2>
        <p>Run the example or configure depot and retailer replenishment settings.</p></section> : <>
        <div className="kpis">
          <section className="kpi panel"><span>Tuning allocation</span><strong data-testid="echelon-status">{selected?"Feasible":"Infeasible"}</strong>
            <small>{selected?"All tuning service floors met":"No candidate meets all tuning floors"}</small></section>
          <section className="kpi panel"><span>Selected depot target</span><strong data-testid="echelon-target">{selected?selected.depot_target:"—"}</strong>
            <small>Inventory-position units</small></section>
          <section className="kpi panel"><span>Held-out mean cost</span><strong>{held?cost(held.mean_cost_cents):"—"}</strong>
            <small>{held?held.all_service_targets_met?"All held-out floors met":"One or more held-out floors missed":"Not evaluated"}</small></section>
        </div>
        <section className="panel chart frontier-panel"><h2>Replenishment network</h2>
          <div className="echelon-flow">
            <div className="echelon-node"><strong>Supplier</strong><small>Full fulfillment</small></div>
            <div className="echelon-link">↓ {report.depot.lead_time} periods</div>
            <div className="echelon-node"><strong>Central depot</strong><small>Order cap {report.depot.max_order} · target {selected?selected.depot_target:"not selected"}</small></div>
            <div className="echelon-retailers">{report.retailers.map(r=>{
              const metric=held?.retailers.find(m=>m.retailer_id===r.retailer_id);
              return <div key={r.retailer_id}><div className="echelon-link">↓ {r.lead_time} periods</div>
                <div className="echelon-node"><strong>{r.retailer_id}</strong><small>Fixed target {r.target}</small>
                  <small>Held-out fill {metric?pct(metric.aggregate_fill_rate):"—"}</small></div></div>;
            })}</div>
          </div>
        </section>
        {held && <section className="panel table-panel"><div className="panel-heading"><h2>Held-out retailer service</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Retailer</th><th>Demand</th><th>Served</th><th>Fill rate</th><th>Service floor</th><th>Floor met</th></tr></thead>
            <tbody>{held.retailers.map(r=><tr key={r.retailer_id}><th scope="row">{r.retailer_id}</th><td>{num(r.demand)}</td>
              <td>{num(r.served)}</td><td>{pct(r.aggregate_fill_rate)}</td><td>{pct(r.service_target)}</td><td>{r.meets_service_target?"Yes":"No"}</td></tr>)}</tbody>
          </table></div></section>}
        <section className="panel chart frontier-panel"><h2>Tuning candidate costs</h2>
          <p className="small muted">Green candidates meet all service floors; selection uses tuning results only.</p>
          <div className="bar-chart">{report.candidates.map(c=><div key={c.depot_target}>
            <div className="bar-label"><span>Target {c.depot_target}{selected?.depot_target===c.depot_target?" · Selected":""}</span><strong>{cost(c.mean_cost_cents)}</strong></div>
            <div className="bar-track" aria-hidden="true"><div className={"bar-fill "+(c.all_service_targets_met?"accent":"neutral")} style={{width:(c.mean_cost_cents/maxCost*100)+"%"}}/></div>
            <small className="muted">{c.all_service_targets_met?"Feasible":"Service floor missed or undefined"}</small>
          </div>)}</div>
        </section>
        <section className="panel table-panel"><div className="panel-heading"><h2>Tuning candidate details</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Depot target</th><th>Mean cost</th><th>Holding</th><th>Shortage</th><th>Mean purchased</th><th>Mean dispatched</th><th>Feasible</th></tr></thead>
            <tbody>{report.candidates.map(c=><tr key={c.depot_target}><th scope="row">{c.depot_target}</th><td>{cost(c.mean_cost_cents)}</td>
              <td>{cost(c.mean_holding_cost_cents)}</td><td>{cost(c.mean_shortage_cost_cents)}</td><td>{num(c.mean_purchased_units)}</td>
              <td>{num(c.mean_dispatched_units)}</td><td>{c.all_service_targets_met?"Yes":"No"}</td></tr>)}</tbody>
          </table></div></section>
        <p className="scope">Synthetic single-SKU model; fixed downstream targets, deterministic lead times, no terminal credit. Results are not a service guarantee or actual purchasing instructions.</p>
      </>}
    </main>
  </div>;
}
