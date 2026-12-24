import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {DisruptionReport, DisruptionRequest} from "./api";

const example:DisruptionRequest = {
  depot:{initial_stock:20,lead_time:2,max_order:30,holding_cents:1,purchase_cents:8,shipment_cents:2},
  retailers:[
    {retailer_id:"North",initial_stock:10,target:20,max_demand:8,lead_time:2,holding_cents:3,shortage_cents:80,service_target:.8},
    {retailer_id:"South",initial_stock:8,target:16,max_demand:6,lead_time:1,holding_cents:3,shortage_cents:90,service_target:.8},
  ],target:15,outage_start:8,outage_duration:6,outage_cap:0,horizon:30,episodes:40,seed:1600000,
};
const fields = [
  ["target","Depot inventory target",0,10000],["outage_start","Event start period",1,365],
  ["outage_duration","Event duration",1,365],["outage_cap","Event purchase cap",0,10000],
  ["horizon","Simulation horizon",1,365],["episodes","Paired episodes",2,500],
  ["seed","Evaluation seed",0,4294967295],
] as const;
type FieldName = typeof fields[number][0];
const defaultSettings = () => Object.fromEntries(fields.map(([k])=>[k,String(example[k])])) as Record<FieldName,string>;
const networkTemplate = JSON.stringify({depot:example.depot,retailers:example.retailers},null,2);
const pct = (n:number|null) => n===null?"—":(n*100).toFixed(2)+"%";
const num = (n:number) => n.toLocaleString("en-US",{maximumFractionDigits:3});
const delta = (n:number) => (n>0?"+":"")+num(n);

