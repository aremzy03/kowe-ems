import type { Session } from "@/lib/api/academics";

/**
 * A starting point for term dates on the usual Nigerian calendar:
 * 1st term September to mid-December, 2nd January to early April,
 * 3rd late April to July. Kept inside the session's own dates.
 * Only a suggestion: the admin changes them to the school's calendar.
 */
export function suggestTermDates(
  session: Pick<Session, "start_date" | "end_date"> | undefined,
  name: string,
): { start: string; end: string } {
  const startYear = Number(session?.start_date?.slice(0, 4)) || defaultStartYear();
  const next = startYear + 1;
  const plan: Record<string, [string, string]> = {
    "1st": [session?.start_date ?? `${startYear}-09-08`, `${startYear}-12-12`],
    "2nd": [`${next}-01-05`, `${next}-04-02`],
    "3rd": [`${next}-04-20`, session?.end_date ?? `${next}-07-17`],
  };
  const [start, end] = plan[name] ?? ["", ""];
  return { start: clamp(start, session), end: clamp(end, session) };
}

/** The year a new session would start in: this year from June on, else last year. */
export function defaultStartYear(today = new Date()): number {
  return today.getMonth() >= 5 ? today.getFullYear() : today.getFullYear() - 1;
}

/** Name and dates for the next session: the year after the newest, or this school year. */
export function suggestSession(sessions: Pick<Session, "start_date">[]): {
  name: string;
  start: string;
  end: string;
} {
  const years = sessions
    .map((session) => Number(session.start_date?.slice(0, 4)))
    .filter((year) => Number.isFinite(year) && year > 0);
  const year = years.length ? Math.max(...years) + 1 : defaultStartYear();
  return { name: `${year}/${year + 1}`, start: `${year}-09-08`, end: `${year + 1}-07-16` };
}

function clamp(day: string, session: Pick<Session, "start_date" | "end_date"> | undefined) {
  if (!day) return day;
  if (session?.start_date && day < session.start_date) return session.start_date;
  if (session?.end_date && day > session.end_date) return session.end_date;
  return day;
}
