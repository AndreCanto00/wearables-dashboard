import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { activityLabel, DeviceView } from "./DeviceView.jsx";
import { dateFormat, duration, numberFormat, longDate, shortDate, shortDay } from "./format.js";
import { request } from "./request.js";
import "./style.css";

function weekLabel(week) {
  return [dateFormat(shortDate, week.start), dateFormat(longDate, week.end)].join(" – ");
}

function signedDelta(delta, unit) {
  const sign = delta < 0 ? "−" : delta > 0 ? "+" : "";
  return `${sign}${numberFormat.format(Math.abs(delta))} ${unit}`;
}

const metricList = [
  { key: "gym_minutes", label: "Gym time", format: duration, deltaUnit: "min", sample: "sessions", tone: "gym" },
  { key: "sleep_minutes", label: "Sleep duration", format: duration, deltaUnit: "min", sample: "nights", tone: "sleep" },
  { key: "recovery", label: "Recovery", format: (value) => `${numberFormat.format(value)}%`, deltaUnit: "points", sample: "measurements", tone: "recovery" },
  { key: "hrv", label: "HRV", format: (value) => `${numberFormat.format(value)} ms`, deltaUnit: "ms", sample: "measurements", tone: "recovery" },
  { key: "resting_hr", label: "Resting HR", format: (value) => `${numberFormat.format(value)} bpm`, deltaUnit: "bpm", sample: "measurements", tone: "recovery" },
];
const runMetric = {
  key: "run_km", label: "Garmin running", format: (value) => `${numberFormat.format(value)} km`,
  deltaUnit: "km", sample: "runs", tone: "run",
};

const comparisonColumns = [
  { ...metricList[0], label: "Gym", format: (value) => `${numberFormat.format(value)} min` },
  { ...metricList[1], label: "Median sleep" },
  { ...metricList[2], label: "Median recovery" },
];

const trendColumns = [runMetric, ...metricList];

function TrendChart({ column, weeks, selection }) {
  const history = [...weeks].reverse();
  const values = history.map((week) => week.metrics[column.key]?.value ?? null);
  const present = values.filter((value) => value !== null);
  const floor = present.length
    ? Math.min(...present, ...(column.key === "run_km" || column.key === "gym_minutes" ? [0] : [])) : 0;
  const ceiling = present.length ? Math.max(...present) : 0;
  const span = Math.max(ceiling - floor, 1);
  const points = values.map((value, index) => value === null ? null : ({
    x: 16 + index * 268 / Math.max(history.length - 1, 1),
    y: 108 - (value - floor) / span * 80,
    value,
  }));
  const segments = [];
  for (const [index, point] of points.entries()) {
    if (point) {
      if (!segments.length || points[index - 1] === null) segments.push([]);
      segments[segments.length - 1].push(point);
    }
  }
  const description = history.map((week, index) =>
    `${week.start}: ${values[index] === null ? "no data" : column.format(values[index])}`,
  ).join("; ");

  return (
    <figure className="trend-card">
      <figcaption>{column.label}</figcaption>
      {present.length ? (
        <>
          <div className="trend-headline">{values.at(-1) === null ? "No data this week" : column.format(values.at(-1))}</div>
          <svg viewBox="0 0 300 130" role="img" aria-label={`${column.label}, weekly values: ${description}`}>
            <path d="M16 108H284" className="trend-axis" />
            {segments.map((segment, index) => segment.length > 1 && (
              <polyline key={index} points={segment.map(({ x, y }) => `${x},${y}`).join(" ")} className="trend-line" />
            ))}
            {points.map((point, index) => point && (
              <circle key={history[index].start} cx={point.x} cy={point.y}
                r={history[index].start === selection ? 5 : 3.5}
                className={history[index].start === selection ? "trend-dot selected" : "trend-dot"}>
                <title>{`${weekLabel(history[index])}: ${column.format(point.value)}`}</title>
              </circle>
            ))}
          </svg>
          <div className="trend-range"><span>{dateFormat(shortDate, history[0].start)}</span>
            <span>{dateFormat(shortDate, history.at(-1).start)}</span></div>
          <p className="trend-scale">Range: {column.format(floor)} to {column.format(ceiling)}</p>
        </>
      ) : <p className="trend-empty">No data in this period</p>}
    </figure>
  );
}

