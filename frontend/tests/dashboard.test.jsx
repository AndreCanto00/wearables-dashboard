import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { DeviceView } from "../src/DeviceView.jsx";
import { Forecast } from "../src/Forecast.jsx";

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
