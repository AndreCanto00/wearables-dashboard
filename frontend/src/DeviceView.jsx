import React, { useEffect, useState } from "react";
import { dateFormat, duration, italian, longDate, shortDate } from "./format.js";
import { request } from "./request.js";

const pageSize = 25;
const labels = {
  running: "Corsa", treadmill_running: "Tapis roulant", trail_running: "Trail",
  track_running: "Corsa in pista", strength_training: "Allenamento con pesi",
  Weightlifting: "Allenamento con pesi", Bodybuilding: "Bodybuilding",
  indoor_cycling: "Ciclismo indoor", cycling: "Ciclismo", walking: "Camminata",
  Running: "Corsa", Walking: "Camminata",
};

function activityLabel(value) {
  return labels[value] ?? value.replaceAll("_", " ");
}

function quantity(value, unit, space = " ") {
  return value == null ? "—" : `${italian.format(value)}${space}${unit}`;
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
    title: "Attività Garmin", filter: true,
    columns: [
      ["Inizio", (row) => when(row.starts_at)],
      ["Tipo", (row) => activityLabel(row.activity_type)],
      ["Durata", (row) => durationValue(row.duration_seconds == null ? null : row.duration_seconds / 60)],
      ["Distanza", (row) => quantity(row.distance_meters == null ? null : row.distance_meters / 1000, "km")],
      ["FC media", (row) => quantity(row.average_hr, "bpm")],
    ],
  },
  whoop_sleep: {
    title: "Sonno WHOOP",
    columns: [
      ["Risveglio", (row) => when(row.wake_onset)],
      ["Inizio", (row) => when(row.sleep_onset, shortDate)],
      ["Sonno effettivo", (row) => durationValue(row.asleep_minutes)],
      ["Tipo", (row) => row.nap ? "Sonnellino" : "Notte principale"],
    ],
  },
  whoop_recovery: {
    title: "Recupero WHOOP",
    columns: [
      ["Risveglio o inizio ciclo", (row) => when(row.wake_onset ?? row.cycle_start)],
      ["Recupero", (row) => quantity(row.recovery, "%", "")],
      ["HRV", (row) => quantity(row.hrv, "ms")],
      ["FC a riposo", (row) => quantity(row.resting_hr, "bpm")],
    ],
  },
  whoop_activities: {
    title: "Attività WHOOP", filter: true,
    columns: [
      ["Inizio", (row) => when(row.workout_start)],
      ["Tipo", (row) => activityLabel(row.activity)],
      ["Durata", (row) => durationValue(row.duration)],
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
        <h2>{config.title}</h2>
        {config.filter && !!types.length && (
          <label className="device-filter">
            Tipo di attività
            <select value={activity} onChange={(event) => update(0, event.target.value)}>
              <option value="">Tutte le attività</option>
              {types.map((type) => <option key={type} value={type}>{activityLabel(type)}</option>)}
            </select>
          </label>
        )}
      </div>
      {error && <p className="device-status" role="alert">{error}</p>}
      {pending && <p className="device-status" role="status">Caricamento…</p>}
      {result?.total === 0 && <p className="device-status">Nessun record disponibile.</p>}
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
          {result?.total ? `${offset + 1}–${offset + result.items.length} di ${result.total}` : ""}
        </span>
        <div>
          <button type="button" disabled={pending || offset === 0} onClick={() => update(offset - pageSize, activity)}>Precedenti</button>
          <button type="button" disabled={!result || offset + pageSize >= result.total}
            onClick={() => update(offset + pageSize, activity)}>Successivi</button>
        </div>
      </div>
    </section>
  );
}

export function DeviceView({ device }) {
  const [whoopView, setWhoopView] = useState("whoop_sleep");
  const [uploadStatus, setUploadStatus] = useState("");
  const [uploading, setUploading] = useState(false);
  const [sourceStatus, setSourceStatus] = useState(null);
  const isGarmin = device === "garmin";

  useEffect(() => {
    if (import.meta.env.VITE_CLOUD !== "1") return;
    const controller = new AbortController();
    request("/api/source-status", controller.signal).then(setSourceStatus).catch(() => {});
    return () => controller.abort();
  }, []);

  function localTime(value) {
    return value ? new Date(value).toLocaleString("it-IT", {
      timeZone: "Europe/Rome", dateStyle: "medium", timeStyle: "short",
    }) : "—";
  }

  async function importCsv(event) {
    event.preventDefault();
    setUploading(true);
    setUploadStatus("");
    const form = new FormData(event.currentTarget);
    try {
      const response = await fetch("/api/whoop/import", { method: "POST", body: form });
      if (!response.ok) {
        const detail = await response.json();
        throw new Error(detail.detail || "Import non riuscito");
      }
      setUploadStatus("Import completato. Aggiorno la dashboard.");
      window.location.reload();
    } catch (error) {
      setUploadStatus(error.message);
    } finally {
      setUploading(false);
    }
  }

  return (
    <>
      <section className="week-heading" aria-labelledby="device-title">
        <div>
          <h1 id="device-title">{isGarmin ? "Garmin" : "WHOOP"}</h1>
          <p>{isGarmin ? "Attività con durata, distanza e frequenza cardiaca, quando disponibili."
            : "Notti, cicli di recupero e allenamenti registrati da WHOOP."}</p>
          {sourceStatus && <p className="source-status">{isGarmin
            ? `Sync Garmin: ${sourceStatus.garmin_status === "ok" ? "riuscito" : sourceStatus.garmin_status === "failed" ? "errore" : "in corso"} · Ultimo tentativo ${localTime(sourceStatus.garmin_last_attempt)} · Ultimo successo ${localTime(sourceStatus.garmin_last_success)}`
            : sourceStatus.whoop_source === "api"
              ? `Fonte WHOOP: API · Ultimo sync ${localTime(sourceStatus.whoop_api_last_success)}`
              : `Fonte WHOOP: CSV · Ultimo import ${localTime(sourceStatus.whoop_imported_at)}`}</p>}
        </div>
        {!isGarmin && (
          <div className="comparison-controls" role="group" aria-label="Dati WHOOP">
            {[["whoop_sleep", "Sonno"], ["whoop_recovery", "Recupero"], ["whoop_activities", "Attività"]].map(([value, name]) => (
              <button key={value} type="button" aria-pressed={whoopView === value} onClick={() => setWhoopView(value)}>{name}</button>
            ))}
          </div>
        )}
      </section>
      {!isGarmin && import.meta.env.VITE_CLOUD === "1" && (
        <form className="whoop-import" onSubmit={importCsv}>
          <h2>Carica esportazione WHOOP</h2>
          <p>Seleziona insieme i tre CSV. I file grezzi vengono eliminati dopo la validazione.</p>
          <label>Cicli <input type="file" name="physiological_cycles" accept=".csv,text/csv" required /></label>
          <label>Sonno <input type="file" name="sleeps" accept=".csv,text/csv" required /></label>
          <label>Attività <input type="file" name="workouts" accept=".csv,text/csv" required /></label>
          <button type="submit" disabled={uploading}>{uploading ? "Importo…" : "Importa CSV"}</button>
          <p role="status">{uploadStatus}</p>
        </form>
      )}
      <DeviceRecords key={isGarmin ? device : whoopView} view={isGarmin ? device : whoopView} />
    </>
  );
}
