import {useRef,useState} from "react";
import type {FormEvent,ChangeEvent} from "react";
import {api} from "./api";
import {parseBudgetReport} from "./budget-report";
import type {BudgetReport} from "./budget-report";
import {parseBudgetBenchmark} from "./budget-benchmark-report";
import type {BenchmarkReport} from "./budget-benchmark-report";
import {BudgetBenchmarkView} from "./budget-benchmark-view";

const example = {
  daily_budget_cents:20,episode_budget_cents:41,
  skus:[
    {sku_id:"A",config:{horizon:4,initial_stock:3,max_order:6,holding:2,shortage:12,
      unit_order:3,fixed_order:2,initial_receipts:[]},
      demand:[{value:2,weight:1},{value:4,weight:2}],lead_time:[{value:1,weight:1},{value:2,weight:1}]},
    {sku_id:"B",config:{horizon:4,initial_stock:2,max_order:4,holding:1,shortage:20,
      unit_order:5,fixed_order:1,initial_receipts:[{due_day:2,units:2}]},
      demand:[{value:1,weight:1},{value:3,weight:1}],lead_time:[{value:1,weight:1},{value:3,weight:1}]},
  ],targets:{A:7,B:6},seeds:Array.from({length:20},(_,i)=>100000+i),
};
const template=JSON.stringify(example,null,2);
const labels:Record<string,string>={no_order:"No order",order_up_to:"Order up to",shortage_priority:"Shortage priority",dqn:"DQN",ppo:"PPO"};
const number=new Intl.NumberFormat("en-US",{maximumFractionDigits:2});
const cents=(n:number)=>number.format(n)+"¢";
const percent=(n:number|null)=>n===null?"—":(n*100).toFixed(1)+"%";
const bytes=(s:string)=>new TextEncoder().encode(s).length;
const MAX_IMPORT=8*1024*1024;

