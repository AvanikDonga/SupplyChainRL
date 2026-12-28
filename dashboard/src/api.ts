export type ProcurementSupplier = {
  supplier_id: string; capacity: number; unit_cost_cents: number;
  fixed_order_cost_cents: number; lead_time_days: number;
};
export type ProcurementRequest = {
  sku_id: string; required_units: number; deadline_days: number;
  shortage_cost_cents: number; suppliers: ProcurementSupplier[];
};
export type ProcurementReport = Omit<ProcurementRequest, "suppliers"> & {
  schema_version: number; kind: "single_sku_procurement_allocation";
  ordered_units: number; unmet_units: number; purchase_cost_cents: number;
  shortage_penalty_cents: number; optimized_cost_cents: number;
  no_purchase_penalty_cents: number; on_time_capacity_units: number;
  suppliers: (ProcurementSupplier & {eligible_by_deadline: boolean; ordered_units: number;
    variable_cost_cents: number; incurred_fixed_cost_cents: number; purchase_cost_cents: number})[];
};

export type ForecastRequest = {csv_text: string; horizon: number; window: number; period: number; alpha: number};
export type ForecastModel = "historical_mean" | "trailing_mean" | "exponential_smoothing" | "seasonal_naive";
export type ForecastMetrics = {mae: number; rmse: number; wape: number | null; mean_error: number};
type ForecastSeriesBase = {warehouse_id: string; sku_id: string; observations: number; first_date: string; last_date: string};
export type ForecastSeries = ForecastSeriesBase & (
  {status: "insufficient_history"; required_observations: number} |
  {status: "evaluated"; training_observations: number; training_end: string; holdout_dates: string[];
    holdout_actual_units: number[]; future_dates: string[];
    models: Record<ForecastModel, {holdout_prediction_units: number[]; holdout_metrics: ForecastMetrics; future_prediction_units: number[]}>}
);
export type ForecastReport = {schema_version: number; kind: "daily_demand_forecast_comparison";
  horizon_days: number; trailing_window_days: number; seasonal_period_days: number; smoothing_alpha: number;
  series_count: number; evaluated_series_count: number; insufficient_history_count: number; series: ForecastSeries[]};

export type ReplenishmentConfig = Omit<ProcurementRequest, "required_units"> & {
  warehouse_id: string; model: ForecastModel; horizon: number; window: number;
  period: number; alpha: number; on_hand_units: number; confirmed_inbound_units: number; buffer_units: number;
};
export type ReplenishmentReport = {
  schema_version: number; kind: "forecast_replenishment_procurement"; warehouse_id: string; sku_id: string;
  forecast: {model: ForecastModel; origin_date: string; horizon_days: number; window: number;
    period: number; alpha: number; training_end: string; holdout_metrics: ForecastMetrics;
    future_dates: string[]; future_prediction_units: number[]; point_forecast_total_units: number};
  replenishment: {rounded_forecast_units: number; buffer_units: number; target_units: number;
    on_hand_units: number; confirmed_inbound_units: number; available_units: number; net_requirement_units: number;
    target_shortfall_after_orders_units: number};
  procurement: ProcurementReport;
};
export type InventoryConfig = {
  horizon: number; initial_stock: number; max_order: number; max_demand: number;
  lead_time: number; supplier_fill_prob: number; holding: number; shortage: number;
  unit_order: number; fixed_order: number;
};
export type OptimizationRequest = {
  targets: number[]; config: InventoryConfig; episodes: number;
  tuning_seed: number; test_seed: number; service_target: number;
};
export type OptimizationCandidate = {
  target_units: number; meets_aggregate_fill_target: boolean;
  metrics: {
    mean_cost_cents: number; p95_cost_cents: number; worst_5pct_mean_cost_cents: number;
    aggregate_fill_rate: number | null; service_failure_probability: number | null;
    total_lost_units: number; service_eligible_episodes: number;
  };
};
export type OptimizationReport = {
  scope: string; config: InventoryConfig; service_target: number;
  episodes_per_evaluation: number; tuning_seed_start: number; test_seed_start: number;
  selection_rule: string; candidates: OptimizationCandidate[];
  pareto_frontier_tuning: OptimizationCandidate[];
  selected_tuning: OptimizationCandidate | null; held_out: OptimizationCandidate | null;
};

export type PortfolioSKU = {
  sku_id: string; targets: number[]; service_target: number; space_per_unit: number;
  config: Partial<InventoryConfig>;
};
export type PortfolioRequest = {
  skus: PortfolioSKU[]; capacity: number; episodes: number;
  tuning_seed: number; test_seed: number;
};
export type PortfolioCandidate = {
  target_units: number; planning_capacity: number; total_cost_cents: number;
  meets_service_target: boolean; metrics: OptimizationCandidate["metrics"];
};
export type PortfolioReport = {
  scope: string; schema_version: number; status: "feasible" | "infeasible";
  planning_capacity: number; episodes_per_evaluation: number; selection_rule: string;
  skus: (Omit<PortfolioSKU, "targets"> & {
    config: InventoryConfig; tuning_seed_start: number; test_seed_start: number;
    candidates: PortfolioCandidate[];
  })[];
  allocation: {
    planning_capacity_used: number; planning_capacity_remaining: number;
    tuning_mean_total_cost_cents: number; held_out_mean_total_cost_cents: number;
    all_held_out_service_targets_met: boolean;
    items: {sku_id: string; selected_tuning: PortfolioCandidate; held_out: PortfolioCandidate}[];
  } | null;
};

