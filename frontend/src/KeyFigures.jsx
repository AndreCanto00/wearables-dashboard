import React from "react";
import { Sparkline } from "./Chart.jsx";
import { signed } from "./format.js";

/** Rank changes against the spread of recent weeks. Changes under 30% of it are not listed. */
export function largestChanges(week, metrics, history) {
  return metrics.flatMap((metric) => {
    const { value, delta } = week.metrics[metric.key];
    const others = history.filter(({ start }) => start !== week.start)
      .map((item) => item.metrics[metric.key]?.value).filter((item) => item != null);
    if (value === null || !delta || others.length < 4) return [];
    const [low, high] = [Math.min(...others), Math.max(...others)];
    const place = value < low ? "lowest" : value > high ? "highest" : null;
    // "Lowest of 12 weeks" is only true for a week inside those 12.
    const listed = history.some(({ start }) => start === week.start);
    return [{ metric, delta, size: Math.abs(delta) / (high - low || 1),
      note: place && listed ? `${place} of the last ${history.length} weeks` : null }];
  }).filter(({ size }) => size >= 0.3).sort((a, b) => b.size - a.size).slice(0, 3);
}

export function KeyFigures({ week, metrics, history }) {
  const changes = largestChanges(week, metrics, history);
  const compared = metrics.some(({ key }) => week.metrics[key].delta !== null);
  const upToWeek = [...history].reverse().filter(({ start }) => start <= week.start);
  return (
    <section aria-labelledby="figures-title">
      <h2 id="figures-title" className="visually-hidden">Key figures</h2>
      {compared && (
        <div className="changes">
          <strong>{changes.length ? "Largest changes" : "Close to usual"}</strong>
          {changes.length ? <ul>{changes.map(({ metric, delta, note }) => (
            <li key={metric.key}><b>{metric.label}</b> {signed(delta, metric.unit)}{note && <span> · {note}</span>}</li>
          ))}</ul> : <p>No metric moved much compared with its recent spread.</p>}
        </div>
      )}
      <div className="figures">
        {metrics.map((metric) => {
          const { value, delta, samples, baseline } = week.metrics[metric.key];
          return (
            <article className="figure-card" key={metric.key}>
              <h3><span className="swatch" style={{ background: metric.color }} />{metric.label}</h3>
              <p className="figure-value">{value === null ? "—" : metric.format(value)}</p>
              <p className="figure-delta">{delta === null ? "No comparison yet" : (
                <><strong>{delta === 0 ? "No change" : signed(delta, metric.unit)}</strong> vs {metric.format(baseline)}</>
              )}</p>
              <Sparkline values={upToWeek.map((item) => item.metrics[metric.key]?.value)} color={metric.color} />
              <p className="figure-samples">{samples} {samples === 1 ? metric.sample.slice(0, -1) : metric.sample}{metric.total ? "" : " · median"}</p>
            </article>
          );
        })}
      </div>
    </section>
  );
}
