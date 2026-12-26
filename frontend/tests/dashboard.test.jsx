import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { DeviceView } from "../src/DeviceView.jsx";
import { Chart, niceTicks, segments } from "../src/Chart.jsx";
import { trainingMinutes } from "../src/DailyAnalysis.jsx";
import { Forecast } from "../src/Forecast.jsx";
import { largestChanges } from "../src/KeyFigures.jsx";
import { metrics } from "../src/metrics.js";

const issued = {
  target_date: "2026-02-09", method: "model", reason: null, value: 58.4, low: 47.7, high: 69.1, nights: 7,
  monitoring: { errors: { nights: 28, model_mae: 5.09, baseline_mae: 5.64 }, warnings: [] },
};

function serve(responses) {
  vi.stubGlobal("fetch", vi.fn(async (path) => {
    const key = Object.keys(responses).find((prefix) => String(path).startsWith(prefix));
    return key ? { ok: true, json: async () => responses[key] } : { ok: false };
  }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

test("a model forecast shows its range, last night used and limits", () => {
  render(<Forecast forecast={issued} />);
  expect(screen.getByText("58 ms")).toBeTruthy();
  expect(screen.getByText(/between 48 ms and 69 ms/)).toBeTruthy();
  expect(screen.getByText(/nights up to 8 February 2026/)).toBeTruthy();
  expect(screen.getByText(/not medical advice/)).toBeTruthy();
});

test("a personal range says how many own nights it uses", () => {
  const { rerender } = render(<Forecast forecast={{ ...issued, range_nights: 56 }} />);
  expect(screen.getByText(/adapts to your own errors on 56 past nights and aims to contain 8 in 10/)).toBeTruthy();
  rerender(<Forecast forecast={{ ...issued, range_nights: 0 }} />);
  expect(screen.getByText(/starts from other people's errors/)).toBeTruthy();
});

test("the private dashboard explains its recalculated forecasts and its real coverage", () => {
  const measured = { ...issued, monitoring: { warnings: [], errors: { ...issued.monitoring.errors, interval_coverage: 0.714 } } };
  const { unmount } = render(<Forecast forecast={measured} />);
  expect(screen.getByText(/built to contain about 8 in 10/)).toBeTruthy();
  expect(screen.queryByText(/are recalculated/)).toBeNull();
  unmount();
  vi.stubEnv("VITE_CLOUD", "1");
  render(<Forecast forecast={measured} />);
  expect(screen.getByText(/are recalculated/)).toBeTruthy();
  expect(screen.getByText(/contained 71% of the last 28/)).toBeTruthy();
  expect(screen.queryByText(/built to contain/)).toBeNull();
});

test("a fallback explains itself and is not presented as a model forecast", () => {
  render(<Forecast forecast={{ ...issued, method: "baseline", reason: "invalid_model", low: null, high: null,
    monitoring: { errors: null, warnings: ["missing_nights"] } }} />);
  expect(screen.queryByText("Model forecast")).toBeNull();
  expect(screen.queryByText(/Likely between/)).toBeNull();
  expect(screen.getByText(/failed its checks/)).toBeTruthy();
  expect(screen.getByRole("status").textContent).toContain("many recent nights are missing");
});

test("missing nights show a dash, never zero", () => {
  render(<Forecast forecast={{ ...issued, method: "none", reason: "not_enough_nights", value: null, nights: 2, monitoring: null }} />);
  expect(screen.getByText("—")).toBeTruthy();
  expect(screen.queryByText("0 ms")).toBeNull();
});

test("the forecast table shows past nights and keeps a missing night missing", () => {
  const history = [
    { date: "2026-02-07", actual: 61.2, value: 58, low: 47, high: 69 },
    { date: "2026-02-08", actual: null, value: 57, low: 46, high: 68 },
  ];
  render(<Forecast forecast={{ ...issued, history }} />);
  const rows = screen.getAllByRole("row", { hidden: true }).map((row) => row.textContent);
  expect(rows[1]).toContain("58.4 ms");
  expect(rows[2]).toBe("8 February 2026—57 ms46 ms – 68 ms");
  expect(rows[3]).toContain("61.2 ms");
});

test("a past night without a range says that the average was used and why", () => {
  const history = [
    { date: "2026-02-06", actual: 60, value: 58, low: 47, high: 69, method: "model", reason: null },
    { date: "2026-02-07", actual: 61.2, value: 59, low: null, high: null, method: "baseline", reason: "outside_training_range" },
    { date: "2026-02-08", actual: 57, value: 57, low: 46, high: 68, method: "model", reason: null },
  ];
  const { container, unmount } = render(<Forecast forecast={{ ...issued, history }} />);
  expect(screen.getByText(/Gaps in the range/)).toBeTruthy();
  const rows = screen.getAllByRole("row", { hidden: true }).map((row) => row.textContent);
  expect(rows[3]).toContain("7-day average: recent HRV was outside the range");
  const chart = screen.getByRole("group", { name: /HRV, measured and forecast/ });
  for (let step = 0; step < 3; step += 1) fireEvent.keyDown(chart, { key: "ArrowLeft" });
  expect(container.querySelector(".chart-tooltip").textContent).toMatch(/59 ms7-day average.*No range: recent HRV was outside/);
  fireEvent.keyDown(chart, { key: "ArrowRight" });
  expect(container.querySelector(".chart-tooltip").textContent).not.toContain("No range");
  unmount();
  render(<Forecast forecast={{ ...issued, history: history.filter(({ method }) => method === "model") }} />);
  expect(screen.queryByText(/Gaps in the range/)).toBeNull();
});

test("axis ticks are round and cover the data", () => {
  for (const [low, high] of [[0, 25.2], [47, 77], [54, 56], [0, 0], [56, 56], [6.7, 7.9]]) {
    const ticks = niceTicks(low, high);
    expect(ticks[0]).toBeLessThanOrEqual(low);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(high);
    expect(ticks.length).toBeGreaterThan(1);
    expect(ticks.length).toBeLessThan(8);
  }
});

test("a line stops at a missing value", () => {
  expect(segments([1, 2, null, null, 3])).toEqual([[1, 2], [3]]);
  expect(segments([null])).toEqual([]);
});

const labels = ["a", "b", "c"].map((key) => ({ key, short: key, full: `Week ${key}` }));

test("a chart can be read and opened with the keyboard", () => {
  const onSelect = vi.fn();
  render(<Chart title="HRV" labels={labels} onSelect={onSelect} series={[
    { name: "HRV", type: "line", color: "red", format: (value) => `${value} ms`, values: [50, null, 60] }]} />);
  const chart = screen.getByRole("group");
  fireEvent.keyDown(chart, { key: "ArrowLeft" });
  expect(screen.getByRole("status").textContent).toContain("60 ms");
  fireEvent.keyDown(chart, { key: "ArrowLeft" });
  expect(screen.getByRole("status").textContent).toContain("No data");
  fireEvent.keyDown(chart, { key: "Enter" });
  expect(onSelect).toHaveBeenCalledWith("b");
});

test("a chart without measurements says so", () => {
  render(<Chart title="HRV" labels={labels} series={[{ name: "HRV", type: "line", format: String, values: [null, null, null] }]} />);
  expect(screen.getByText("No data in this period")).toBeTruthy();
});

test("training minutes separate running, gym and the rest, and leave future days empty", () => {
  const day = { date: "2026-02-03", runs: [{ duration_seconds: 1800 }], whoop_runs: [],
    workouts: [{ activity: "Weightlifting", duration: 50 }, { activity: "yoga", duration: 20 }] };
  expect(trainingMinutes(day, "2026-02-08")).toEqual({ run: 30, gym: 50, other: 20 });
  expect(trainingMinutes(day, "2026-02-02")).toEqual({ run: null, gym: null, other: null });
});

test("only changes that are large for that metric are listed", () => {
  const week = (start, value, delta = 0) => ({ start, metrics: { hrv: { value, delta } } });
  const hrv = metrics.filter(({ key }) => key === "hrv");
  const past = [week("1", 50), week("2", 60), week("3", 55), week("4", 58)];
  expect(largestChanges(week("5", 56, 1), hrv, [...past, week("5", 56, 1)])).toEqual([]);
  expect(largestChanges(week("5", 40, -16), hrv, [...past, week("5", 40, -16)])[0].note).toBe("lowest of the last 5 weeks");
  expect(largestChanges(week("5", 40, -16), hrv, past)[0].note).toBeNull();
  expect(largestChanges(week("5", null, null), hrv, past)).toEqual([]);
});

const status = {
  garmin_status: "ok", garmin_last_attempt: "2026-12-22T08:00:00Z", garmin_last_success: "2026-12-22T08:00:00Z",
  whoop_last_attempt: "2026-12-22T09:00:00Z", whoop_api_last_success: "2026-12-21T09:00:00Z",
};
const empty = { items: [], total: 0, activity_types: [] };

test.each([
  ["authorization", /Authorize the app again/],
  ["rate_limit", /limited the number of requests/],
  ["unavailable", /could not be reached/],
  ["something_new", /previous data is still shown/],
])("a failed WHOOP sync with category %s says what to do", async (category, message) => {
  vi.stubEnv("VITE_CLOUD", "1");
  serve({ "/api/source-status": { ...status, whoop_status: "failed", whoop_error_category: category }, "/api/devices": empty });
  render(<DeviceView device="whoop" />);
  expect((await screen.findByRole("alert")).textContent).toMatch(message);
});

test("a status saved before this version shows only the last success", async () => {
  vi.stubEnv("VITE_CLOUD", "1");
  serve({ "/api/source-status": status, "/api/devices": empty });
  render(<DeviceView device="whoop" />);
  const line = await screen.findByText(/WHOOP sync:/);
  expect(line.textContent).toMatch(/^WHOOP sync: Last success 21 Dec 2026/);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("the whole page loads and reports an unreachable server", async () => {
  document.body.innerHTML = '<div id="root"></div>';
  serve({});
  await import("../src/main.jsx");
  await waitFor(() => expect(document.body.textContent).toContain("Unable to load data"));
});