export type NetworkRequest = Omit<PortfolioRequest, "skus"> & {
  warehouses: {warehouse_id: string; capacity: number; skus: PortfolioSKU[]}[];
};
type WarehouseAllocation = NonNullable<PortfolioReport["allocation"]> & {
  warehouse_id: string; planning_capacity: number;
};
export type NetworkReport = Omit<PortfolioReport, "skus" | "allocation"> & {
  warehouses: {warehouse_id: string; planning_capacity: number; skus: PortfolioReport["skus"]}[];
  allocation: (Omit<NonNullable<PortfolioReport["allocation"]>, "items"> & {
    warehouses: WarehouseAllocation[];
  }) | null;
};

export type TransferRequest = {
  sites: {warehouse_id: string; stock: number; target: number; shortage_cost_cents: number}[];
  lanes: {origin: string; destination: string; capacity: number; unit_cost_cents: number}[];
};
export type TransferReport = {
  schema_version: number; scope: string;
  sites: {warehouse_id: string; target: number; stock_before: number; stock_after: number;
    unmet_target_before: number; unmet_target_after: number}[];
  transfers: {origin: string; destination: string; units: number; cost_cents: number}[];
  total_units_transferred: number; baseline_shortage_cost_cents: number;
  remaining_shortage_cost_cents: number; shipping_cost_cents: number;
  optimized_cost_cents: number; modeled_savings_cents: number;
};

export type EchelonRequest = {
  depot: {initial_stock: number; lead_time: number; max_order: number; holding_cents: number;
    purchase_cents: number; shipment_cents: number};
  retailers: {retailer_id: string; initial_stock: number; target: number; max_demand: number;
    lead_time: number; holding_cents: number; shortage_cents: number; service_target: number}[];
  targets: number[]; horizon: number; episodes: number; tuning_seed: number; test_seed: number;
};
export type EchelonCandidate = {
  depot_target: number; total_cost_cents: number; mean_cost_cents: number;
  mean_holding_cost_cents: number; mean_shortage_cost_cents: number; mean_purchased_units: number;
  mean_dispatched_units: number; all_service_targets_met: boolean;
  retailers: {retailer_id: string; demand: number; served: number; aggregate_fill_rate: number | null;
    service_target: number; meets_service_target: boolean}[];
};
export type EchelonReport = {
  schema_version: number; scope: string; status: "feasible" | "infeasible";
  horizon: number; episodes_per_evaluation: number; tuning_seed: number; test_seed: number;
  depot: EchelonRequest["depot"]; retailers: EchelonRequest["retailers"];
  candidates: EchelonCandidate[]; selected_tuning: EchelonCandidate | null; held_out: EchelonCandidate | null;
};

export type DisruptionRequest = Pick<EchelonRequest, "depot" | "retailers" | "horizon" | "episodes"> & {
  target: number; outage_start: number; outage_duration: number; outage_cap: number; seed: number;
};
export type DisruptionService = {demand: number; served: number; fill_rate: number | null};
export type DisruptionScenario = {
  mean_cost_cents: number; mean_lost_units: number; fill_rate: number | null;
  retailers: (DisruptionService & {retailer_id:string; service_target:number; meets_service_target:boolean})[];
  periods: (DisruptionService & {period:number; mean_purchased:number; mean_received:number; mean_dispatched:number})[];
  phases: Record<"before" | "event" | "after", DisruptionService | null>;
};
export type DisruptionReport = Pick<DisruptionRequest, "depot" | "retailers" | "horizon" | "episodes" | "seed"> & {
  schema_version:number; scope:string; depot_target:number;
  outage:{start:number; duration:number; end:number; purchase_cap:number};
  normal:DisruptionScenario; disrupted:DisruptionScenario;
  paired:{mean_cost_delta_cents:number; mean_lost_units_delta:number;
    fraction_more_expensive:number; fraction_more_lost_units:number};
};

export type RecoveryRequest = Omit<DisruptionRequest,"seed"> & {
  boosts:number[]; recovery_periods:number[]; tuning_seed:number; test_seed:number;
};
export type RecoveryCandidate = {
  boost_units:number; recovery_periods:number; total_cost_cents:number; mean_cost_cents:number;
  mean_lost_units:number; fill_rate:number|null; after_event_fill_rate:number|null;
  retailers:DisruptionScenario["retailers"]; all_service_targets_met:boolean;
};
export type RecoveryReport = Pick<RecoveryRequest,"depot"|"retailers"|"horizon"|"episodes"|"tuning_seed"|"test_seed"> & {
  schema_version:number; scope:string; base_target:number; outage:DisruptionReport["outage"];
  status:"feasible"|"infeasible"; candidates:RecoveryCandidate[]; selected_tuning:RecoveryCandidate|null;
  held_out:{baseline:RecoveryCandidate; selected:RecoveryCandidate; paired:{
    mean_cost_delta_cents:number; mean_lost_units_delta:number; fraction_cheaper:number;
    fraction_fewer_lost_units:number;
  }}|null;
};

