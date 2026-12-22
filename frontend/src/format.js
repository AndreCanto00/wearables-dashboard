export const numberFormat = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });
export const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
export const longDate = new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
});
export const shortDay = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });

export function dateFormat(format, date) {
  return format.format(new Date(date + "T00:00:00Z"));
}


export function weekLabel(week) {
  return [dateFormat(shortDate, week.start), dateFormat(longDate, week.end)].join(" – ");
}

export function signed(value, unit) {
  const sign = value < 0 ? "−" : value > 0 ? "+" : "";
  return `${sign}${numberFormat.format(Math.abs(value))} ${unit}`;
}

export function duration(minutes) {
  const rounded = Math.round(minutes);
  const hours = Math.floor(rounded / 60);
  const remaining = rounded % 60;
  return hours ? `${hours} h ${String(remaining).padStart(2, "0")} min` : `${remaining} min`;
}
