import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { DeviceView } from "./DeviceView.jsx";
import { dateFormat, duration, italian, longDate, shortDate, shortDay } from "./format.js";
import { request } from "./request.js";
import "./style.css";

function weekLabel(week) {
  return [dateFormat(shortDate, week.start), dateFormat(longDate, week.end)].join(" – ");
}

function signedDelta(delta, unit) {
  const sign = delta < 0 ? "−" : delta > 0 ? "+" : "";
  return `${sign}${italian.format(Math.abs(delta))} ${unit}`;
}

const metricList = [
  { key: "gym_minutes", label: "Tempo in palestra", format: duration, deltaUnit: "min", sample: "sedute", tone: "gym" },
  { key: "sleep_minutes", label: "Durata del sonno", format: duration, deltaUnit: "min", sample: "notti", tone: "sleep" },
  { key: "recovery", label: "Recupero", format: (value) => `${italian.format(value)}%`, deltaUnit: "punti", sample: "misure", tone: "recovery" },
  { key: "hrv", label: "HRV", format: (value) => `${italian.format(value)} ms`, deltaUnit: "ms", sample: "misure", tone: "recovery" },
  { key: "resting_hr", label: "FC a riposo", format: (value) => `${italian.format(value)} bpm`, deltaUnit: "bpm", sample: "misure", tone: "recovery" },
];
const runMetric = {
  key: "run_km", label: "Corsa Garmin", format: (value) => `${italian.format(value)} km`,
  deltaUnit: "km", sample: "corse", tone: "run",
};

const comparisonColumns = [
  { ...metricList[0], label: "Palestra", format: (value) => `${italian.format(value)} min` },
  { ...metricList[1], label: "Sonno mediano" },
  { ...metricList[2], label: "Recupero mediano" },
];

