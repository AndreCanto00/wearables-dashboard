import { duration, numberFormat } from "./format.js";

const withUnit = (unit) => (value) => `${numberFormat.format(value)}${unit}`;

// Color shows the kind of data: running, gym, or a night measurement.
export const colors = { run: "var(--series-run)", gym: "var(--series-gym)", night: "var(--series-night)" };

// Totals start at zero and use columns; weekly medians use a line.
export const metrics = [
  { key: "run_km", label: "Running", format: withUnit(" km"), tick: withUnit(""), unit: "km", sample: "runs", color: colors.run, total: true },
  { key: "gym_minutes", label: "Gym time", format: duration, tick: withUnit(""), unit: "min", sample: "sessions", color: colors.gym, total: true },
  { key: "sleep_minutes", label: "Sleep", format: duration, tick: (hours) => `${numberFormat.format(hours)} h`, scale: 1 / 60, unit: "min", sample: "nights", color: colors.night },
  { key: "recovery", label: "Recovery", format: withUnit("%"), tick: withUnit("%"), unit: "points", sample: "nights", color: colors.night },
  { key: "hrv", label: "HRV", format: withUnit(" ms"), tick: withUnit(""), unit: "ms", sample: "nights", color: colors.night },
  { key: "resting_hr", label: "Resting heart rate", format: withUnit(" bpm"), tick: withUnit(""), unit: "bpm", sample: "nights", color: colors.night },
];
