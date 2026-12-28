import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {ProcurementReport, ProcurementRequest} from "./api";

const example: ProcurementRequest = {
  sku_id:"Widget-A", required_units:100, deadline_days:5, shortage_cost_cents:20,
  suppliers:[
    {supplier_id:"North", capacity:60, unit_cost_cents:7, fixed_order_cost_cents:20, lead_time_days:3},
    {supplier_id:"South", capacity:50, unit_cost_cents:9, fixed_order_cost_cents:0, lead_time_days:5},
    {supplier_id:"Overseas", capacity:100, unit_cost_cents:2, fixed_order_cost_cents:0, lead_time_days:7},
  ],
};
const template = JSON.stringify(example, null, 2);
const integer = (value:number) => value.toLocaleString("en-US");
const cents = (value:number) => integer(value) + "¢";

export function ProcurementWorkspace({online, connecting, reconnect, onBusy}: {
  online:boolean; connecting:boolean; reconnect:()=>void; onBusy:(busy:boolean)=>void;
}) {
  const [input,setInput] = useState(template);
  const [report,setReport] = useState<ProcurementReport | null>(null);
  const [submitted,setSubmitted] = useState<string | null>(null);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const locked = useRef(false);
  const oversized = new TextEncoder().encode(input).length > 16384;
  function edit(value:string) {setInput(value); setError("");}
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current || oversized) return;
    setError("");
    let payload:unknown;
    try {payload = JSON.parse(input);}
    catch {setError("Procurement settings must be valid JSON."); return;}
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      setError("Enter a procurement configuration object."); return;
    }
    locked.current = true; setBusy(true); onBusy(true);
    try {
      // Send the original JSON, so the API can reject ambiguous duplicate keys.
      const result = await api.optimizeProcurement(input);
      setReport(result.report); setSubmitted(input);
    } catch(e) {setError(e instanceof Error ? e.message : "Procurement optimization failed.");}
    finally {locked.current = false; setBusy(false); onBusy(false);}
  }
  function download() {
    if (!report) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    link.href = url; link.download = "procurement-allocation.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
  }
  const supplierScale = Math.max(1,...(report?.suppliers.map(s => s.capacity) ?? []));
  const costScale = Math.max(1,report?.no_purchase_penalty_cents ?? 0,report?.optimized_cost_cents ?? 0);
  return <div className="workspace procurement-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online || connecting || busy}>
      <h2>Procurement scenario</h2>
      <div className="transfer-input">
        <div className="section-title"><strong>Requirement and suppliers</strong><button type="button" className="text-button"
          onClick={() => edit(template)}>Load example</button></div>
        <label>Procurement configuration (JSON)<textarea required rows={23} maxLength={16384} spellCheck={false}
          value={input} onChange={e => edit(e.target.value)}/></label>
        <p className={oversized ? "small risk-text" : "small muted"}>{new TextEncoder().encode(input).length.toLocaleString("en-US")} / 16,384 UTF-8 bytes.</p>
        {oversized && <p role="alert" className="small risk-text">Input exceeds 16,384 UTF-8 bytes. Shorten it to optimize.</p>}
        <p className="small muted">One SKU, one deadline, 1–12 suppliers. Costs are integer cents; quantities are whole units.</p>
      </div>
      <button type="submit" className="primary" disabled={oversized}>{busy ? "Allocating…" : "Optimize procurement"}</button>
    </fieldset></form>{!online && <button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    <p className="small muted">Trusted local API only. Do not paste confidential supplier quotes into shared instances.</p></aside>
    <main>
      <div className="page-heading"><div><h1>Procurement optimization</h1><p className="muted">Allocate a net requirement across eligible suppliers while minimizing modeled cost.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export procurement JSON</button></div>
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      {!error && report && submitted !== input && <p role="status" className="notice">Settings changed. Previous report is still displayed.</p>}
      {!report ? <section className="empty panel"><h2>No procurement report</h2><p>Run the synthetic example or enter a net requirement and supplier constraints.</p></section> : <>
        <div className="kpis">
          <section className="kpi panel"><span>Recommended orders</span><strong data-testid="procurement-ordered">{integer(report.ordered_units)}</strong><small>of {integer(report.required_units)} required units</small></section>
          <section className="kpi panel"><span>Unmet requirement</span><strong data-testid="procurement-unmet">{integer(report.unmet_units)}</strong><small>{integer(report.on_time_capacity_units)} on-time capacity</small></section>
          <section className="kpi panel"><span>Optimized cost</span><strong data-testid="procurement-cost">{cents(report.optimized_cost_cents)}</strong><small>Purchases + shortage penalty</small></section>
        </div>
        <div className="charts">
          <section className="panel chart"><h2>Supplier allocation</h2><p className="small muted">{report.sku_id} · delivery deadline {report.deadline_days} days. Orders and supplier capacities use a shared unit scale.</p>
            <div className="bar-chart">{report.suppliers.map(s => <div key={s.supplier_id}>
              <div className="bar-label"><strong>{s.supplier_id}</strong><span>{s.eligible_by_deadline ? integer(s.ordered_units) + " / " + integer(s.capacity) : "Late — excluded"}</span></div>
              <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:100*s.ordered_units/supplierScale+"%"}}/><span className="target" style={{left:100*s.capacity/supplierScale+"%"}}/></div>
            </div>)}</div>
          </section>
          <section className="panel chart"><h2>Modeled cost breakdown</h2><p className="small muted">All values in cents; no purchases executed.</p>
            <div className="bar-chart">{([["No purchase penalty",report.no_purchase_penalty_cents],["Purchase cost",report.purchase_cost_cents],["Unmet demand penalty",report.shortage_penalty_cents],["Optimized total",report.optimized_cost_cents]] as const).map(([label,value]) =>
              <div key={label}><div className="bar-label"><span>{label}</span><strong>{cents(value)}</strong></div>
                <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:100*value/costScale+"%"}}/></div></div>)}</div>
          </section>
        </div>
        <section className="panel table-panel"><div className="panel-heading"><h2>Supplier recommendations</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Supplier</th><th>Lead time</th><th>Eligibility</th><th>Capacity</th><th>Order units</th><th>Variable cost</th><th>Fixed fee incurred</th><th>Total purchase</th></tr></thead>
            <tbody>{report.suppliers.map(s => <tr key={s.supplier_id}><th scope="row">{s.supplier_id}</th><td>{s.lead_time_days} days</td><td>{s.eligible_by_deadline ? "On time" : "Late"}</td>
              <td>{integer(s.capacity)}</td><td>{integer(s.ordered_units)}</td><td>{cents(s.variable_cost_cents)}</td><td>{cents(s.incurred_fixed_cost_cents)}</td><td>{cents(s.purchase_cost_cents)}</td></tr>)}</tbody></table></div>
        </section>
        <p className="scope">Research preview: deterministic lead times, one SKU and one deadline. Unmet units may be optimal under the configured penalty. No orders are executed, no registry records are written and costs are not realized savings.</p>
      </>}
    </main>
  </div>;
}
