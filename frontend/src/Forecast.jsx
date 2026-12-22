import React from "react";
import { dateFormat, longDate, numberFormat } from "./format.js";

const fallbackReasons = {
  not_enough_nights: "At least 3 of the last 7 nights are needed.",
  invalid_model: "The model file failed its checks, so the 7-day average is shown.",
  outside_training_range: "Your HRV is outside the range the model learned from, so the 7-day average is shown.",
  invalid_prediction: "The model gave an unusable value, so the 7-day average is shown.",
  recent_error: "The model has been less accurate than the 7-day average recently, so the average is shown.",
};
const monitoringWarnings = {
  missing_nights: "many recent nights are missing",
  level_shift: "HRV has moved away from its earlier level",
  recent_error: "recent errors are higher than the 7-day average",
  narrow_range: "too many nights fall outside the range",
};

export function Forecast({ forecast }) {
  const milliseconds = (value) => `${Math.round(value)} ms`;
  const isModel = forecast.method === "model";
  const errors = forecast.monitoring?.errors;
  const warnings = forecast.monitoring?.warnings ?? [];
  const lastNight = new Date(`${forecast.target_date}T00:00:00Z`);
  lastNight.setUTCDate(lastNight.getUTCDate() - 1);
  return (
    <section className="forecast" aria-labelledby="forecast-title">
      <div>
        <span className="eyebrow">{isModel ? "Model forecast" : "7-day average"}</span>
        <h2 id="forecast-title">{isModel ? "HRV for the next night" : "Recent HRV"}</h2>
        <p className="forecast-value">{forecast.value === null ? "—" : milliseconds(forecast.value)}</p>
        {isModel && <p>Likely between {milliseconds(forecast.low)} and {milliseconds(forecast.high)}</p>}
      </div>
      <div className="forecast-notes">
        <p>Uses nights up to {dateFormat(longDate, lastNight.toISOString().slice(0, 10))} · {forecast.nights} of the last 7 available.</p>
        {forecast.reason && <p>{fallbackReasons[forecast.reason]}</p>}
        {isModel && <p>The range is built to contain about 8 in 10 nights. It does not foresee unusually bad nights and is not medical advice.</p>}
        {errors && <p>Last {errors.nights} forecasts: average error {numberFormat.format(errors.model_mae)} ms,
          against {numberFormat.format(errors.baseline_mae)} ms for the 7-day average.</p>}
        {!!warnings.length && <p role="status">Check: {warnings.map((key) => monitoringWarnings[key]).join("; ")}.</p>}
      </div>
    </section>
  );
}
