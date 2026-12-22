import React from "react";
import { activityLabel } from "./DeviceView.jsx";
import { dateFormat, duration, numberFormat, shortDate, shortDay } from "./format.js";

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
        <span>{name}</span><strong>{kilometer === null ? "—" : `${numberFormat.format(kilometer)} km`}</strong>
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

export function Timeline({ days, showRuns }) {
  return (
    <section className="timeline" aria-labelledby="timeline-title">
      <div className="timeline-heading">
        <div><h2 id="timeline-title">Daily log</h2></div>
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
