export const italian = new Intl.NumberFormat("it-IT", { maximumFractionDigits: 1 });
export const shortDate = new Intl.DateTimeFormat("it-IT", { day: "numeric", month: "short", timeZone: "UTC" });
export const longDate = new Intl.DateTimeFormat("it-IT", {
  day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
});
export const shortDay = new Intl.DateTimeFormat("it-IT", { weekday: "short", timeZone: "UTC" });

export function dateFormat(format, date) {
  return format.format(new Date(date + "T00:00:00Z"));
}


export function duration(minutes) {
  const rounded = Math.round(minutes);
  const hours = Math.floor(rounded / 60);
  const remaining = rounded % 60;
  return hours ? `${hours} h ${String(remaining).padStart(2, "0")} min` : `${remaining} min`;
}
