// Validate the fields used in the view and derive metrics from matched episode rows.
// A local import is untrusted data, not proof that a checkpoint was trained.
const baseNames = ["no_order", "order_up_to", "shortage_priority"] as const;
export type BudgetPolicy = {
  name: string; meanCost: number; meanSpend: number; fill: number | null;
  budgetUsed: number | null; delta: number; skus: {id: string; demand: number; served: number; fill: number | null}[];
  episodes: {seed: number; cost: number; spend: number; remaining: number; fill: number | null}[];
};
export type BudgetReport = {
  source: "baseline" | "training"; algorithm?: string; agentSeed?: number;
  dailyBudget: number; episodeBudget: number; seeds: number[]; policies: BudgetPolicy[];
};
const invalid = (): never => {throw new Error("Invalid or unsupported budget report: expected matched, consistent version 1 episode data.");};
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return invalid();
  return value as Record<string, unknown>;
}
function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) return invalid();
  return value;
}
function array(value: unknown, max: number): unknown[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > max) return invalid();
  return value;
}
const rate = (served: number, demand: number) => demand ? served / demand : null;
function units(row: Record<string, unknown>) {
  const demand = count(row.demand), served = count(row.served), lost = count(row.lost);
  if (served > demand || demand - served !== lost) return invalid();
  return {demand, served};
}
export function parseBudgetReport(value: unknown): BudgetReport {
  const doc = object(value);
  if (doc.schema_version !== 1 || doc.scenario_version !== 1) return invalid();
  const training = doc.kind === "budget_inventory_training";
  if (!training && doc.kind !== "budget_policy_comparison") return invalid();
  const config = training ? object(doc.input) : doc;
  const dailyBudget = count(config.daily_budget_cents), episodeBudget = count(config.episode_budget_cents);
  const seeds = array(training ? doc.eval_seeds : doc.seeds, 100).map(count);
  if (new Set(seeds).size !== seeds.length) return invalid();
  if (training) {
    const train = array(doc.train_seeds, 100).map(count);
    if (new Set(train).size !== train.length || train.some(seed => seeds.includes(seed))) return invalid();
    const inputTrain = array(config.train_seeds,100).map(count), inputEval = array(config.eval_seeds,100).map(count);
    if (JSON.stringify(inputTrain)!==JSON.stringify(train) || JSON.stringify(inputEval)!==JSON.stringify(seeds)) return invalid();
  }
  const ids = Object.keys(object(config.targets)).sort();
  if (!ids.length || ids.length > 12 || ids.some(id => !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(id))) return invalid();
  const algorithm = training ? doc.algorithm : undefined;
  if (training && algorithm !== "dqn" && algorithm !== "ppo") return invalid();
  const agentSeed = training ? count(doc.agent_seed) : undefined;
  if (agentSeed !== undefined && agentSeed > 2**32-1) return invalid();
  const records = object(training ? doc.evaluation : doc.policies);
  const names = [...baseNames, ...(typeof algorithm === "string" ? [algorithm] : [])];
  if (Object.keys(records).length !== names.length || names.some(name => !Object.hasOwn(records,name))) return invalid();
  let reference: BudgetPolicy | undefined;
  let referenceDemand: number[][] | undefined;
  const policies = names.map(name => {
    const rows = array(object(records[name]).episodes, 100);
    if (rows.length !== seeds.length) return invalid();
    const skuTotals = ids.map(id => ({id, demand:0, served:0}));
    const matched: number[][] = [];
    const episodes = rows.map((value,index) => {
      const row = object(value);
      const seed = count(row.seed), cost = count(row.total_cost_cents), spend = count(row.purchase_spend_cents);
      const remaining = count(row.remaining_episode_budget_cents);
      if (seed !== seeds[index] || spend > episodeBudget || remaining !== episodeBudget-spend || cost < spend) return invalid();
      const {demand,served} = units(row);
      const perSku = object(row.per_sku);
      if (Object.keys(perSku).length !== ids.length) return invalid();
      let sumDemand=0, sumServed=0, sumCost=0, sumSpend=0;
      const demands = ids.map((id,i) => {
        if (!Object.hasOwn(perSku,id)) return invalid();
        const item = object(perSku[id]);
        const counts = units(item);
        sumCost += count(item.total_cost_cents);
        sumSpend += count(item.purchase_cost_cents) + count(item.fixed_order_cost_cents);
        sumDemand += counts.demand; sumServed += counts.served;
        skuTotals[i].demand += counts.demand; skuTotals[i].served += counts.served;
        if (!Number.isSafeInteger(skuTotals[i].demand)) return invalid();
        return counts.demand;
      });
      if (sumDemand !== demand || sumServed !== served || sumCost !== cost || sumSpend !== spend) return invalid();
      matched.push(demands);
      return {seed,cost,spend,remaining,fill:rate(served,demand)};
    });
    if (referenceDemand && matched.some((row,i)=>row.some((n,j)=>n!==referenceDemand![i][j]))) return invalid();
    referenceDemand ??= matched;
    const demand = skuTotals.reduce((sum,sku)=>sum+sku.demand,0);
    const served = skuTotals.reduce((sum,sku)=>sum+sku.served,0);
    if (!Number.isSafeInteger(demand)) return invalid();
    // Divide before summation to avoid overflowing safe integer totals for high-cost cases.
    const average = (field:"cost"|"spend") => episodes.reduce((sum,row)=>sum+row[field]/seeds.length,0);
    const meanSpend = average("spend");
    const policy:BudgetPolicy = {
      name, meanCost:average("cost"), meanSpend, fill:rate(served,demand),
      budgetUsed:episodeBudget ? Math.min(1,meanSpend/episodeBudget) : null,
      delta:reference ? episodes.reduce((sum,row,i)=>sum+(row.cost-reference!.episodes[i].cost)/seeds.length,0) : 0,
      skus:skuTotals.map(sku=>({...sku,fill:rate(sku.served,sku.demand)})), episodes,
    };
    reference ??= policy;
    return policy;
  });
  return {source:training?"training":"baseline", algorithm:typeof algorithm==="string"?algorithm:undefined,
    agentSeed,dailyBudget,episodeBudget,seeds,policies};
}
