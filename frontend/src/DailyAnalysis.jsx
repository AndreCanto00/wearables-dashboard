import React from "react";
import { Chart, Legend } from "./Chart.jsx";
import { dateFormat, duration, longDate, numberFormat, shortDay } from "./format.js";
import { colors } from "./metrics.js";

const gym = new Set(["weightlifting", "bodybuilding"]);
const sum = (values) => values.reduce((total, value) => total + (value ?? 0), 0);

/** Minutes per day: zero on a covered day, missing on a day that has no data yet. */
export function trainingMinutes(day, lastDay) {
  if (day.date > lastDay) return { run: null, gym: null, other: null };
  const isGym = ({ activity }) => gym.has(activity.toLowerCase().replaceAll(/[ _]/g, "-"));
  return {
    run: sum([...(day.runs ?? []).map((run) => (run.duration_seconds ?? 0) / 60), ...day.whoop_runs.map((run) => run.duration)]),
    gym: sum(day.workouts.filter(isGym).map((workout) => workout.duration)),
    other: sum(day.workouts.filter((workout) => !isGym(workout)).map((workout) => workout.duration)),
  };
}

function Panel({ title, note, children, legend }) {
  return <figure className="panel"><figcaption><h3>{title}</h3><p>{note}</p></figcaption>{legend && <Legend items={legend} />}{children}</figure>;
}

export function DailyAnalysis({ week }) {
  const labels = week.days.map(({ date }) => ({ key: date, short: dateFormat(shortDay, date), full: `${dateFormat(shortDay, date)} ${dateFormat(longDate, date)}` }));
  const night = (field) => week.days.map(({ nights }) => nights.at(-1)?.[field] ?? null);
  const minutes = week.days.map((day) => trainingMinutes(day, week.coverage.to));
  const training = [
    { name: "Running", key: "run", color: colors.run }, { name: "Gym", key: "gym", color: colors.gym },
    { name: "Other", key: "other", color: "var(--series-other)" },
  ].filter(({ key }) => key !== "other" || minutes.some(({ other }) => other > 0))
    .map((item) => ({ ...item, type: "bar", format: duration, values: minutes.map((day) => day[item.key]) }));
  const usual = (key, format, scale = 1) => {
    const value = week.metrics[key].baseline;
    return value === null ? undefined : { label: "Usual", value: value * scale, text: format(value) };
  };
  const unit = (suffix) => (value) => `${numberFormat.format(value)}${suffix}`;
  const usualNote = (reference) => reference ? `Dashed line: usual ${reference.text}` : "Not enough history for a usual value";
  const sleep = usual("sleep_minutes", duration, 1 / 60);
  const recovery = usual("recovery", unit("%"));
  const hrv = usual("hrv", unit(" ms"));
  return (
    <section className="card" aria-labelledby="daily-title">
      <div className="card-heading"><h2 id="daily-title">Inside the week</h2>
        <p>Training by day, next to the night that ended that morning. “Usual” is the median of the four weeks before.</p></div>
      <div className="panel-grid two">
        <Panel title="Training time" note="Minutes per day" legend={training.map(({ name, color }) => ({ name, color }))}>
          <Chart title="Training time by day" labels={labels} series={training} />
        </Panel>
        <Panel title="Sleep" note={usualNote(sleep)}>
          <Chart title="Sleep by day" labels={labels} reference={sleep} tick={(value) => `${value} h`}
            series={[{ name: "Asleep", type: "bar", color: colors.night, format: (hours) => duration(hours * 60),
              values: night("asleep_minutes").map((value) => value === null ? null : value / 60) }]} />
        </Panel>
        <Panel title="Recovery" note={usualNote(recovery)}>
          <Chart title="Recovery by day" labels={labels} reference={recovery} tick={unit("%")}
            series={[{ name: "Recovery", type: "bar", color: colors.night, format: unit("%"), values: night("recovery") }]} />
        </Panel>
        <Panel title="HRV" note={`${usualNote(hrv)} · axis does not start at zero`}>
          <Chart title="HRV by day" labels={labels} reference={hrv}
            series={[{ name: "HRV", type: "line", color: colors.night, format: unit(" ms"), values: night("hrv") }]} />
        </Panel>
      </div>
    </section>
  );
}
