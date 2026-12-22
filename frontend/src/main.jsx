import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AllValues } from "./AllValues.jsx";
import { DailyAnalysis } from "./DailyAnalysis.jsx";
import { DeviceView } from "./DeviceView.jsx";
import { Forecast } from "./Forecast.jsx";
import { dateFormat, longDate, weekLabel } from "./format.js";
import { KeyFigures } from "./KeyFigures.jsx";
import { metrics } from "./metrics.js";
import { request } from "./request.js";
import { Timeline } from "./Timeline.jsx";
import { WeeklyTrends } from "./WeeklyTrends.jsx";
import "./style.css";

function WeekView() {
  const [choices, setChoices] = useState(null);
  const [comparison, setComparison] = useState([]);
  const [selection, setSelection] = useState("");
  const [week, setWeek] = useState(null);
  const [listError, setListError] = useState("");
  const [forecast, setForecast] = useState(null);
  const [weekError, setWeekError] = useState("");
  const title = useRef(null);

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
  const available = metrics.filter(({ key }) => selectedWeek && key in selectedWeek.metrics);
  const index = choices?.findIndex((choice) => choice.start === selection) ?? -1;

  function openWeek(start) {
    setSelection(start);
    title.current?.focus({ preventScroll: true });
    title.current?.scrollIntoView({ block: "start" });
  }

  return (
    <>
      <section className="page-heading" aria-labelledby="page-title">
        <div>
          <h1 id="page-title" ref={title} tabIndex={-1}>{index >= 0 ? `Week of ${weekLabel(choices[index])}` : "Weekly analysis"}</h1>
          <p>{hasGarmin || !selectedWeek ? "Running, gym, sleep and recovery" : "Gym, sleep and recovery"}, compared with the four weeks before.</p>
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
      {weekError && <p className="notice" role="alert">{weekError}</p>}
      {index >= 0 && !weekError && !selectedWeek && <p className="notice" role="status">Loading week…</p>}
      {index >= 0 && !weekError && selectedWeek && (
        <div className="sections">
          {!selectedWeek.complete && <p className="notice">Partial week. Values reflect the data available so far.</p>}
          <KeyFigures week={selectedWeek} metrics={available} history={comparison} />
          {forecast && <Forecast forecast={forecast} />}
          <DailyAnalysis week={selectedWeek} />
          {!!comparison.length && <WeeklyTrends weeks={comparison} metrics={available} selection={selection} onSelect={openWeek} />}
          <Timeline days={selectedWeek.days} showRuns={hasGarmin} />
          {!!comparison.length && <AllValues weeks={comparison} metrics={available} selection={selection} onSelect={openWeek} />}
          <footer>
            <p>WHOOP coverage · {dateFormat(longDate, selectedWeek.coverage.from)} – {dateFormat(longDate, selectedWeek.coverage.to)}</p>
            {hasGarmin && <p>Garmin coverage · {dateFormat(longDate, selectedWeek.garmin_coverage.from)} – {dateFormat(longDate, selectedWeek.garmin_coverage.to)}</p>}
          </footer>
        </div>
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
            <span>Training & Recovery</span>
          </a>
          <nav className="device-nav" aria-label="Dashboard views">
            {Object.entries(pages).map(([id, label]) => (
              <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined}>{label}</a>
            ))}
          </nav>
          <span className="header-meta">Garmin and WHOOP data</span>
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