export function BudgetPolicyWorkspace({online,connecting,reconnect,onBusy}:{
  online:boolean;connecting:boolean;reconnect:()=>void;onBusy:(busy:boolean)=>void;
}) {
  const [input,setInput]=useState(template);
  const [report,setReport]=useState<BudgetReport|null>(null);
  const [raw,setRaw]=useState<unknown>(null);
  const [benchmark,setBenchmark]=useState<BenchmarkReport|null>(null);
  const [submitted,setSubmitted]=useState<string|null>(null);
  const [policy,setPolicy]=useState("no_order");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const locked=useRef(false);
  const oversized=bytes(input)>16384;
  function accept(data:unknown,settings:string|null) {
    const parsed=parseBudgetReport(data);
    setBenchmark(null);setReport(parsed);setRaw(data);setSubmitted(settings);setPolicy(parsed.policies[0].name);
  }
  function edit(value:string){setInput(value);setError("");}
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!online||locked.current||oversized)return;
    setError("");
    locked.current=true;setBusy(true);onBusy(true);
    try{const result=await api.compareBudgetPolicies(input);accept(result.report,input);}
    catch(e){setError(e instanceof Error?e.message:"Comparison failed.");}
    finally{locked.current=false;setBusy(false);onBusy(false);}
  }
  async function load(event:ChangeEvent<HTMLInputElement>,kind:"training"|"benchmark") {
    const file=event.target.files?.[0];
    event.target.value="";
    if(!file||locked.current)return;
    setError("");
    if(file.size>MAX_IMPORT){setError("Report exceeds 8 MiB.");return;}
    locked.current=true;setBusy(true);onBusy(true);
    try{
      const parsed:unknown=JSON.parse(await file.text());
      if(kind==="benchmark"){
        const result=parseBudgetBenchmark(parsed);
        setBenchmark(result);setReport(null);setRaw(parsed);setSubmitted(null);
      }else{
        const result=parseBudgetReport(parsed);
        if(result.source!=="training")throw new Error("Choose a version 1 training results.json file, not a benchmark summary or baseline report.");
        accept(parsed,null);
      }
    }catch(e){setError(e instanceof SyntaxError?"Report must be valid JSON.":e instanceof Error?e.message:"Import failed.");}
    finally{locked.current=false;setBusy(false);onBusy(false);}
  }
  function download(){
    if(!report&&!benchmark)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(raw,null,2)],{type:"application/json"}));
    const link=document.createElement("a");link.href=url;
    link.download=benchmark?"budget-benchmark-summary.json":report?.source==="training"?"budget-training-report.json":"budget-policy-comparison.json";
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const selected=report?.policies.find(p=>p.name===policy);
  const scale=Math.max(1,...(report?.policies.map(p=>p.meanCost)??[]));
  const changed=report?.source==="baseline"&&submitted!==input;
  return <div className="workspace budget-workspace">
    <aside className="sidebar">
      <form onSubmit={submit}><fieldset disabled={!online||connecting||busy}>
        <h2>Baseline simulation</h2>
        <div className="budget-input"><div className="section-title"><strong>Scenario config</strong>
          <button type="button" className="text-button" onClick={()=>edit(template)}>Load example</button></div>
          <label>Budget policy configuration (JSON)<textarea rows={22} required spellCheck={false}
            maxLength={16384} value={input} onChange={e=>edit(e.target.value)}/></label>
          <p className={oversized?"small risk-text":"small muted"}>{number.format(bytes(input))} / 16,384 UTF-8 bytes</p>
        </div>
        <button type="submit" className="primary" disabled={oversized}>{busy?"Working…":"Compare baseline policies"}</button>
      </fieldset></form>
      {!online&&<button className="secondary" disabled={connecting||busy} onClick={reconnect}>Reconnect</button>}
      <section className="budget-import control-panel">
        <h2>View learned policy</h2><p className="small muted">Open a local training results.json (DQN or PPO). No model runs in the browser; the file is not sent to the API.</p>
        <label>Training results JSON<input type="file" accept=".json,application/json" disabled={busy} onChange={e=>void load(e,"training")}/></label>
        <label>Benchmark summary JSON<input type="file" accept=".json,application/json" disabled={busy} onChange={e=>void load(e,"benchmark")}/></label>
        <p className="small muted">Training results.json or benchmark summary.json, 8 MiB maximum per file. Use trusted synthetic reports only.</p>
      </section>
    </aside>
    <main>
      <div className="page-heading"><div><h1>Budget policy comparison</h1><p className="muted">Matched inventory scenarios with shared purchasing limits.</p></div>
        <button className="secondary" disabled={(!report&&!benchmark)||busy} onClick={download}>Export budget report JSON</button></div>
      {error&&<div className="notice" role="alert">{error}{(report||benchmark)&&" Previous report is still displayed."}</div>}
      {!error&&changed&&<p className="notice" role="status">Settings changed. Previous report is still displayed.</p>}
      {benchmark?<BudgetBenchmarkView report={benchmark}/>:!report||!selected?<section className="empty panel"><h2>No budget report</h2><p>Compare the fixed policies or open a saved training or benchmark report.</p></section>:<>
        <p className="notice" data-testid="budget-source">{report.source==="baseline"?"Baseline simulation":`Imported ${labels[report.algorithm!]} training result · agent seed ${report.agentSeed} (not independently verified)`}</p>
        <div className="kpis">
          <section className="panel kpi"><span>Daily purchase cap</span><strong>{cents(report.dailyBudget)}</strong><small>Applies across all SKUs</small></section>
          <section className="panel kpi"><span>Episode purchase cap</span><strong data-testid="budget-cap">{cents(report.episodeBudget)}</strong><small>Includes fixed order fees</small></section>
          <section className="panel kpi"><span>Matched scenarios</span><strong>{report.seeds.length}</strong><small>Same demand per SKU and seed</small></section>
        </div>
        <div className="charts">
          <section className="panel chart"><h2>Mean total inventory cost</h2><p className="small muted">Holding, shortage and purchasing costs per episode.</p>
            <div className="bar-chart">{report.policies.map(p=><div key={p.name}><div className="bar-label"><span>{labels[p.name]}</span><strong data-testid={`budget-cost-${p.name}`}>{cents(p.meanCost)}</strong></div>
                <div className="bar-track" aria-hidden="true"><div className="bar-fill blue" style={{width:100*p.meanCost/scale+"%"}}/></div></div>)}</div></section>
          <section className="panel chart"><h2>Purchase budget utilization</h2><p className="small muted">Mean spend / episode cap. A zero cap has no defined rate.</p>
            <div className="bar-chart">{report.policies.map(p=><div key={p.name}><div className="bar-label"><span>{labels[p.name]} · {cents(p.meanSpend)}</span><strong>{percent(p.budgetUsed)}</strong></div>
                <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:100*(p.budgetUsed??0)+"%"}}/></div></div>)}</div></section>
        </div>
        <section className="panel table-panel"><div className="panel-heading"><h2>Policy metrics</h2></div><div className="table-scroll"><table>
          <thead><tr><th>Policy</th><th>Unit fill rate</th><th>Cost delta vs no order</th><th>Mean purchase spend</th></tr></thead>
          <tbody>{report.policies.map(p=><tr key={p.name}><th scope="row">{labels[p.name]}</th><td>{percent(p.fill)}</td><td>{cents(p.delta)}</td><td>{cents(p.meanSpend)}</td></tr>)}</tbody></table></div></section>
        <section className="panel chart budget-detail"><h2>SKU and episode detail</h2><label>Policy detail<select value={policy} onChange={e=>setPolicy(e.target.value)}>{report.policies.map(p=><option key={p.name} value={p.name}>{labels[p.name]}</option>)}</select></label>
          <div className="table-scroll"><table><thead><tr><th>SKU</th><th>Demand</th><th>Served</th><th>Unit fill rate</th></tr></thead><tbody>
            {selected.skus.map(s=><tr key={s.id}><th scope="row">{s.id}</th><td>{number.format(s.demand)}</td><td>{number.format(s.served)}</td><td>{percent(s.fill)}</td></tr>)}</tbody></table></div>
          <div className="table-scroll"><table><thead><tr><th>Scenario seed</th><th>Total cost</th><th>Purchase spend</th><th>Budget remaining</th><th>Unit fill rate</th></tr></thead>
            <tbody>{selected.episodes.map(row=><tr key={row.seed}><th scope="row">{row.seed}</th><td>{cents(row.cost)}</td><td>{cents(row.spend)}</td><td>{cents(row.remaining)}</td><td>{percent(row.fill)}</td></tr>)}</tbody></table></div>
        </section>
        <p className="scope">Synthetic research preview. Comparison uses fixed policies or a single imported training run; it is not evidence of real-world savings or guaranteed service. No orders are executed.</p>
      </>}
    </main>
  </div>;
}
