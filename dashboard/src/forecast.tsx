import {useRef, useState} from "react";
import type {FormEvent} from "react";
import {api} from "./api";
import type {ForecastModel, ForecastReport, ForecastRequest} from "./api";

const labels: Record<ForecastModel, string> = {
  historical_mean: "Historical mean", trailing_mean: "Moving average",
  exponential_smoothing: "Exponential smoothing", seasonal_naive: "Seasonal naive",
};
const models = Object.keys(labels) as ForecastModel[];
const example = ["date,warehouse_id,sku_id,demand_units", ...[
  {warehouse: "North", pattern: [10, 12, 13, 14, 16, 22, 8]},
  {warehouse: "South", pattern: [5, 5, 6, 6, 7, 8, 2]},
].flatMap(({warehouse, pattern}) => Array.from({length:28}, (_, i) =>
  `2026-01-${String(i+1).padStart(2,"0")},${warehouse},Widget-A,${pattern[i%7]}`))].join("\n") + "\n";
const initial: ForecastRequest = {csv_text: example, horizon:7, window:7, period:7, alpha:0.3};
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits:2});
const format = (value: number) => number.format(value);
const percent = (value: number | null) => value === null ? "—" : format(value*100) + "%";

export function ForecastWorkspace({online, connecting, reconnect, onBusy}: {
  online:boolean; connecting:boolean; reconnect:()=>void; onBusy:(busy:boolean)=>void;
}) {
  const [settings, setSettings] = useState(initial);
  const [report, setReport] = useState<ForecastReport | null>(null);
  const [submitted, setSubmitted] = useState<ForecastRequest | null>(null);
  const [seriesIndex, setSeriesIndex] = useState(0);
  const [model, setModel] = useState<ForecastModel>("seasonal_naive");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const changed = submitted !== null && Object.keys(settings).some(key =>
    settings[key as keyof ForecastRequest] !== submitted[key as keyof ForecastRequest]);
  const bytes = new TextEncoder().encode(settings.csv_text).length;
  const oversized = bytes > 10000 || new TextEncoder().encode(JSON.stringify(settings)).length > 16384;
  const selected = report?.series[seriesIndex];
  const evaluated = selected?.status === "evaluated" ? selected : null;
  const prediction = evaluated?.models[model];
  const scale = Math.max(1, ...(evaluated?.holdout_actual_units ?? []),
    ...(prediction?.holdout_prediction_units ?? []), ...(prediction?.future_prediction_units ?? []));

  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!online || locked.current || oversized) return;
    locked.current = true; setBusy(true); onBusy(true); setError("");
    try {
      const result = await api.forecastDemand(settings);
      setReport(result.report); setSubmitted(settings);
      const first = result.report.series.findIndex(item => item.status === "evaluated");
      setSeriesIndex(Math.max(0, first));
    } catch (e) { setError(e instanceof Error ? e.message : "Forecast comparison failed."); }
    finally { locked.current = false; setBusy(false); onBusy(false); }
  }
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)], {type:"application/json"}));
    const link = document.createElement("a"); link.href = url; link.download = "demand-forecast.json";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function bar(value:number, kind:string) {
    return <div className="forecast-bar"><span>{format(value)}</span><div className="bar-track" aria-hidden="true">
      <div className={"bar-fill " + kind} style={{width:100*value/scale + "%"}}/></div></div>;
  }
  return <div className="workspace forecast-workspace">
    <aside className="sidebar"><form onSubmit={submit}>
      <fieldset disabled={!online || connecting || busy}>
        <h2>Demand history</h2>
        <div className="forecast-input">
          <div className="section-title"><strong>Daily CSV</strong><button type="button" className="text-button"
            onClick={() => {setError(""); setSettings({...initial});}}>Load example</button></div>
          <label>Daily demand CSV<textarea required rows={14} maxLength={10000} spellCheck={false}
            value={settings.csv_text} onChange={e => {setError(""); setSettings(s => ({...s,csv_text:e.target.value}));}}/></label>
          <p className={oversized ? "small risk-text" : "small muted"}>{bytes.toLocaleString("en-US")} / 10,000 UTF-8 bytes.
            {oversized && " Input or encoded request is too large."}</p>
          <p className="small muted">One observed day per warehouse/SKU. Paste CSV; use explicit zero only for known zero demand.</p>
        </div>
        {([["horizon","Forecast horizon (days)",90],["window","Moving average window (days)",365],
          ["period","Seasonal period (days)",365]] as const).map(([key,title,max]) =>
          <label key={key}>{title}<input type="number" min={1} max={max} step={1} required
            value={Number.isNaN(settings[key]) ? "" : settings[key]}
            onChange={e => {setError(""); setSettings(s => ({...s,[key]:e.target.valueAsNumber}));}}/></label>)}
        <label>Smoothing alpha<input type="number" min={0} max={1} step="any" required
          value={Number.isNaN(settings.alpha) ? "" : settings.alpha}
          onChange={e => {setError(""); setSettings(s => ({...s,alpha:e.target.valueAsNumber}));}}/></label>
        <button type="submit" className="primary" disabled={oversized || !(settings.alpha > 0)}>{busy ? "Evaluating…" : "Compare forecasts"}</button>
      </fieldset>
    </form>{!online && <button className="secondary" disabled={connecting} onClick={reconnect}>Reconnect</button>}
    <p className="small muted">Trusted local API only. Do not paste confidential data into a shared or hosted instance.</p></aside>
    <main>
      <div className="page-heading"><div><h1>Demand forecasting</h1>
        <p className="muted">Compare four baseline models against chronological holdout demand.</p></div>
        <button className="secondary" disabled={!report} onClick={download}>Export forecast JSON</button></div>
      {error && <div className="notice" role="alert">{error}{report && " Previous report is still displayed."}</div>}
      {!error && changed && <p role="status" className="notice">Settings changed. Previous report is still displayed.</p>}
      {!report ? <section className="empty panel"><h2>No forecast report</h2><p>Run the synthetic example or paste a bounded daily demand CSV.</p></section> : <>
        <div className="kpis">
          <section className="kpi panel"><span>Evaluated series</span><strong>{report.evaluated_series_count} / {report.series_count}</strong><small>Warehouse/SKU pairs</small></section>
          <section className="kpi panel"><span>Insufficient history</span><strong>{report.insufficient_history_count}</strong><small>Reported, not scored</small></section>
          <section className="kpi panel"><span>Holdout horizon</span><strong>{report.horizon_days} days</strong><small>Fixed forecast origin</small></section>
        </div>
        <section className="panel chart forecast-selection"><label>Warehouse / SKU<select value={seriesIndex} onChange={e => setSeriesIndex(Number(e.target.value))}>
          {report.series.map((item,i) => <option key={item.warehouse_id + "/" + item.sku_id} value={i}>{item.warehouse_id} / {item.sku_id}</option>)}
        </select></label><p className="small muted">{selected?.observations} observations · {selected?.first_date} to {selected?.last_date}</p>
        {selected?.status === "insufficient_history" && <p role="status">Insufficient history: requires at least {selected.required_observations} observations.</p>}</section>
        {evaluated && prediction && <>
          <section className="panel table-panel"><div className="panel-heading"><h2>Holdout accuracy</h2></div>
            <div className="table-scroll"><table><thead><tr><th>Model</th><th>MAE (units)</th><th>RMSE (units)</th><th>WAPE</th><th>Bias (units)</th></tr></thead>
              <tbody>{models.map(name => {const m=evaluated.models[name].holdout_metrics; return <tr key={name}>
                <th scope="row">{labels[name]}</th><td>{format(m.mae)}</td><td>{format(m.rmse)}</td><td>{percent(m.wape)}</td><td>{format(m.mean_error)}</td></tr>;})}</tbody></table></div>
            <p className="small muted forecast-caption">Training ends {evaluated.training_end}. WAPE unavailable if total actual demand is zero. Positive bias means overforecast.</p>
          </section>
          <section className="panel chart"><h2>Daily demand and forecasts</h2><label>Forecast model<select value={model} onChange={e => setModel(e.target.value as ForecastModel)}>
            {models.map(name => <option key={name} value={name}>{labels[name]}</option>)}
          </select></label><p className="small muted">Shared scale in demand units; future estimates are unscored. No uncertainty interval.</p>
            <div className="table-scroll"><table className="forecast-daily"><thead><tr><th>Date</th><th>Actual units</th><th>Predicted units</th></tr></thead>
              <tbody>{evaluated.holdout_dates.map((day,i) => <tr key={day}><th scope="row">{day}</th><td>{bar(evaluated.holdout_actual_units[i],"neutral")}</td><td>{bar(prediction.holdout_prediction_units[i],"accent")}</td></tr>)}
                <tr><th colSpan={3}>Future predictions (refit on all observations)</th></tr>
                {evaluated.future_dates.map((day,i) => <tr key={day}><th scope="row">{day}</th><td>—</td><td>{bar(prediction.future_prediction_units[i],"blue")}</td></tr>)}</tbody></table></div>
          </section>
        </>}
        <p className="small muted">Research preview. No automatic model selection, operational guarantees or purchase recommendations. Reports are not saved to experiment history.</p>
      </>}
    </main>
  </div>;
}
