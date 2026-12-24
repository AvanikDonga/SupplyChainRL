import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {RecoveryCandidate, RecoveryReport, RecoveryRequest} from "./api";

const example:RecoveryRequest = {
  depot:{initial_stock:20,lead_time:2,max_order:30,holding_cents:1,purchase_cents:8,shipment_cents:2},
  retailers:[
    {retailer_id:"North",initial_stock:10,target:20,max_demand:8,lead_time:2,holding_cents:3,shortage_cents:80,service_target:.8},
    {retailer_id:"South",initial_stock:8,target:16,max_demand:6,lead_time:1,holding_cents:3,shortage_cents:90,service_target:.8},
  ],target:15,outage_start:8,outage_duration:6,outage_cap:0,boosts:[5,10,15,20],
  recovery_periods:[2,4,6,8],horizon:30,episodes:40,tuning_seed:1700000,test_seed:1800000,
};
const template=JSON.stringify(example,null,2);
const pct=(n:number|null)=>n===null?"—":(n*100).toFixed(2)+"%";
const num=(n:number)=>n.toLocaleString("en-US",{maximumFractionDigits:3});
const delta=(n:number)=>(n>0?"+":"")+num(n);
const policy=(c:RecoveryCandidate)=>c.boost_units===0?"Fixed baseline":"+"+c.boost_units+" units × "+c.recovery_periods+" periods";
const same=(a:RecoveryCandidate,b:RecoveryCandidate|null)=>!!b&&a.boost_units===b.boost_units&&a.recovery_periods===b.recovery_periods;

