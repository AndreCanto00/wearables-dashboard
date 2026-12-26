import React from "react";
import { Chart, Legend } from "./Chart.jsx";
import { dateFormat, longDate, numberFormat, shortDate, shortDay } from "./format.js";

const fallbackReasons = {
  not_enough_nights: "At least 3 of the last 7 nights are needed.",
  invalid_model: "The model file failed its checks, so the 7-day average is shown.",
  outside_training_range: "Your HRV is outside the range the model learned from, so the 7-day average is shown.",
  invalid_prediction: "The model gave an unusable value, so the 7-day average is shown.",
  recent_error: "The model has been less accurate than the 7-day average recently, so the average is shown.",
};
// Short reasons for past nights, where the 7-day average took the place of the model.
const pastReasons = {
  not_enough_nights: "too few recent nights",
  invalid_model: "the model file failed its checks",
  outside_training_range: "recent HRV was outside the range the model learned from",
  invalid_prediction: "the model gave an unusable value",
  recent_error: "the model had been less accurate than the average",
};
const monitoringWarnings = {
  missing_nights: "many recent nights are missing",
  level_shift: "HRV has moved away from its earlier level",
  recent_error: "recent errors are higher than the 7-day average",
  narrow_range: "too many nights fall outside the range",
};

const milliseconds = (value) => `${Math.round(value)} ms`;
const exact = (value) => `${numberFormat.format(value)} ms`;

/** Past nights against what was forecast, followed by the next night. */
function ForecastChart({ forecast, isModel }) {
  const nights = [...forecast.history, { date: forecast.target_date, actual: null, value: forecast.value, low: forecast.low, high: forecast.high,
    method: forecast.method, reason: forecast.reason }];
  const hasBand = nights.some(({ low }) => low != null);
  const averaged = nights.map(({ method }) => hasBand && method === "baseline");
  const pastReason = ({ reason }) => pastReasons[reason] ?? "the model was not used";
  const labels = nights.map(({ date }, index) => ({
    key: date, short: index === nights.length - 1 ? "Next" : dateFormat(shortDate, date),
    full: `${index === nights.length - 1 ? "Next night, waking " : ""}${dateFormat(shortDay, date)} ${dateFormat(longDate, date)}`,
    note: averaged[index] ? `No range: ${pastReason(nights[index])}.` : undefined,
  }));
  const series = [
    { name: "Measured", type: "line", color: "var(--measured)", format: exact, values: nights.map(({ actual }) => actual) },
    { name: isModel ? "Forecast" : "7-day average", type: "line", color: "var(--forecast)", format: milliseconds, dots: false, endLabel: true, optional: true,
      values: nights.map(({ value }) => value), names: averaged.map((average) => average ? "7-day average" : undefined) },
  ];
  return (
    <figure className="forecast-chart">
      <figcaption><h3>Last {forecast.history.length} nights{hasBand && " against their forecasts"}</h3>
        <Legend items={[...series.map(({ name, color }) => ({ name, color, kind: "line" })),
          ...(hasBand ? [{ name: "Likely range", color: "var(--forecast)", kind: "band" }] : [])]} /></figcaption>
      <Chart title="HRV, measured and forecast" labels={labels} height={250} series={series}
        band={hasBand ? { name: "Range", color: "var(--forecast)", format: milliseconds,
          low: nights.map(({ low }) => low), high: nights.map(({ high }) => high) } : undefined} />
      {averaged.includes(true) && <p className="chart-gaps">Gaps in the range: on those nights the model was not used, so the line shows the 7-day average, which has no range.</p>}
      <details className="chart-data"><summary>Show the numbers</summary>
        <div className="table-scroll"><table>
          <thead><tr><th scope="col">Waking day</th><th scope="col">Measured</th><th scope="col">{series[1].name}</th><th scope="col">Range</th></tr></thead>
          <tbody>{[...nights].reverse().map(({ date, actual, value, low, high, method, reason }) => (
            <tr key={date}><th scope="row">{dateFormat(longDate, date)}</th><td>{actual == null ? "—" : exact(actual)}</td>
              <td>{value == null ? "—" : exact(value)}</td><td>{low == null ? (hasBand && method === "baseline" ? `7-day average: ${pastReason({ reason })}` : "—") : `${milliseconds(low)} – ${milliseconds(high)}`}</td></tr>
          ))}</tbody>
        </table></div>
      </details>
    </figure>
  );
}

export function Forecast({ forecast }) {
  const isModel = forecast.method === "model";
  const isPrivate = import.meta.env.VITE_CLOUD === "1";
  const errors = forecast.monitoring?.errors;
  const warnings = forecast.monitoring?.warnings ?? [];
  const lastNight = new Date(`${forecast.target_date}T00:00:00Z`);
  lastNight.setUTCDate(lastNight.getUTCDate() - 1);
  const change = forecast.value != null && forecast.baseline != null ? forecast.value - forecast.baseline : null;
  return (
    <section className="forecast" aria-labelledby="forecast-title">
      <div className="forecast-main">
        <span className="badge">{isModel ? "Model forecast" : "7-day average"}</span>
        <h2 id="forecast-title">{isModel ? "HRV for the next night" : "Recent HRV"}</h2>
        <p className="forecast-value">{forecast.value === null ? "—" : milliseconds(forecast.value)}</p>
        {isModel && <p className="forecast-range">Likely between {milliseconds(forecast.low)} and {milliseconds(forecast.high)}</p>}
        {isModel && change !== null && <p className="forecast-context">{Math.abs(change) < 1 ? "In line with" : `${Math.round(Math.abs(change))} ms ${change > 0 ? "above" : "below"}`} your last 7 days</p>}
        {forecast.reason && <p className="forecast-context">{fallbackReasons[forecast.reason]}</p>}
        {errors && (
          <dl className="forecast-scores">
            <div><dt>Average error, {errors.nights} nights</dt><dd>{numberFormat.format(errors.model_mae)} ms</dd></div>
            <div><dt>7-day average error</dt><dd>{numberFormat.format(errors.baseline_mae)} ms</dd></div>
            {errors.interval_coverage != null && <div><dt>Nights inside range</dt><dd>{Math.round(errors.interval_coverage * 100)}%</dd></div>}
          </dl>
        )}
        {!!warnings.length && <p className="forecast-warning" role="status">Check: {warnings.map((key) => monitoringWarnings[key]).join("; ")}.</p>}
      </div>
      {!!forecast.history?.length && <ForecastChart forecast={forecast} isModel={isModel} />}
      <p className="forecast-notes">Uses nights up to {dateFormat(longDate, lastNight.toISOString().slice(0, 10))} · {forecast.nights} of the last 7 available.
        {isPrivate && isModel && " Past forecasts are recalculated: each one uses only the nights before it."}
        {isModel && (isPrivate ? ` The range follows your own errors over the last 8 weeks and aims to contain 8 in 10 nights.${errors?.interval_coverage != null ? ` It contained ${Math.round(errors.interval_coverage * 100)}% of the last ${errors.nights}.` : ""}`
          : forecast.range_nights == null ? " The range is built to contain about 8 in 10 nights."
            : ` The range ${forecast.range_nights ? `adapts to your own errors on ${forecast.range_nights} past nights` : "starts from other people's errors"} and aims to contain 8 in 10 nights.`)}
        {isModel && " It does not foresee unusually bad nights and is not medical advice."}</p>
    </section>
  );
}