function MetricChart({ column, weeks, selection, onSelect }) {
  const scale = Math.max(1, ...weeks.map((week) => Math.abs(week.metrics[column.key].delta ?? 0)));
  const limit = Math.ceil(scale);

  return (
    <figure className="metric-chart" aria-labelledby={`chart-${column.key}`}>
      <figcaption id={`chart-${column.key}`}>{column.label}</figcaption>
      <div className="chart-axis" aria-hidden="true">
        <span>−{italian.format(limit)}</span><span>0</span><span>+{italian.format(limit)}</span>
      </div>
      <ul className="chart-weeks">
        {weeks.map((week) => {
          const metric = week.metrics[column.key];
          const delta = metric.delta;
          const difference = delta === null ? "Confronto non disponibile" : signedDelta(delta, column.deltaUnit);
          const value = metric.value === null ? "Dato assente" : column.format(metric.value);
          const selected = selection === week.start;
          return (
            <li key={week.start}>
              <button type="button" className={`chart-week ${selected ? "is-selected" : ""}`}
                aria-controls="week-detail" aria-current={selected ? "true" : undefined}
                aria-label={`Apri dettaglio ${weekLabel(week)}, ${column.label}, ${value}, ${difference}`}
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
          <h2 id="comparison-title">Confronto settimanale</h2>
          <p>{weeks.length === 1 ? "Ultima settimana completa" : `Ultime ${weeks.length} settimane complete`}. Le differenze sono rispetto alla mediana delle 4 settimane precedenti.</p>
        </div>
        <div className="comparison-controls" role="group" aria-label="Visualizzazione confronto">
          <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>Tabella</button>
          <button type="button" aria-pressed={view === "charts"} onClick={() => setView("charts")}>Grafici</button>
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
          <th scope="col">Settimana</th>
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
                aria-label={`Apri dettaglio ${weekLabel(week)}`}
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
                    {metric.delta === null ? "Confronto non disponibile" : signedDelta(metric.delta, deltaUnit)}
                  </span>
                  {key === "sleep_minutes" && <span className="comparison-samples">{metric.samples} notti</span>}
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
        {metric.baseline === null ? "Storico insufficiente" : (
          <>Storico {definition.format(metric.baseline)} · {metric.baseline_weeks} sett.</>
        )}
      </p>
      {metric.delta !== null && <span className="delta">{signedDelta(metric.delta, definition.deltaUnit)}</span>}
    </article>
  );
}

function Workout({ workout }) {
  const name = workout.activity === "Weightlifting" ? "Allenamento con pesi" : workout.activity;
  return (
    <details className="workout">
      <summary>
        <span>{name}</span>
        <strong>{duration(workout.duration)}</strong>
      </summary>
      <div className="workout-detail">
        <p>Ore {workout.starts_at.slice(11, 16)}
          {workout.strain === null ? "" : ` · Strain ${italian.format(workout.strain)}`}
        </p>
        {workout.following_sleep && (
          <p>Sonno successivo · {dateFormat(shortDate, workout.following_sleep.day)}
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
    treadmill_running: "Tapis roulant",
    trail_running: "Trail",
    track_running: "Corsa in pista",
  }[run.activity_type] ?? "Corsa";
  return (
    <details className="workout run-detail">
      <summary>
        <span>{name}</span><strong>{kilometer === null ? "—" : runMetric.format(kilometer)}</strong>
      </summary>
      <p className="workout-detail">
        {[
          `Ore ${run.starts_at.slice(11, 16)}`,
          run.duration_seconds === null ? null : duration(run.duration_seconds / 60),
          paceLabel,
          run.average_hr === null ? null : `${italian.format(run.average_hr)} bpm medi`,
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
      <strong>{night.recovery === null ? "—" : `${italian.format(night.recovery)}%`}</strong>
      {night.hrv !== null && <span>{italian.format(night.hrv)} ms HRV</span>}
    </div>
  )) : <span className="empty-cell">—</span>;
}

function Timeline({ days, showRuns }) {
  return (
    <section className="timeline" aria-labelledby="timeline-title">
      <div className="timeline-heading">
        <h2 id="timeline-title">Giorno per giorno</h2>
        <p>Il sonno è mostrato nel giorno del risveglio.</p>
      </div>
      <table className={showRuns ? "with-runs" : undefined}>
        <thead><tr><th>Giorno</th>{showRuns && <th>Corsa Garmin</th>}<th>Palestra</th><th>Sonno</th><th>Recupero</th></tr></thead>
        <tbody>
          {days.map((day) => (
            <tr key={day.date}>
              <th scope="row">
                <span className="weekday">{dateFormat(shortDay, day.date)}</span>
                <span className="calendar-date">{dateFormat(shortDate, day.date)}</span>
              </th>
              {showRuns && <td data-label="Corsa">
                {day.runs.length ? day.runs.map((run) => <Run key={run.activity_id} run={run} />)
                  : <span className="empty-cell">—</span>}
              </td>}
              <td data-label="Palestra">
                {day.workouts.length ? day.workouts.map((workout, index) => (
                  <Workout key={`${workout.starts_at}-${index}`} workout={workout} />
                )) : <span className="empty-cell">—</span>}
              </td>
              <td data-label="Sonno"><SleepCell nights={day.nights} /></td>
              <td data-label="Recupero"><RecoveryCell nights={day.nights} /></td>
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
          <h1 id="page-title">Settimana</h1>
          <p>{hasGarmin ? "Corsa, palestra, sonno e recupero" : "Palestra, sonno e recupero"} a confronto con il tuo storico.</p>
        </div>
        {!!choices?.length && (
          <div className="week-controls">
            <button type="button" aria-label="Settimana precedente" disabled={index >= choices.length - 1}
              onClick={() => setSelection(choices[index + 1].start)}>‹</button>
            <select aria-label="Seleziona settimana" value={selection} onChange={(event) => setSelection(event.target.value)}>
              {choices.map((choice) => <option key={choice.start} value={choice.start}>{weekLabel(choice)}</option>)}
            </select>
            <button type="button" aria-label="Settimana successiva" disabled={index <= 0}
              onClick={() => setSelection(choices[index - 1].start)}>›</button>
          </div>
        )}
      </section>
      {listError && <p className="notice" role="alert">{listError}</p>}
      {!listError && !choices && <p className="notice" role="status">Caricamento…</p>}
      {choices?.length === 0 && <p className="notice">Importa i tre CSV WHOOP per visualizzare la prima settimana.</p>}
      {!!comparison.length && <WeekComparison weeks={comparison} selection={selection} onSelect={openComparisonWeek} />}
      {index >= 0 && (
        <section id="week-detail" className="week-detail" aria-labelledby="detail-title">
          <div className="summary-heading">
            <h2 id="detail-title" ref={detailTitle} tabIndex={-1}>Dettaglio · {weekLabel(choices[index])}</h2>
            <p>Mediana delle 4 settimane precedenti, dove ci sono dati sufficienti.</p>
          </div>
          {weekError && <p className="notice" role="alert">{weekError}</p>}
          {!weekError && !selectedWeek && <p className="notice" role="status">Caricamento della settimana…</p>}
          {selectedWeek && (
            <>
              {!selectedWeek.complete && <p className="notice">Settimana parziale. I valori mostrano i dati disponibili finora.</p>}
              <div className={hasGarmin ? "metrics with-runs" : "metrics"}>
                {detailMetrics.map((definition) => <MetricCard key={definition.key} definition={definition}
                  metric={selectedWeek.metrics[definition.key]} />)}
              </div>
              <Timeline days={selectedWeek.days} showRuns={hasGarmin} />
              <footer>
                <p>Copertura WHOOP · {dateFormat(longDate, selectedWeek.coverage.from)} – {dateFormat(longDate, selectedWeek.coverage.to)}</p>
                {hasGarmin && <p>Copertura Garmin · {dateFormat(longDate, selectedWeek.garmin_coverage.from)} – {dateFormat(longDate, selectedWeek.garmin_coverage.to)}</p>}
              </footer>
            </>
          )}
        </section>
      )}
    </>
  );
}

const pages = { settimana: "Settimana", garmin: "Garmin", whoop: "WHOOP" };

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
    document.title = `${pages[page]} · Allenamento e recupero`;
  }, [page]);

  return (
    <main>
      <header className="app-header">
        <span className="brand">Allenamento e recupero</span>
        <nav className="device-nav" aria-label="Viste della dashboard">
          {Object.entries(pages).map(([id, label]) => (
            <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined}>{label}</a>
          ))}
        </nav>
      </header>
      <div hidden={page !== "settimana"}><WeekView /></div>
      {page !== "settimana" && <DeviceView key={page} device={page} />}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