export function DisruptionWorkspace({online,connecting,reconnect,onBusy}:{
  online:boolean;connecting:boolean;reconnect:()=>void;onBusy:(busy:boolean)=>void;
}) {
  const [settings,setSettings]=useState(defaultSettings);
  const [network,setNetwork]=useState(networkTemplate);
  const [report,setReport]=useState<DisruptionReport|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const locked=useRef(false);
  async function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if(!online||locked.current)return;
    setError("");
    let config:unknown;
    try{config=JSON.parse(network);}catch{setError("Network settings must be valid JSON.");return;}
    if(typeof config!=="object"||config===null||Array.isArray(config)||
      Object.keys(config).sort().join(",")!=="depot,retailers"){
      setError("Network JSON must contain exactly depot and retailers.");return;
    }
    const values=Object.fromEntries(fields.map(([k])=>[k,Number(settings[k])])) as Record<FieldName,number>;
    if(fields.some(([k,,min,max])=>!settings[k].trim()||!Number.isInteger(values[k])||values[k]<min||values[k]>max)){
      setError("Enter integer settings within the displayed limits.");return;
    }
    if(values.outage_start+values.outage_duration-1>values.horizon){
      setError("The event must fit within the simulation horizon.");return;
    }
    const {depot}=config as {depot: unknown};
    if(typeof depot==="object"&&depot!==null&&!Array.isArray(depot)&&"max_order" in depot&&
      typeof depot.max_order==="number"&&Number.isInteger(depot.max_order)&&depot.max_order>=0&&
      values.outage_cap>depot.max_order){
      setError("Event purchase cap cannot exceed the depot max_order.");return;
    }
    locked.current=true;setBusy(true);onBusy(true);
    try{setReport((await api.compareDisruption({...config,...values})).report);}
    catch(e){setError(e instanceof Error?e.message:"Disruption simulation failed.");}
    finally{locked.current=false;setBusy(false);onBusy(false);}
  }
  function download(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    const link=document.createElement("a");link.href=url;link.download="supplier-disruption.json";
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <div className="workspace echelon-workspace disruption-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online||connecting||busy}>
      <h2>Scenario settings</h2>
      <button type="button" className="secondary" onClick={()=>{setSettings(defaultSettings());setNetwork(networkTemplate);}}>Load example</button>
      {fields.map(([k,label,min,max])=><label key={k}>{label}<input type="number" min={min} max={max} step={1} required value={settings[k]} onChange={e=>setSettings(s=>({...s,[k]:e.target.value}))}/></label>)}
      <div className="echelon-input"><label>Depot and retailers (JSON)<textarea required rows={18} maxLength={100000} spellCheck={false} value={network} onChange={e=>setNetwork(e.target.value)}/></label></div>
      <button type="submit" className="primary">{busy?"Comparing…":"Compare scenarios"}</button>
    </fieldset></form>{!online&&<button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}</aside>
    <main><div className="page-heading"><div><h1>Supplier disruption and recovery</h1>
      <p className="muted">Compare the same inventory policy and demand against reduced upstream order capacity.</p></div>
      <button className="secondary" disabled={!report} onClick={download}>Export disruption JSON</button></div>
      {error&&<div className="notice" role="alert">{error}{report&&" Previous report is still displayed."}</div>}
      {!report?<section className="empty panel"><h2>No disruption report</h2><p>Run a paired comparison to measure the service and cost impact.</p></section>:<>
        <p className="muted small" data-testid="disruption-context">Report: target {report.depot_target} · horizon {report.horizon} · {report.episodes} paired episodes · seed {report.seed} · event periods {report.outage.start}–{report.outage.end} · purchase cap {report.outage.purchase_cap} · Full evaluated configuration in JSON export</p>
        <div className="kpis">
          <section className="kpi panel"><span>Normal fill rate</span><strong data-testid="normal-fill">{pct(report.normal.fill_rate)}</strong></section>
          <section className="kpi panel"><span>Disrupted fill rate</span><strong data-testid="disrupted-fill">{pct(report.disrupted.fill_rate)}</strong></section>
          <section className="kpi panel"><span>Mean additional lost units</span><strong data-testid="lost-delta">{delta(report.paired.mean_lost_units_delta)}</strong><small>Disrupted minus normal per episode</small></section>
          <section className="kpi panel"><span>Mean cost difference</span><strong data-testid="cost-delta">{delta(report.paired.mean_cost_delta_cents)}¢</strong><small>Disrupted minus normal per episode</small></section>
        </div>
        <section className="panel chart frontier-panel"><h2>Service by period</h2>
          <p className="small muted">Fill rate from total demand across matched episodes. Shaded columns mark the order-cap event; missing rates are not zero.</p>
          <div className="disruption-legend"><span><i className="accent"/>Normal</span><span><i className="disrupted-bar"/>Disrupted</span><span><i className="missing-legend" aria-hidden="true">×</i>N/A (no demand)</span></div>
          <div className="disruption-scroll" role="region" aria-label="Period fill rates chart" tabIndex={0}>
            <div className="disruption-chart" style={{gridTemplateColumns:"repeat("+report.horizon+",minmax(24px,1fr))"}}>
              {report.normal.periods.map((p,i)=>{
                const d=report.disrupted.periods[i],event=p.period>=report.outage.start&&p.period<=report.outage.end;
                return <div key={p.period} className={"disruption-period"+(event?" outage-period":"")} title={`Period ${p.period}: normal ${p.fill_rate===null?"N/A":pct(p.fill_rate)}, disrupted ${d.fill_rate===null?"N/A":pct(d.fill_rate)}`}>
                  <div className="disruption-bars" aria-hidden="true">
                    {[p.fill_rate,d.fill_rate].map((v,j)=>v===null?
                      <div key={j} className="disruption-missing">×</div>:
                      <div key={j} className={j?"disrupted-bar":"accent"} style={{height:(v*100)+"%"}}/>)}
                  </div><small>{p.period}</small>
                </div>;
              })}
            </div>
          </div>
          <details><summary>Period metrics (rounded)</summary><div className="table-scroll"><table><thead><tr><th>Period</th><th>Normal fill</th><th>Disrupted fill</th><th>Normal purchases</th><th>Disrupted purchases</th><th>Normal arrivals</th><th>Disrupted arrivals</th></tr></thead>
            <tbody>{report.normal.periods.map((p,i)=>{const d=report.disrupted.periods[i];return <tr key={p.period}><th scope="row">{p.period}</th><td>{pct(p.fill_rate)}</td><td>{pct(d.fill_rate)}</td><td>{num(p.mean_purchased)}</td><td>{num(d.mean_purchased)}</td><td>{num(p.mean_received)}</td><td>{num(d.mean_received)}</td></tr>;})}</tbody>
          </table></div></details>
        </section>
        <section className="panel table-panel"><div className="panel-heading"><h2>Service before, during and after event</h2></div>
          <div className="table-scroll"><table><thead><tr><th>Phase</th><th>Normal fill</th><th>Disrupted fill</th><th>Demand</th></tr></thead>
            <tbody>{(["before","event","after"] as const).map(k=><tr key={k}><th scope="row">{k}</th><td>{pct(report.normal.phases[k]?.fill_rate??null)}</td><td>{pct(report.disrupted.phases[k]?.fill_rate??null)}</td><td>{report.normal.phases[k]?num(report.normal.phases[k].demand):"—"}</td></tr>)}</tbody>
          </table></div><p className="small muted disruption-note">The after-event phase measures service after order capacity resumes, not time to full recovery.</p></section>
        <section className="panel table-panel"><div className="panel-heading"><h2>Retailer impact</h2></div><div className="table-scroll"><table><thead><tr><th>Retailer</th><th>Normal fill</th><th>Disrupted fill</th><th>Service floor</th><th>Disrupted floor met</th></tr></thead>
          <tbody>{report.normal.retailers.map((r,i)=>{const d=report.disrupted.retailers[i];return <tr key={r.retailer_id}><th scope="row">{r.retailer_id}</th><td>{pct(r.fill_rate)}</td><td>{pct(d.fill_rate)}</td><td>{pct(r.service_target)}</td><td>{d.meets_service_target?"Yes":"No"}</td></tr>;})}</tbody>
        </table></div></section>
        <p className="scope">Synthetic fixed-policy comparison. No adaptive replenishment, lost shipments, or real-world forecast. Orders already placed arrive on schedule.</p>
      </>}
    </main>
  </div>;
}
