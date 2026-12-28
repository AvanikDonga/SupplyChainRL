import {parseBudgetReport} from "./budget-report";
import type {BudgetPolicy} from "./budget-report";

// The benchmark summary has full baseline episodes but only aggregate learned
// run rows. Recompute cross-run statistics from those rows, not cached summaries.
const algorithms = ["dqn","ppo"] as const;
const baselines = ["no_order","order_up_to","shortage_priority"] as const;
type Algorithm = typeof algorithms[number];
type Baseline = typeof baselines[number];
export type Stats = {mean:number|null; sampleStd:number|null; definedRuns:number};
export type BenchmarkRun = {
  seed:number;steps:number;cost:number;spend:number;fill:number|null;projected:number;
  deltas:Record<Baseline,number>;
};
export type BenchmarkAlgorithm = {
  name:Algorithm;runs:BenchmarkRun[];cost:Stats;spend:Stats;fill:Stats;projected:Stats;
  deltas:Record<Baseline,Stats>;
};
export type BenchmarkReport = {
  dailyBudget:number;episodeBudget:number;scenarioSeeds:number[];trainSeeds:number[];agentSeeds:number[];
  requestedSteps:number;baselines:BudgetPolicy[];algorithms:BenchmarkAlgorithm[];
  paired:{seed:number;delta:number}[];pairedStats:Stats;
};
const invalid=():never=>{throw new Error("Invalid or unsupported benchmark summary: expected consistent version 1 matched run data.");};
function object(value:unknown):Record<string,unknown>{
  if(!value||typeof value!=="object"||Array.isArray(value))return invalid();
  return value as Record<string,unknown>;
}
function finite(value:unknown,min:number,max:number):number{
  if(typeof value!=="number"||!Number.isFinite(value)||value<min||value>max)return invalid();
  return value;
}
function integer(value:unknown,min=0,max=Number.MAX_SAFE_INTEGER):number{
  const n=finite(value,min,max);
  if(!Number.isSafeInteger(n))return invalid();
  return n;
}
function array(value:unknown,min:number,max:number):unknown[]{
  if(!Array.isArray(value)||value.length<min||value.length>max)return invalid();
  return value;
}
function seeds(value:unknown,min:number,max:number,limit=Number.MAX_SAFE_INTEGER):number[]{
  const result=array(value,min,max).map(seed=>integer(seed,0,limit));
  if(new Set(result).size!==result.length)return invalid();
  return result;
}
const same=(a:number[],b:number[])=>a.length===b.length&&a.every((n,i)=>n===b[i]);
function exactKeys(value:Record<string,unknown>,names:readonly string[]){
  if(Object.keys(value).length!==names.length||names.some(name=>!Object.hasOwn(value,name)))return invalid();
}
export function stats(values:(number|null)[]):Stats{
  const defined=values.filter((n):n is number=>n!==null);
  if(!defined.length)return {mean:null,sampleStd:null,definedRuns:0};
  // Center first to avoid losing small deviations around a large cost.
  const origin=defined[0];
  const offsetMean=defined.reduce((sum,n)=>sum+(n-origin),0)/defined.length;
  const variance=defined.length>1?
    defined.reduce((sum,n)=>sum+((n-origin)-offsetMean)**2,0)/(defined.length-1):null;
  return {mean:origin+offsetMean,sampleStd:variance===null?null:Math.sqrt(variance),definedRuns:defined.length};
}
export function parseBudgetBenchmark(value:unknown):BenchmarkReport{
  const doc=object(value);
  if(doc.schema_version!==1||doc.kind!=="budget_inventory_benchmark")return invalid();
  const input=object(doc.input);
  const dailyBudget=integer(input.daily_budget_cents),episodeBudget=integer(input.episode_budget_cents);
  const agentSeeds=seeds(doc.agent_seeds,2,5,2**32-1);
  const trainSeeds=seeds(doc.train_seeds,1,100),scenarioSeeds=seeds(doc.eval_seeds,1,100);
  if(trainSeeds.some(seed=>scenarioSeeds.includes(seed))||
    !same(trainSeeds,seeds(input.train_seeds,1,100))||!same(scenarioSeeds,seeds(input.eval_seeds,1,100)))return invalid();
  const requestedSteps=integer(doc.requested_timesteps_per_run,128,100000);
  const skus=array(input.skus,1,12).map(object);
  const ids=skus.map(sku=>sku.sku_id);
  if(ids.some(id=>typeof id!=="string")||new Set(ids).size!==ids.length)return invalid();
  exactKeys(object(input.targets),ids as string[]);
  const horizons=skus.map(sku=>integer(object(sku.config).horizon,1,366));
  const horizon=horizons[0];
  if(horizons.some(n=>n!==horizon))return invalid();
  const dailyCap=BigInt(dailyBudget)*BigInt(horizon);
  const spendCap=Number(dailyCap<BigInt(episodeBudget)?dailyCap:BigInt(episodeBudget));
  const baselineRecords=object(doc.baselines);
  exactKeys(baselineRecords,baselines);
  const baselineReport=parseBudgetReport({schema_version:1,scenario_version:1,kind:"budget_policy_comparison",
    daily_budget_cents:dailyBudget,episode_budget_cents:episodeBudget,targets:input.targets,
    seeds:scenarioSeeds,policies:baselineRecords});
  if(baselineReport.policies.some(policy=>policy.episodes.some(row=>row.spend>spendCap)))return invalid();
  const hasDemand=baselineReport.policies[0].fill!==null;
  const algorithmRecords=object(doc.algorithms);
  exactKeys(algorithmRecords,algorithms);
  const actualSteps={dqn:Math.ceil(requestedSteps/4)*4,ppo:Math.ceil(requestedSteps/128)*128};
  if(agentSeeds.length*(actualSteps.dqn+actualSteps.ppo)>500000)return invalid();
  const summaries=algorithms.map(name=>{
    const entries=array(object(algorithmRecords[name]).runs,agentSeeds.length,agentSeeds.length);
    const runs=entries.map((entry,i):BenchmarkRun=>{
      const row=object(entry);
      const seed=integer(row.agent_seed,0,2**32-1),steps=integer(row.actual_timesteps,128,100127);
      if(seed!==agentSeeds[i]||steps!==actualSteps[name])return invalid();
      const cost=finite(row.mean_cost_cents,0,Number.MAX_SAFE_INTEGER);
      const spend=finite(row.mean_purchase_spend_cents,0,spendCap);
      if(spend>cost)return invalid();
      const fill=row.unit_fill_rate===null?null:finite(row.unit_fill_rate,0,1);
      if(hasDemand!==(fill!==null))return invalid();
      const projected=finite(row.mean_projected_steps,0,horizon);
      const reported=object(row.paired_cost_delta_vs_baselines_cents);
      exactKeys(reported,baselines);
      const deltas={} as Record<Baseline,number>;
      for(const base of baselines){
        const baselineCost=baselineReport.policies.find(p=>p.name===base)!.meanCost;
        const delta=finite(reported[base],-Number.MAX_SAFE_INTEGER,Number.MAX_SAFE_INTEGER);
        // The Python runner computes mean paired differences from integer
        // episode costs. Only aggregate run means are available here; allow
        // floating-point cancellation error but reject contradictory deltas.
        const tolerance=1e-9+4*Number.EPSILON*Math.max(cost,baselineCost,Math.abs(delta));
        if(Math.abs(delta-(cost-baselineCost))>tolerance)return invalid();
        deltas[base]=delta;
      }
      return {seed,steps,cost,spend,fill,projected,deltas};
    });
    const deltas={} as Record<Baseline,Stats>;
    for(const base of baselines)deltas[base]=stats(runs.map(run=>run.deltas[base]));
    return {name,runs,cost:stats(runs.map(run=>run.cost)),spend:stats(runs.map(run=>run.spend)),
      fill:stats(runs.map(run=>run.fill)),projected:stats(runs.map(run=>run.projected)),deltas};
  });
  const paired=summaries[0].runs.map((row,i)=>({seed:row.seed,delta:summaries[1].runs[i].cost-row.cost}));
  return {dailyBudget,episodeBudget,scenarioSeeds,trainSeeds,agentSeeds,requestedSteps,
    baselines:baselineReport.policies,algorithms:summaries,paired,pairedStats:stats(paired.map(row=>row.delta))};
}