export function RecoveryWorkspace({online,connecting,reconnect,onBusy}:{
  online:boolean;connecting:boolean;reconnect:()=>void;onBusy:(busy:boolean)=>void;
}) {
  const [input,setInput]=useState(template);
  const [submitted,setSubmitted]=useState<string|null>(null);
  const [report,setReport]=useState<RecoveryReport|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const locked=useRef(false);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(!online||locked.current)return;
    setError("");
    let payload:unknown;
    try{payload=JSON.parse(input);}catch{setError("Recovery settings must be valid JSON.");return;}
    if(typeof payload!=="object"||payload===null||Array.isArray(payload)){
      setError("Enter a JSON object with depot, retailers and recovery settings.");return;
    }
    locked.current=true;setBusy(true);onBusy(true);
    try{setReport((await api.optimizeRecovery(payload)).report);setSubmitted(input);}
    catch(e){setError(e instanceof Error?e.message:"Recovery optimization failed.");}
    finally{locked.current=false;setBusy(false);onBusy(false);}
  }
  function download(){
    if(!report)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    const link=document.createElement("a");link.href=url;link.download="recovery-optimization.json";
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const selected=report?.selected_tuning??null,held=report?.held_out;
  const maxCost=Math.max(1,...(report?.candidates.map(c=>c.mean_cost_cents)??[]));
  return <div className="workspace echelon-workspace recovery-workspace">
    <aside className="sidebar"><form onSubmit={submit}><fieldset disabled={!online||connecting||busy}>
      <h2>Recovery settings</h2>
      <div className="echelon-input"><div className="section-title"><strong>Network and policy grid</strong><button type="button" className="text-button" onClick={()=>setInput(template)}>Load example</button></div>
        <label>Recovery configuration (JSON)<textarea required rows={26} maxLength={100000} spellCheck={false} value={input} onChange={e=>setInput(e.target.value)}/></label>
        <p className="small muted">Specify positive boosts and durations; the fixed baseline is included automatically. At most 100 policies.</p></div>
      <button type="submit" className="primary">{busy?"Optimizing…":"Optimize recovery"}</button>
    </fieldset></form>{!online&&<button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}</aside>
    <main><div className="page-heading"><div><h1>Recovery policy optimization</h1><p className="muted">Choose a temporary depot buffer after capacity resumes, then evaluate on separate demand seeds.</p></div>
      <button className="secondary" disabled={!report} onClick={download}>Export recovery JSON</button></div>
      {error&&<div className="notice" role="alert">{error}{report&&" Previous report is still displayed."}</div>}
      {!error&&report&&submitted!==input&&<p className="notice" role="status">Settings changed. Previous report is still displayed until a successful optimization.</p>}
      {!report?<section className="empty panel"><h2>No recovery report</h2><p>Run the example or configure a recovery policy grid.</p></section>:<>
        <p className="small muted" data-testid="recovery-context">Report: base target {report.base_target} · event periods {report.outage.start}–{report.outage.end} · {report.episodes} episodes · tuning seed {report.tuning_seed} · test seed {report.test_seed}</p>
        <div className="kpis">
          <section className="kpi panel"><span>Tuning result</span><strong data-testid="recovery-status">{selected?"Feasible":"Infeasible"}</strong><small>{selected?"Selected by tuning cost":"No policy met every retailer floor"}</small></section>
          <section className="kpi panel"><span>Selected recovery policy</span><strong data-testid="recovery-policy">{selected?policy(selected):"—"}</strong><small>{selected&&selected.boost_units>0?("Target "+(report.base_target+selected.boost_units)+" after restoration"):"No temporary uplift selected"}</small></section>
          <section className="kpi panel"><span>Held-out mean lost units difference</span><strong data-testid="recovery-lost-delta">{held?delta(held.paired.mean_lost_units_delta):"—"}</strong><small>Selected minus baseline per episode</small></section>
          <section className="kpi panel"><span>Held-out mean cost difference</span><strong data-testid="recovery-cost-delta">{held?delta(held.paired.mean_cost_delta_cents)+"¢":"—"}</strong><small>Selected minus baseline per episode</small></section>
        </div>
        {held&&<>
          <section className="panel table-panel"><div className="panel-heading"><h2>Independent held-out comparison</h2></div>
            <div className="table-scroll"><table><thead><tr><th>Metric</th><th>Fixed baseline</th><th>Selected policy</th></tr></thead><tbody>
              <tr><th scope="row">Overall fill rate</th><td>{pct(held.baseline.fill_rate)}</td><td>{pct(held.selected.fill_rate)}</td></tr>
              <tr><th scope="row">After-event fill rate</th><td>{pct(held.baseline.after_event_fill_rate)}</td><td>{pct(held.selected.after_event_fill_rate)}</td></tr>
              <tr><th scope="row">Mean lost units</th><td>{num(held.baseline.mean_lost_units)}</td><td>{num(held.selected.mean_lost_units)}</td></tr>
              <tr><th scope="row">Mean cost</th><td>{num(held.baseline.mean_cost_cents)}¢</td><td>{num(held.selected.mean_cost_cents)}¢</td></tr>
            </tbody></table></div>
            <p className="small muted disruption-note">Selected policy was cheaper in {pct(held.paired.fraction_cheaper)} of paired episodes and had fewer lost units in {pct(held.paired.fraction_fewer_lost_units)}. These are sample fractions, not forecasts.</p>
            <p className="small disruption-note" data-testid="recovery-held-service">{held.selected.all_service_targets_met?"All held-out retailer service floors met.":"One or more held-out retailer service floors missed. No reselection."}</p>
          </section>
          <section className="panel table-panel"><div className="panel-heading"><h2>Held-out retailer service</h2></div><div className="table-scroll"><table><thead><tr><th>Retailer</th><th>Baseline fill</th><th>Selected fill</th><th>Floor</th><th>Selected floor met</th></tr></thead>
            <tbody>{held.selected.retailers.map((r,i)=><tr key={r.retailer_id}><th scope="row">{r.retailer_id}</th><td>{pct(held.baseline.retailers[i].fill_rate)}</td><td>{pct(r.fill_rate)}</td><td>{pct(r.service_target)}</td><td>{r.meets_service_target?"Yes":"No"}</td></tr>)}</tbody>
          </table></div></section>
        </>}
        <section className="panel chart frontier-panel"><h2>Tuning candidate costs</h2>
          <p className="small muted">Green denotes policies meeting every tuning service floor. Selection uses tuning results only.</p>
          <div className="bar-chart">{report.candidates.map(c=><div key={policy(c)}><div className="bar-label"><span>{policy(c)}{same(c,selected)?" · Selected":""}</span><strong>{num(c.mean_cost_cents)}¢</strong></div>
            <div className="bar-track" aria-hidden="true"><div className={"bar-fill "+(c.all_service_targets_met?"accent":"neutral")} style={{width:(c.mean_cost_cents/maxCost*100)+"%"}}/></div>
            <small className="muted">{c.all_service_targets_met?"Feasible":"Infeasible"} · fill {pct(c.fill_rate)}</small></div>)}</div>
        </section>
        <section className="panel table-panel"><div className="panel-heading"><h2>Complete tuning grid</h2></div><div className="table-scroll"><table><thead><tr><th>Policy</th><th>Mean cost</th><th>Mean lost units</th><th>Overall fill</th><th>After-event fill</th><th>Floors met</th></tr></thead>
          <tbody>{report.candidates.map(c=><tr key={policy(c)}><th scope="row">{policy(c)}{same(c,selected)?" · Selected":""}</th><td>{num(c.mean_cost_cents)}¢</td><td>{num(c.mean_lost_units)}</td><td>{pct(c.fill_rate)}</td><td>{pct(c.after_event_fill_rate)}</td><td>{c.all_service_targets_met?"Yes":"No"}</td></tr>)}</tbody>
        </table></div></section>
        <p className="scope">Synthetic fixed-grid policy search, not reinforcement learning or an adaptive real-world forecast. No guarantee of full service recovery.</p>
      </>}
    </main></div>;
}
