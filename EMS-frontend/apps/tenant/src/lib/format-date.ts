/** Parses `YYYY-MM-DD` as a local calendar day (no UTC shift); other ISO strings as-is. */
function toDate(value: string): Date | null {
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const date = day
    ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]))
    : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "Wed, 11 Nov 2026" for a date or timestamp; the input back if unparseable. */
export function formatDay(value: string | null | undefined): string {
  if (!value) return "—";
  const date = toDate(value);
  return date
    ? new Intl.DateTimeFormat("en-GB", {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric",
      }).format(date)
    : value;
}

/** "11 Nov 2026, 15:47" for a timestamp. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = toDate(value);
  return date
    ? new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" }).format(date)
    : value;
}

/** "11 Nov 2026" for a date: compact enough for a table cell. */
export function formatShortDay(value: string | null | undefined): string {
  if (!value) return "—";
  const date = toDate(value);
  return date
    ? new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" }).format(date)
    : value;
}
