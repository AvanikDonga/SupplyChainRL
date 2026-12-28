import type {BenchmarkReport,Stats} from "./budget-benchmark-report";

const labels:Record<string,string>={no_order:"No order",order_up_to:"Order up to",shortage_priority:"Shortage priority",dqn:"DQN",ppo:"PPO"};
const number=new Intl.NumberFormat("en-US",{maximumFractionDigits:2});
const cents=(n:number|null)=>n===null?"—":number.format(n)+"¢";
const percent=(n:number|null)=>n===null?"—":(n*100).toFixed(1)+"%";
const points=(n:number|null)=>n===null?"—":(n*100).toFixed(1)+" pp";
const value=(n:number|null)=>n===null?"—":number.format(n);
const stat=(s:Stats,format:(n:number|null)=>string=cents)=>format(s.mean);

export function BudgetBenchmarkView({report}:{report:BenchmarkReport}){
  const policies=[
    ...report.baselines.map(p=>({name:p.name,cost:p.meanCost,spend:p.meanSpend,fill:p.fill,
      costStd:null,spendStd:null,fillStd:null,runs:null})),
    ...report.algorithms.map(p=>({name:p.name,cost:p.cost.mean!,spend:p.spend.mean!,
      fill:p.fill.mean,costStd:p.cost.sampleStd,spendStd:p.spend.sampleStd,fillStd:p.fill.sampleStd,runs:p.runs.length})),
  ];
  const scale=Math.max(1,...policies.map(p=>p.cost));
  return <>
    <p className="notice" data-testid="budget-source">Imported multi-seed benchmark (not independently verified)</p>
    <div className="kpis">
      <section className="panel kpi"><span>Training runs</span><strong data-testid="benchmark-runs">{report.agentSeeds.length*2}</strong><small>{report.agentSeeds.length} agent seeds per algorithm</small></section>
      <section className="panel kpi"><span>Held-out scenarios</span><strong>{report.scenarioSeeds.length}</strong><small>{report.trainSeeds.length} separate training scenarios</small></section>
      <section className="panel kpi"><span>Mean PPO − DQN cost</span><strong data-testid="benchmark-paired-mean">{cents(report.pairedStats.mean)}</strong><small>Negative favors PPO in this study</small></section>
    </div>
    <div className="charts">
      <section className="panel chart"><h2>Mean total inventory cost</h2><p className="small muted">Learned policies averaged across training seeds; fixed policies evaluated once on the same scenarios.</p>
        <div className="bar-chart">{policies.map(p=><div key={p.name}><div className="bar-label"><span>{labels[p.name]}</span><strong data-testid={`benchmark-cost-${p.name}`}>{cents(p.cost)}</strong></div>
          <div className="bar-track" aria-hidden="true"><div className="bar-fill blue" style={{width:100*p.cost/scale+"%"}}/></div></div>)}</div>
      </section>
      <section className="panel chart"><h2>Mean purchasing-cap utilization</h2><p className="small muted">Episode cap {cents(report.episodeBudget)} · daily cap {cents(report.dailyBudget)}.</p>
        <div className="bar-chart">{policies.map(p=>{
          const ratio=report.episodeBudget?Math.min(1,p.spend/report.episodeBudget):null;
          return <div key={p.name}><div className="bar-label"><span>{labels[p.name]} · {cents(p.spend)}</span><strong>{percent(ratio)}</strong></div>
            <div className="bar-track" aria-hidden="true"><div className="bar-fill accent" style={{width:100*(ratio??0)+"%"}}/></div></div>;
        })}</div></section>
    </div>
    <section className="panel table-panel"><div className="panel-heading"><h2>Policy statistics</h2></div>
      <div className="table-scroll"><table><thead><tr><th>Policy</th><th>Mean cost</th><th>Cost SD</th><th>Mean spend</th><th>Spend SD</th><th>Mean fill</th><th>Fill SD</th><th>Training runs</th></tr></thead><tbody>
        {policies.map(p=><tr key={p.name}><th scope="row">{labels[p.name]}</th><td>{cents(p.cost)}</td><td>{cents(p.costStd)}</td><td>{cents(p.spend)}</td><td>{cents(p.spendStd)}</td><td>{percent(p.fill)}</td><td>{points(p.fillStd)}</td><td>{p.runs??"—"}</td></tr>)}
      </tbody></table></div><p className="small muted">SD = sample standard deviation across agent seeds, not across scenarios; unavailable for fixed baselines. Fill SD is in percentage points.</p>
    </section>
    <section className="panel table-panel"><div className="panel-heading"><h2>Cost difference against fixed policies</h2></div>
      <div className="table-scroll"><table><thead><tr><th>Learned policy</th><th>Fixed policy</th><th>Mean paired cost difference</th><th>Sample SD</th></tr></thead><tbody>
        {report.algorithms.flatMap(p=>Object.entries(p.deltas).map(([name,s])=><tr key={p.name+name}><th scope="row">{labels[p.name]}</th><td>{labels[name]}</td><td>{stat(s)}</td><td>{cents(s.sampleStd)}</td></tr>))}
      </tbody></table></div><p className="small muted">Negative means lower mean modeled cost than the named baseline. Scenario-paired differences are reported by the trainer.</p>
    </section>
    <section className="panel table-panel"><div className="panel-heading"><h2>Matched agent-seed comparison</h2></div>
      <div className="table-scroll"><table><thead><tr><th>Agent seed</th><th>DQN mean cost</th><th>PPO mean cost</th><th>PPO − DQN</th></tr></thead><tbody>
        {report.paired.map((row,i)=><tr key={row.seed}><th scope="row">{row.seed}</th><td>{cents(report.algorithms[0].runs[i].cost)}</td><td>{cents(report.algorithms[1].runs[i].cost)}</td><td>{cents(row.delta)}</td></tr>)}
      </tbody></table></div><p className="small muted">Paired mean difference {cents(report.pairedStats.mean)} · sample SD {cents(report.pairedStats.sampleStd)}. Matching agent seeds does not imply identical random draws.</p>
    </section>
    <section className="panel table-panel"><div className="panel-heading"><h2>Training run detail</h2></div>
      <div className="table-scroll"><table><thead><tr><th>Algorithm</th><th>Agent seed</th><th>Actual steps</th><th>Mean cost</th><th>Mean spend</th><th>Fill rate</th><th>Mean projected steps</th></tr></thead><tbody>
        {report.algorithms.flatMap(p=>p.runs.map(r=><tr key={p.name+r.seed}><th scope="row">{labels[p.name]}</th><td>{r.seed}</td><td>{number.format(r.steps)}</td><td>{cents(r.cost)}</td><td>{cents(r.spend)}</td><td>{percent(r.fill)}</td><td>{number.format(r.projected)}</td></tr>))}
      </tbody></table></div><p className="small muted">Requested {number.format(report.requestedSteps)} steps per run. Mean projected steps describe how often the budget and inventory limits adjusted requested actions per episode.</p>
      <p className="small muted">{report.algorithms.map(p=>`${labels[p.name]}: ${value(p.projected.mean)} mean projected steps (SD ${value(p.projected.sampleStd)}); ${p.fill.definedRuns}/${p.runs.length} defined fill rates`).join(" · ")}</p>
    </section>
    <p className="scope">Synthetic benchmark preview. Statistics describe variability across training seeds on a fixed evaluation set, not confidence intervals or real-world performance. Learned episode data and checkpoint provenance are not present in the summary; open individual training reports for SKU and episode details.</p>
  </>;
}