export type RiskRequest = {
  episodes: number;
  seed: number;
  bootstrap_samples: number;
  service_target: number;
  backend: "python" | "rust";
  workers: number;
};
export type Health = { status: "ok"; storage: "sqlite"; native_backend: boolean };
export type RunSummary = {
  run_id: string; kind: "risk" | "training"; backend: string;
  algorithm: string | null; episode_count: number; imported_at: string;
};
export type Metric = {
  scenario: string; policy: string; mean_cost_cents: number;
  p95_cost_cents: number | null; worst_tail_cost_cents: number | null;
  unit_fill_rate: number | null; service_failure_probability: number | null;
  service_eligible_episodes: number | null; total_lost_units: number;
};
export type PairedCost = {
    mean_candidate_minus_reference_cents: number;
    bootstrap_95pct_interval_cents: [number, number];
    candidate_cheaper_fraction: number;
    matched_episodes: number;
};
export type Scenario = {
  config: { supplier_fill_prob: number; max_demand: number; lead_time: number; initial_stock?: number };
  buffered_vs_nominal: PairedCost;
  learned_vs_nominal?: Record<string, PairedCost>;
};
export type Report = {
  scope?: string; scenarios?: Record<string, Scenario>; service_target?: number;
  episodes_per_scenario_policy?: number; seed_start?: number; bootstrap_samples?: number;
  backend?: string; workers?: number; algorithm?: string; train_seed?: number;
  actual_timesteps?: number; eval_seeds?: number[];
  [key: string]: unknown;
};
export type Run = { run_id: string; report: Report };
export type Selected = Run & { metrics: Metric[] };

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api/v1" + path, options);
  if (!response.ok) {
    let message = "Request failed (" + response.status + ").";
    try {
      const body: { detail?: unknown } = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (response.status === 422) {
        message = path === "/demand-forecast"
          ? "Check the daily demand CSV and forecasting settings."
          : path === "/replenishment-plan"
          ? Array.isArray(body.detail) && body.detail.some((error: unknown) =>
            typeof error === "object" && error !== null && "type" in error && error.type === "json_invalid")
            ? "Invalid or ambiguous replenishment JSON."
            : "Check the demand history and replenishment configuration."
          : path === "/procurement-optimize"
          ? Array.isArray(body.detail) && body.detail.some((error: unknown) =>
            typeof error === "object" && error !== null && "type" in error && error.type === "json_invalid")
            ? "Invalid or ambiguous procurement JSON."
            : "Check the procurement configuration and supplier fields."
          : path === "/stock-transfers"
          ? "Check the stock transfer configuration: sites, lanes and their fields."
          : Array.isArray(body.detail) && body.detail.some((error: unknown) =>
          typeof error === "object" && error !== null && "type" in error &&
          error.type === "recovery_policy_grid_limit")
          ? "At most 99 uplift-duration combinations (100 policies including the baseline)."
          : "Check the simulation settings and try again.";
      }
    } catch { /* A proxy error may not contain JSON. */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}
export const api = {
  compareBudgetPolicies: (json: string) => request<{report: unknown}>("/budget-policy-comparison", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: json,
  }),
  health: () => request<Health>("/health"),
  forecastDemand: (parameters: ForecastRequest) => request<{report: ForecastReport}>("/demand-forecast", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(parameters),
  }),
  runs: () => request<RunSummary[]>("/runs?limit=100"),
  run: (id: string) => request<Run>("/runs/" + encodeURIComponent(id)),
  metrics: (id: string) => request<Metric[]>("/runs/" + encodeURIComponent(id) + "/metrics"),
  optimize: (parameters: OptimizationRequest) => request<{ report: OptimizationReport }>("/optimize", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parameters),
  }),
  optimizePortfolio: (parameters: PortfolioRequest) => request<{ report: PortfolioReport }>("/portfolio-optimize", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parameters),
  }),
  optimizeNetwork: (parameters: NetworkRequest) => request<{ report: NetworkReport }>("/network-optimize", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parameters),
  }),
  planReplenishment: (json: string) => request<{report: ReplenishmentReport}>("/replenishment-plan", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:json,
  }),
  optimizeProcurement: (json: string) => request<{report: ProcurementReport}>("/procurement-optimize", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:json,
  }),
  optimizeTransfers: (parameters: unknown) => request<{ report: TransferReport }>("/stock-transfers", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parameters),
  }),
  optimizeEchelon: (parameters: unknown) => request<{report: EchelonReport}>("/echelon-optimize", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(parameters),
  }),
  compareDisruption: (parameters: unknown) => request<{report: DisruptionReport}>("/echelon-disruption", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(parameters),
  }),
  optimizeRecovery: (parameters: unknown) => request<{report: RecoveryReport}>("/recovery-optimize", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(parameters),
  }),
  create: (parameters: RiskRequest) => request<Run>("/risk-runs", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parameters),
  }),
};
