import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {ForecastModel, ReplenishmentConfig, ReplenishmentReport} from "./api";

const exampleCsv = ["date,warehouse_id,sku_id,demand_units", ...[
  {warehouse:"North",pattern:[10,12,13,14,16,22,8]},
  {warehouse:"South",pattern:[5,5,6,6,7,8,2]},
].flatMap(({warehouse,pattern}) => Array.from({length:28},(_,i) =>
  `2026-01-${String(i+1).padStart(2,"0")},${warehouse},Widget-A,${pattern[i%7]}`))].join("\n")+"\n";
const example: ReplenishmentConfig = {
  warehouse_id:"North",sku_id:"Widget-A",model:"seasonal_naive",horizon:7,window:7,period:7,alpha:0.3,
  on_hand_units:20,confirmed_inbound_units:10,buffer_units:15,deadline_days:5,shortage_cost_cents:20,
  suppliers:[
    {supplier_id:"North",capacity:60,unit_cost_cents:7,fixed_order_cost_cents:20,lead_time_days:3},
    {supplier_id:"South",capacity:50,unit_cost_cents:9,fixed_order_cost_cents:0,lead_time_days:5},
    {supplier_id:"Overseas",capacity:100,unit_cost_cents:2,fixed_order_cost_cents:0,lead_time_days:7},
  ],
};
const template = JSON.stringify(example,null,2);
const labels: Record<ForecastModel,string> = {historical_mean:"Historical mean",trailing_mean:"Moving average",
  exponential_smoothing:"Exponential smoothing",seasonal_naive:"Seasonal naive"};
const format = (n:number) => n.toLocaleString("en-US",{maximumFractionDigits:2});
const cents = (n:number) => format(n)+"¢";
const bytes = (s:string) => new TextEncoder().encode(s).length;

