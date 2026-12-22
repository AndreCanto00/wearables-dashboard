import React from "react";
import { Chart } from "./Chart.jsx";
import { dateFormat, shortDate, weekLabel } from "./format.js";

export function WeeklyTrends({ weeks, metrics, selection, onSelect }) {
  const history = [...weeks].reverse();
  const labels = history.map((week) => ({ key: week.start, short: dateFormat(shortDate, week.start), full: weekLabel(week) }));
  const selected = history.find(({ start }) => start === selection);
  return (
    <section className="card" aria-labelledby="trends-title">
      <div className="card-heading"><h2 id="trends-title">Trends over {weeks.length} {weeks.length === 1 ? "week" : "weeks"}</h2>
        <p>Complete weeks only. Columns are weekly totals, lines are weekly medians with an axis that does not start at zero. Select a week to open it.</p></div>
      <div className="panel-grid three">{metrics.map(({ key, label, format, tick, scale = 1, color, total, unit }) => {
        const baseline = selected?.metrics[key]?.baseline;
        return (
          <figure className="panel" key={key}>
            <figcaption><h3>{label}</h3><p>{total ? `Total ${unit} per week` : `Median per night`}
              {baseline != null && ` · dashed: usual ${format(baseline)}`}</p></figcaption>
            <Chart title={`${label} by week`} labels={labels} height={190} tick={tick} selectedKey={selected?.start} onSelect={onSelect}
              reference={baseline == null ? undefined : { label: "Usual", value: baseline * scale, text: format(baseline) }}
              series={[{ name: label, type: total ? "bar" : "line", color, format: (value) => format(value / scale),
                values: history.map((week) => week.metrics[key]?.value == null ? null : week.metrics[key].value * scale) }]} />
          </figure>
        );
      })}</div>
    </section>
  );
}
