import React from "react";
import { signed, weekLabel } from "./format.js";

export function AllValues({ weeks, metrics, selection, onSelect }) {
  return (
    <section className="card table-card" aria-labelledby="values-title">
      <div className="card-heading"><h2 id="values-title">All weekly values</h2>
        <p>The numbers behind the trends. Changes are against the median of the four weeks before.</p></div>
      <div className="table-scroll">
        <table className="values-table">
          <thead><tr><th scope="col">Week</th>{metrics.map(({ key, label }) => <th key={key} scope="col">{label}</th>)}</tr></thead>
          <tbody>{weeks.map((week) => (
            <tr key={week.start} className={selection === week.start ? "is-selected" : undefined}>
              <th scope="row"><button type="button" className="open-week" aria-current={selection === week.start ? "true" : undefined}
                aria-label={`Open ${weekLabel(week)}`} onClick={() => onSelect(week.start)}>{weekLabel(week)}</button></th>
              {metrics.map(({ key, format, unit }) => {
                const { value, delta } = week.metrics[key];
                return <td key={key}><strong>{value === null ? "—" : format(value)}</strong>
                  <span>{delta === null ? "no comparison" : signed(delta, unit)}</span></td>;
              })}
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}