function WeeklyTrends({ weeks, selection }) {
  if (!weeks.length) return null;
  const columns = trendColumns.filter(({ key }) => weeks.some((week) => key in week.metrics));
  return (
    <section className="weekly-trends" aria-labelledby="trends-title">
      <div className="trends-heading"><span className="eyebrow">History / 02</span>
        <h2 id="trends-title">Weekly trends</h2>
        <p>Absolute weekly values across the last {weeks.length} complete weeks. Sleep, recovery, HRV and resting HR use the weekly median.</p>
      </div>
      <div className="trend-grid">{columns.map((column) => (
        <TrendChart key={column.key} column={column} weeks={weeks} selection={selection} />
      ))}</div>
    </section>
  );
}

function MetricChart({ column, weeks, selection, onSelect }) {
  const scale = Math.max(1, ...weeks.map((week) => Math.abs(week.metrics[column.key].delta ?? 0)));
  const limit = Math.ceil(scale);

  return (
    <figure className="metric-chart" aria-labelledby={`chart-${column.key}`}>
      <figcaption id={`chart-${column.key}`}>{column.label}</figcaption>
      <div className="chart-axis" aria-hidden="true">
        <span>−{numberFormat.format(limit)}</span><span>0</span><span>+{numberFormat.format(limit)}</span>
      </div>
      <ul className="chart-weeks">
        {weeks.map((week) => {
          const metric = week.metrics[column.key];
          const delta = metric.delta;
          const difference = delta === null ? "Comparison unavailable" : signedDelta(delta, column.deltaUnit);
          const value = metric.value === null ? "No data" : column.format(metric.value);
          const selected = selection === week.start;
          return (
            <li key={week.start}>
              <button type="button" className={`chart-week ${selected ? "is-selected" : ""}`}
                aria-controls="week-detail" aria-current={selected ? "true" : undefined}
                aria-label={`Open ${weekLabel(week)}, ${column.label}, ${value}, ${difference}`}
                title={`${weekLabel(week)} · ${value} · ${difference}`}
                onClick={() => onSelect(week.start)}>
                <span className="chart-week-date">{dateFormat(shortDate, week.start)}</span>
                <span className="chart-track" aria-hidden="true">
                  {delta === 0 && <span className="chart-zero" />}
                  {delta !== null && delta !== 0 && (
                    <span className={`chart-bar ${delta < 0 ? "below" : "above"}`}
                      style={{ width: `${Math.abs(delta) / limit * 50}%` }} />
                  )}
                </span>
                <span className="chart-delta">{delta === null ? "—" : difference}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </figure>
  );
}

function WeekComparison({ weeks, selection, onSelect }) {
  const [view, setView] = useState("table");
  const columns = weeks[0].metrics.run_km ? [runMetric, ...comparisonColumns] : comparisonColumns;

  return (
    <section className="week-comparison" aria-labelledby="comparison-title">
      <div className="comparison-heading">
        <div>
          <span className="eyebrow">History / 04</span>
          <h2 id="comparison-title">Weekly comparison</h2>
          <p>{weeks.length === 1 ? "Latest complete week" : `Last ${weeks.length} complete weeks`}. Changes are measured against the median of the previous four weeks.</p>
        </div>
        <div className="comparison-controls" role="group" aria-label="Comparison view">
          <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>Table</button>
          <button type="button" aria-pressed={view === "charts"} onClick={() => setView("charts")}>Charts</button>
        </div>
      </div>
      {view === "charts" ? (
        <div className="comparison-charts">
          {columns.map((column) => <MetricChart key={column.key} column={column} weeks={weeks}
            selection={selection} onSelect={onSelect} />)}
        </div>
      ) : <ComparisonTable weeks={weeks} columns={columns} selection={selection} onSelect={onSelect} />}
    </section>
  );
}

function ComparisonTable({ weeks, columns, selection, onSelect }) {
  return (
    <table>
      <thead>
        <tr>
          <th scope="col">Week</th>
          {columns.map(({ key, label }) => <th key={key} scope="col">{label}</th>)}
        </tr>
      </thead>
      <tbody>
        {weeks.map((week) => (
          <tr key={week.start} className={selection === week.start ? "is-selected" : undefined}
            onClick={() => onSelect(week.start)}>
            <th scope="row">
              <button type="button" className="open-week" aria-controls="week-detail"
                aria-current={selection === week.start ? "true" : undefined}
                aria-label={`Open ${weekLabel(week)}`}
                onClick={(event) => {
                  event.stopPropagation();
                  onSelect(week.start);
                }}>
                {weekLabel(week)} <span aria-hidden="true">›</span>
              </button>
            </th>
            {columns.map(({ key, label, format, deltaUnit }) => {
              const metric = week.metrics[key];
              return (
                <td key={key} data-label={label}>
                  <strong>{metric.value === null ? "—" : format(metric.value)}</strong>
                  <span className="comparison-delta">
                    {metric.delta === null ? "Comparison unavailable" : signedDelta(metric.delta, deltaUnit)}
                  </span>
                  {key === "sleep_minutes" && <span className="comparison-samples">{metric.samples} nights</span>}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MetricCard({ definition, metric }) {
  return (
    <article className={`metric-card ${definition.tone}`}>
      <h3>{definition.label}</h3>
      <p className="metric-value">{metric.value === null ? "—" : definition.format(metric.value)}</p>
      <p className="metric-samples">{metric.samples} {definition.sample}</p>
      <p className="metric-reference">
        {metric.baseline === null ? "Not enough history" : (
          <>Baseline {definition.format(metric.baseline)} · {metric.baseline_weeks} weeks</>
        )}
      </p>
      {metric.delta !== null && <span className="delta">{signedDelta(metric.delta, definition.deltaUnit)}</span>}
    </article>
  );
}

function Workout({ workout, note }) {
  const name = activityLabel(workout.activity);
  return (
    <details className="workout">
      <summary>
        <span>{name}</span>
        <strong>{duration(workout.duration)}</strong>
      </summary>
      <div className="workout-detail">
        <p>At {workout.starts_at.slice(11, 16)}
          {workout.strain === null ? "" : ` · Strain ${numberFormat.format(workout.strain)}`}
        </p>
        {note && <p>{note}</p>}
        {workout.following_sleep && (
          <p>Following sleep · {dateFormat(shortDate, workout.following_sleep.day)}
            {workout.following_sleep.asleep_minutes === null ? "" : ` · ${duration(workout.following_sleep.asleep_minutes)}`}
          </p>
        )}
      </div>
    </details>
  );
}

function Run({ run }) {
  const kilometer = run.distance_meters === null ? null : run.distance_meters / 1000;
  const pace = kilometer > 0 && run.duration_seconds > 0 ? Math.round(run.duration_seconds / kilometer) : null;
  const paceLabel = pace === null ? null : `${Math.floor(pace / 60)}:${String(pace % 60).padStart(2, "0")} /km`;
  const name = {
    treadmill_running: "Treadmill",
    trail_running: "Trail run",
    track_running: "Track run",
  }[run.activity_type] ?? "Run";
  return (
    <details className="workout run-detail">
      <summary>
        <span>{name}</span><strong>{kilometer === null ? "—" : runMetric.format(kilometer)}</strong>
      </summary>
      <p className="workout-detail">
        {[
          `At ${run.starts_at.slice(11, 16)}`,
          run.duration_seconds === null ? null : duration(run.duration_seconds / 60),
          paceLabel,
          run.average_hr === null ? null : `${numberFormat.format(run.average_hr)} avg bpm`,
        ].filter(Boolean).join(" · ")}
      </p>
    </details>
  );
}

function SleepCell({ nights }) {
  if (!nights.length) return <span className="empty-cell">—</span>;
  return nights.map((night) => (
    <div key={night.starts_at}>
      <strong>{night.asleep_minutes === null ? "—" : duration(night.asleep_minutes)}</strong>
      <span className="time-range">{night.starts_at.slice(11, 16)}–{night.ends_at.slice(11, 16)}</span>
    </div>
  ));
}

function RecoveryCell({ nights }) {
  return nights.length ? nights.map((night) => (
    <div className="day-recovery" key={night.starts_at}>
      <strong>{night.recovery === null ? "—" : `${numberFormat.format(night.recovery)}%`}</strong>
      {night.hrv !== null && <span>{numberFormat.format(night.hrv)} ms HRV</span>}
    </div>
  )) : <span className="empty-cell">—</span>;
}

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

function Forecast({ forecast }) {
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

function Timeline({ days, showRuns }) {
  return (
    <section className="timeline" aria-labelledby="timeline-title">
      <div className="timeline-heading">
        <div><span className="eyebrow">Activity / 03</span><h2 id="timeline-title">Day by day</h2></div>
        <p>WHOOP runs appear only on days without a Garmin run. Sleep is shown on the day you wake up.</p>
      </div>
      <table className={showRuns ? "with-runs" : undefined}>
        <thead><tr><th>Day</th>{showRuns && <th>Garmin run</th>}<th>WHOOP activities</th><th>Sleep</th><th>Recovery</th></tr></thead>
        <tbody>
          {days.map((day) => (
            <tr key={day.date}>
              <th scope="row">
                <span className="weekday">{dateFormat(shortDay, day.date)}</span>
                <span className="calendar-date">{dateFormat(shortDate, day.date)}</span>
              </th>
              {showRuns && <td data-label="Run">
                {day.runs.length ? day.runs.map((run) => <Run key={run.activity_id} run={run} />)
                  : <span className="empty-cell">—</span>}
              </td>}
              <td data-label="WHOOP activities">
                {day.workouts.map((workout, index) => (
                  <Workout key={`${workout.starts_at}-${index}`} workout={workout} />
                ))}
                {day.whoop_runs.map((run, index) => (
                  <Workout key={`run-${run.starts_at}-${index}`} workout={run}
                    note="Recorded by WHOOP only. Not included in Garmin distance." />
                ))}
                {!day.workouts.length && !day.whoop_runs.length && <span className="empty-cell">—</span>}
              </td>
              <td data-label="Sleep"><SleepCell nights={day.nights} /></td>
              <td data-label="Recovery"><RecoveryCell nights={day.nights} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function WeekView() {
  const [choices, setChoices] = useState(null);
  const [comparison, setComparison] = useState([]);
  const [selection, setSelection] = useState("");
  const [week, setWeek] = useState(null);
  const [listError, setListError] = useState("");
  const [forecast, setForecast] = useState(null);
  const [weekError, setWeekError] = useState("");
  const detailTitle = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    request("/api/weeks", controller.signal).then((result) => {
      setChoices(result.weeks);
      setComparison(result.comparison);
      setSelection(result.default_week ?? "");
    }).catch((error) => {
      if (error.name !== "AbortError") setListError(error.message);
    });
    // The page stays complete without this optional card.
    request("/api/forecast", controller.signal).then(setForecast).catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selection) return;
    const controller = new AbortController();
    setWeekError("");
    request(`/api/weeks/${selection}`, controller.signal).then(setWeek).catch((error) => {
      if (error.name !== "AbortError") setWeekError(error.message);
    });
    return () => controller.abort();
  }, [selection]);

  const selectedWeek = week?.start === selection ? week : null;
  const hasGarmin = Boolean(selectedWeek?.metrics.run_km);
  const detailMetrics = hasGarmin ? [runMetric, ...metricList] : metricList;
  const index = choices?.findIndex((choice) => choice.start === selection) ?? -1;

  function openComparisonWeek(start) {
    setSelection(start);
    detailTitle.current?.focus({ preventScroll: true });
    detailTitle.current?.scrollIntoView({ block: "start" });
  }

  return (
    <>
      <section className="week-heading" aria-labelledby="page-title">
        <div>
          <span className="eyebrow">Training dashboard / Overview</span>
          <h1 id="page-title">Your <span>week.</span></h1>
          <p>{hasGarmin ? "Running, gym, sleep and recovery" : "Gym, sleep and recovery"}, in context with your history.</p>
        </div>
        {!!choices?.length && (
          <div className="week-controls">
            <button type="button" aria-label="Previous week" disabled={index >= choices.length - 1}
              onClick={() => setSelection(choices[index + 1].start)}>‹</button>
            <select aria-label="Select week" value={selection} onChange={(event) => setSelection(event.target.value)}>
              {choices.map((choice) => <option key={choice.start} value={choice.start}>{weekLabel(choice)}</option>)}
            </select>
            <button type="button" aria-label="Next week" disabled={index <= 0}
              onClick={() => setSelection(choices[index - 1].start)}>›</button>
          </div>
        )}
      </section>
      {listError && <p className="notice" role="alert">{listError}</p>}
      {!listError && !choices && <p className="notice" role="status">Loading…</p>}
      {choices?.length === 0 && <p className="notice">No WHOOP data yet. The first week appears after a sync.</p>}
      {index >= 0 && (
        <section id="week-detail" className="week-detail" aria-labelledby="detail-title">
          <div className="summary-heading">
            <div>
              <span className="eyebrow">At a glance / 01</span>
              <h2 id="detail-title" ref={detailTitle} tabIndex={-1}>Week of {weekLabel(choices[index])}</h2>
            </div>
            <p>Compared with the previous four weeks where enough data is available.</p>
          </div>
          {weekError && <p className="notice" role="alert">{weekError}</p>}
          {!weekError && !selectedWeek && <p className="notice" role="status">Loading week…</p>}
          {selectedWeek && (
            <>
              {!selectedWeek.complete && <p className="notice">Partial week. Values reflect the data available so far.</p>}
              <div className={hasGarmin ? "metrics with-runs" : "metrics"}>
                {detailMetrics.map((definition) => <MetricCard key={definition.key} definition={definition}
                  metric={selectedWeek.metrics[definition.key]} />)}
              </div>
              {forecast && <Forecast forecast={forecast} />}
              <WeeklyTrends weeks={comparison} selection={selection} />
              <Timeline days={selectedWeek.days} showRuns={hasGarmin} />
              {!!comparison.length && <WeekComparison weeks={comparison} selection={selection} onSelect={openComparisonWeek} />}
              <footer>
                <p>WHOOP coverage · {dateFormat(longDate, selectedWeek.coverage.from)} – {dateFormat(longDate, selectedWeek.coverage.to)}</p>
                {hasGarmin && <p>Garmin coverage · {dateFormat(longDate, selectedWeek.garmin_coverage.from)} – {dateFormat(longDate, selectedWeek.garmin_coverage.to)}</p>}
              </footer>
            </>
          )}
        </section>
      )}
    </>
  );
}

const pages = { settimana: "Week", garmin: "Garmin", whoop: "WHOOP" };

function pageFromHash() {
  const page = window.location.hash.slice(1);
  return Object.hasOwn(pages, page) ? page : "settimana";
}

function App() {
  const [page, setPage] = useState(pageFromHash);

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    document.title = `${pages[page]} · Training & Recovery`;
  }, [page]);

  return (
    <>
      {import.meta.env.VITE_DEMO === "1" && (
        <p className="demo-banner">Public demo · every record is computer-generated · <a href="https://github.com/AndreCanto00/wearables-dashboard">Source code</a></p>
      )}
      <header className="app-header">
        <div className="header-inner">
          <a className="brand" href="#settimana" aria-label="Training and Recovery, weekly overview">
            <span className="brand-mark" aria-hidden="true">T</span>
            <span>TRAINING <span className="brand-amp">&</span> RECOVERY</span>
          </a>
          <nav className="device-nav" aria-label="Dashboard views">
            {Object.entries(pages).map(([id, label]) => (
              <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined}>{label}</a>
            ))}
          </nav>
          <span className="header-meta">GARMIN / WHOOP</span>
        </div>
      </header>
      <main id="main-content">
        <div hidden={page !== "settimana"}><WeekView /></div>
        {page !== "settimana" && <DeviceView key={page} device={page} />}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
