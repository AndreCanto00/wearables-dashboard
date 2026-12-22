import React, { useEffect, useState } from "react";
import { dateFormat, duration, numberFormat, longDate, shortDate } from "./format.js";
import { request } from "./request.js";

const pageSize = 25;
const labels = {
  running: "Run", treadmill_running: "Treadmill", trail_running: "Trail run",
  track_running: "Track run", strength_training: "Weight training",
  Weightlifting: "Weight training", Bodybuilding: "Bodybuilding",
  indoor_cycling: "Indoor cycling", cycling: "Cycling", walking: "Walk",
  Running: "Run", Walking: "Walk",
  weightlifting: "Weight training", bodybuilding: "Bodybuilding",
  hiit: "HIIT", spin: "Spin", dance: "Dance", activity: "Activity",
  skiing: "Skiing",
  "paddle-tennis": "Paddle tennis", "non-sleep-deep-rest": "Non-sleep deep rest",
};

export function activityLabel(value) {
  return labels[value] ?? value.replaceAll(/[-_]/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function quantity(value, unit, space = " ") {
  return value == null ? "—" : `${numberFormat.format(value)}${space}${unit}`;
}

function durationValue(value) {
  return value == null ? "—" : duration(value);
}

function when(value, format = longDate) {
  return value
    ? <time dateTime={value}>{dateFormat(format, value.slice(0, 10))} · {value.slice(11, 16)}</time>
    : "—";
}

const views = {
  garmin: {
    title: "Garmin activities", filter: true,
    columns: [
      ["Start", (row) => when(row.starts_at)],
      ["Type", (row) => activityLabel(row.activity_type)],
      ["Duration", (row) => durationValue(row.duration_seconds == null ? null : row.duration_seconds / 60)],
      ["Distance", (row) => quantity(row.distance_meters == null ? null : row.distance_meters / 1000, "km")],
      ["Average HR", (row) => quantity(row.average_hr, "bpm")],
    ],
  },
  whoop_sleep: {
    title: "WHOOP sleep",
    columns: [
      ["Wake time", (row) => when(row.wake_onset)],
      ["Start", (row) => when(row.sleep_onset, shortDate)],
      ["Time asleep", (row) => durationValue(row.asleep_minutes)],
      ["Type", (row) => row.nap ? "Nap" : "Main sleep"],
    ],
  },
  whoop_recovery: {
    title: "WHOOP recovery",
    columns: [
      ["Wake or cycle start", (row) => when(row.wake_onset ?? row.cycle_start)],
      ["Recovery", (row) => quantity(row.recovery, "%", "")],
      ["HRV", (row) => quantity(row.hrv, "ms")],
      ["Resting HR", (row) => quantity(row.resting_hr, "bpm")],
    ],
  },
  whoop_activities: {
    title: "WHOOP activities", filter: true,
    columns: [
      ["Start", (row) => when(row.workout_start)],
      ["Type", (row) => activityLabel(row.activity)],
      ["Duration", (row) => durationValue(row.duration)],
      ["Strain", (row) => quantity(row.strain, "", "")],
    ],
  },
};

function DeviceRecords({ view }) {
  const config = views[view];
  const [offset, setOffset] = useState(0);
  const [activity, setActivity] = useState("");
  const [types, setTypes] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const pending = result === null && !error;

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ offset, limit: pageSize, activity });
    request(`/api/devices/${view}?${params}`, controller.signal).then((data) => {
      setTypes(data.activity_types);
      setResult(data);
    }).catch((failure) => {
      if (failure.name !== "AbortError") setError(failure.message);
    });
    return () => controller.abort();
  }, [view, offset, activity]);

  function update(nextOffset, nextActivity) {
    setError("");
    setResult(null);
    setOffset(nextOffset);
    setActivity(nextActivity);
  }

  return (
    <section className="device-records timeline" aria-label={config.title} aria-busy={pending}>
      <div className="timeline-heading">
        <div><span className="eyebrow">Source records / {view === "garmin" ? "Garmin" : "WHOOP"}</span><h2>{config.title}</h2>
          {result && <p className="record-count">{result.total} records</p>}</div>
        {config.filter && !!types.length && (
          <label className="device-filter">
            Activity type
            <select value={activity} onChange={(event) => update(0, event.target.value)}>
              <option value="">All activities</option>
              {types.map((type) => <option key={type} value={type}>{activityLabel(type)}</option>)}
            </select>
          </label>
        )}
      </div>
      {error && <p className="device-status" role="alert">{error}</p>}
      {pending && <p className="device-status" role="status">Loading…</p>}
      {result?.total === 0 && <p className="device-status">No records available.</p>}
      {!!result?.items.length && (
        <table>
          <thead><tr>{config.columns.map(([label]) => <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{result.items.map((row, index) => (
            <tr key={row.activity_id ?? offset + index}>
              {config.columns.map(([label, display], col) => col === 0
                ? <th key={label} scope="row">{display(row)}</th>
                : <td key={label} data-label={label}>{display(row)}</td>)}
            </tr>
          ))}</tbody>
        </table>
      )}
      <div className="device-pagination">
        <span role="status">
          {result?.total ? `${offset + 1}–${offset + result.items.length} of ${result.total}` : ""}
        </span>
        <div>
          <button type="button" disabled={pending || offset === 0} onClick={() => update(offset - pageSize, activity)}>Previous</button>
          <button type="button" disabled={!result || offset + pageSize >= result.total}
            onClick={() => update(offset + pageSize, activity)}>Next</button>
        </div>
      </div>
    </section>
  );
}

const syncProblems = {
  authorization: "WHOOP access has expired or was revoked. Authorize the app again.",
  app_credentials: "WHOOP rejected the app credentials. Check the client ID and secret.",
  token_storage: "The renewed WHOOP token could not be read or saved. If the next sync fails too, authorize the app again.",
  rate_limit: "The provider limited the number of requests. The next sync will try again.",
  unavailable: "WHOOP could not be reached. The next sync will try again.",
  transient: "The provider was temporarily unavailable. The next sync will try again.",
  credential: "Garmin rejected the access key. Check or replace it.",
  invalid_response: "WHOOP sent an unexpected response. The previous data is still shown.",
  request: "WHOOP rejected the request. The previous data is still shown.",
};

function SyncStatus({ name, status, problem, lastAttempt, lastSuccess }) {
  const label = { ok: "successful", failed: "failed", running: "running" }[status];
  return (
    <>
      <p className="source-status">{name} sync: {label && `${label} · Last attempt ${localTime(lastAttempt)} · `}Last success {localTime(lastSuccess)}</p>
      {status === "failed" && (
        <p className="source-status" role="alert">{syncProblems[problem] ?? "The sync stopped before saving new data. The previous data is still shown."}</p>
      )}
    </>
  );
}

function localTime(value) {
  return value ? new Date(value).toLocaleString("en-GB", {
    timeZone: "Europe/Rome", dateStyle: "medium", timeStyle: "short",
  }) : "—";
}

export function DeviceView({ device }) {
  const [whoopView, setWhoopView] = useState("whoop_activities");
  const [sourceStatus, setSourceStatus] = useState(null);
  const isGarmin = device === "garmin";

  useEffect(() => {
    if (import.meta.env.VITE_CLOUD !== "1") return;
    const controller = new AbortController();
    request("/api/source-status", controller.signal).then(setSourceStatus).catch(() => {});
    return () => controller.abort();
  }, []);

  return (
    <>
      <section className="week-heading" aria-labelledby="device-title">
        <div>
          <span className="eyebrow">Training dashboard / Data sources</span>
          <h1 id="device-title">{isGarmin ? "Garmin" : "WHOOP"}<span>.</span></h1>
          <p>{isGarmin ? "Sessions, distance and heart rate when available."
            : "Sleep, recovery cycles and workouts recorded by WHOOP."}</p>
          {sourceStatus && (isGarmin
            ? <SyncStatus name="Garmin" status={sourceStatus.garmin_status} problem={sourceStatus.garmin_error_category}
                lastAttempt={sourceStatus.garmin_last_attempt} lastSuccess={sourceStatus.garmin_last_success} />
            : <SyncStatus name="WHOOP" status={sourceStatus.whoop_status} problem={sourceStatus.whoop_error_category}
                lastAttempt={sourceStatus.whoop_last_attempt} lastSuccess={sourceStatus.whoop_api_last_success} />)}
        </div>
        {!isGarmin && (
          <div className="comparison-controls" role="group" aria-label="WHOOP data">
            {[["whoop_sleep", "Sleep"], ["whoop_recovery", "Recovery"], ["whoop_activities", "Activities"]].map(([value, name]) => (
              <button key={value} type="button" aria-pressed={whoopView === value} onClick={() => setWhoopView(value)}>{name}</button>
            ))}
          </div>
        )}
      </section>
      <DeviceRecords key={isGarmin ? device : whoopView} view={isGarmin ? device : whoopView} />
    </>
  );
}