export function ReplenishmentWorkspace({online,connecting,reconnect,onBusy}: {
  online:boolean; connecting:boolean; reconnect:()=>void; onBusy:(busy:boolean)=>void;
}) {
  const [csv,setCsv] = useState(exampleCsv);
  const [input,setInput] = useState(template);
  const [report,setReport] = useState<ReplenishmentReport | null>(null);
  const [submitted,setSubmitted] = useState<{csv:string;input:string} | null>(null);
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const locked = useRef(false);
  const oversized = bytes(csv)>10000 || bytes(input)>16384;
  const changed = submitted !== null && (csv!==submitted.csv || input!==submitted.input);
  function editCsv(value:string) {setCsv(value);setError("");}
  function editConfig(value:string) {setInput(value);setError("");}
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!online || locked.current || oversized) return;
    setError("");
    let config:unknown;
    try {config=JSON.parse(input);}
    catch {setError("Planning configuration must be valid JSON.");return;}
    if(!config || typeof config!=="object" || Array.isArray(config)) {
      setError("Enter a planning configuration object.");return;
    }
    // Keep the editor JSON verbatim: JSON.parse only checks syntax and shape.
    // Re-serializing the object would erase duplicates before server validation.
    const body = `{"csv_text":${JSON.stringify(csv)},"config":${input}}`;
    if(bytes(body)>16384) {
      setError("Encoded request exceeds 16,384 bytes. Use a smaller history or the CLI.");return;
    }
    locked.current=true;setBusy(true);onBusy(true);
    try {
      const result=await api.planReplenishment(body);
      setReport(result.report);setSubmitted({csv,input});
    } catch(e) {setError(e instanceof Error ? e.message : "Replenishment planning failed.");}
    finally {locked.current=false;setBusy(false);onBusy(false);}
  }
  function download() {
    if(!report) return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    const link=document.createElement("a");link.href=url;link.download="replenishment-plan.json";
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const f=report?.forecast, r=report?.replenishment, p=report?.procurement;
  const scale=Math.max(1,...(f?.future_prediction_units??[]));
  return <div className="workspace replenishment-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online||connecting||busy}>
      <h2>Planning inputs</h2>
      <div className="transfer-input">
        <div className="section-title"><strong>Demand and stock</strong><button type="button" className="text-button"
          onClick={()=>{editCsv(exampleCsv);editConfig(template);}}>Load example</button></div>
        <label>Planning demand CSV<textarea required rows={9} maxLength={10000} spellCheck={false}
          value={csv} onChange={e=>editCsv(e.target.value)}/></label>
        <p className={bytes(csv)>10000?"small risk-text":"small muted"}>{format(bytes(csv))} / 10,000 UTF-8 bytes.</p>
        <label>Replenishment configuration (JSON)<textarea required rows={19} maxLength={16384} spellCheck={false}
          value={input} onChange={e=>editConfig(e.target.value)}/></label>
        <p className={bytes(input)>16384?"small risk-text":"small muted"}>{format(bytes(input))} / 16,384 UTF-8 bytes. Combined encoded request limit: 16,384 bytes.</p>
        <p className="small muted">Select a warehouse, SKU and model explicitly; enter stock, confirmed inbound, buffer, deadline and suppliers.</p>
      </div>
      <button className="primary" type="submit" disabled={oversized}>{busy?"Planning…":"Calculate replenishment plan"}</button>
    </fieldset></form>{!online&&<button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    <p className="small muted">Trusted local API only. Do not paste private demand or supplier records into shared instances.</p></aside>
    <main>
      <div className="page-heading"><div><h1>Replenishment planning</h1><p className="muted">From demand history to aggregate net requirement and supplier orders.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export replenishment JSON</button></div>
      {error&&<div className="notice" role="alert">{error}{report&&" Previous report is still displayed."}</div>}
      {!error&&changed&&<p role="status" className="notice">Settings changed. Previous report is still displayed.</p>}
      {!report||!f||!r||!p?<section className="empty panel"><h2>No replenishment plan</h2><p>Run the example or provide a daily demand history and planning configuration.</p></section>:<>
        <div className="kpis">
          <section className="kpi panel"><span>Net requirement</span><strong data-testid="replenishment-net">{format(r.net_requirement_units)}</strong><small>{report.warehouse_id} / {report.sku_id}</small></section>
          <section className="kpi panel"><span>Recommended orders</span><strong data-testid="replenishment-ordered">{format(p.ordered_units)}</strong><small>Aggregate target shortfall: {format(r.target_shortfall_after_orders_units)}</small></section>
          <section className="kpi panel"><span>Optimized cost</span><strong data-testid="replenishment-cost">{cents(p.optimized_cost_cents)}</strong><small>Purchase cost + modeled shortage penalty</small></section>
        </div>
        <div className="charts">
          <section className="panel chart"><h2>Forecast and netting</h2>
            <p className="small muted">{labels[f.model]} · {f.horizon_days} days after {f.origin_date}. Future estimates are unscored.</p>
            <dl className="replenishment-netting">
              <dt>Summed forecast</dt><dd>{format(f.point_forecast_total_units)}</dd>
              <dt>Rounded forecast</dt><dd>{format(r.rounded_forecast_units)}</dd>
              <dt>Buffer</dt><dd>+{format(r.buffer_units)}</dd>
              <dt>Target</dt><dd>{format(r.target_units)}</dd>
              <dt>Usable on-hand</dt><dd>−{format(r.on_hand_units)}</dd>
              <dt>Confirmed inbound</dt><dd>−{format(r.confirmed_inbound_units)}</dd>
              <dt>Net requirement (minimum zero)</dt><dd>{format(r.net_requirement_units)}</dd>
            </dl>
            <p className="small muted">Existing receipts are expected by the horizon end. Buffer is user-defined, not calibrated safety stock.</p>
          </section>
          <section className="panel chart"><h2>Future daily point forecasts</h2>
            <p className="small muted">Shared scale in demand units; no uncertainty interval.</p>
            <div className="bar-chart">{f.future_dates.map((day,i)=><div key={day}>
              <div className="bar-label"><span>{day}</span><strong>{format(f.future_prediction_units[i])}</strong></div>
              <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:100*f.future_prediction_units[i]/scale+"%"}}/></div>
            </div>)}</div>
            <p className="small muted">Chronological holdout: MAE {format(f.holdout_metrics.mae)}, RMSE {format(f.holdout_metrics.rmse)}, WAPE {f.holdout_metrics.wape===null?"—":format(f.holdout_metrics.wape*100)+"%"}, bias {format(f.holdout_metrics.mean_error)} units. Model is explicitly selected, not automatically chosen.</p>
          </section>
        </div>
        <section className="panel table-panel"><div className="panel-heading"><h2>Supplier allocation</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Supplier</th><th>Lead time</th><th>Eligibility</th><th>Capacity</th><th>Order units</th><th>Variable cost</th><th>Fixed fee incurred</th><th>Total purchase</th></tr></thead>
            <tbody>{p.suppliers.map(s=><tr key={s.supplier_id}><th scope="row">{s.supplier_id}</th><td>{s.lead_time_days} days</td>
              <td>{s.eligible_by_deadline?"On time":"Late"}</td><td>{format(s.capacity)}</td><td>{format(s.ordered_units)}</td>
              <td>{cents(s.variable_cost_cents)}</td><td>{cents(s.incurred_fixed_cost_cents)}</td><td>{cents(s.purchase_cost_cents)}</td></tr>)}</tbody></table></div>
        </section>
        <section className="panel chart"><h2>Modeled cost</h2><dl className="replenishment-netting">
          <dt>No purchase penalty</dt><dd>{cents(p.no_purchase_penalty_cents)}</dd><dt>Purchase cost</dt><dd>{cents(p.purchase_cost_cents)}</dd>
          <dt>Target shortfall penalty</dt><dd>{cents(p.shortage_penalty_cents)}</dd><dt>Optimized total</dt><dd>{cents(p.optimized_cost_cents)}</dd>
        </dl><p className="small muted">New supplier deadline: {p.deadline_days} days from {f.origin_date}.</p></section>
        <p className="scope">Aggregate research preview, not a daily inventory simulation. Zero target shortfall does not guarantee no daily stockouts. Recommendations do not execute orders or persist reports; modeled costs are not realized savings.</p>
      </>}
    </main>
  </div>;
}
