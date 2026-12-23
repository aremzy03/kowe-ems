"use client";

import { cn } from "@/lib/cn";
import type { CalendarEvent } from "@/lib/api/calendar";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Local-date helpers on "YYYY-MM-DD" strings (no time zones involved). */
function parse(iso: string) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}
function iso(date: Date) {
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${m}-${d}`;
}

function monthsBetween(start: string, end: string) {
  const out: Date[] = [];
  const first = parse(start);
  const last = parse(end);
  const cursor = new Date(first.getFullYear(), first.getMonth(), 1);
  while (cursor <= last) {
    out.push(new Date(cursor));
    cursor.setMonth(cursor.getMonth() + 1);
  }
  return out;
}

function eventsOn(day: string, events: CalendarEvent[]) {
  return events.filter((e) => e.start_date <= day && day <= e.end_date);
}

export type TermMonthsProps = {
  start: string;
  end: string;
  events: CalendarEvent[];
  /** Admin: click a term day to add an entry starting there. */
  onDayClick?: (day: string) => void;
  /** Admin: click an entry on a day to edit it. */
  onEventClick?: (event: CalendarEvent) => void;
  /** Hide months that end before this day (parents only need what's ahead). */
  hideBefore?: string;
};

/**
 * Month-by-month grid for a term. Weekends and days outside the term are
 * faded; closed days (holiday, mid-term, closure) are tinted coral and
 * events (school open) get an indigo label.
 */
export function TermMonths({ start, end, events, onDayClick, onEventClick, hideBefore }: TermMonthsProps) {
  const today = iso(new Date());
  const months = monthsBetween(start, end).filter(
    (m) => !hideBefore || iso(new Date(m.getFullYear(), m.getMonth() + 1, 0)) >= hideBefore,
  );
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {months.map((month) => {
        const label = month.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
        const lead = (month.getDay() + 6) % 7; // Monday-first offset
        const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
        const cells: (string | null)[] = [
          ...Array.from({ length: lead }, () => null),
          ...Array.from({ length: days }, (_, i) =>
            iso(new Date(month.getFullYear(), month.getMonth(), i + 1)),
          ),
        ];
        return (
          <section
            key={label}
            aria-label={label}
            className="rounded-[var(--radius-nb)] border border-ink/25 dark:border-ink/40 bg-paper-card p-3"
          >
            <h3 className="mb-2 font-heading font-bold">
              {label}
            </h3>
            <div className="grid grid-cols-7 gap-1 text-center text-xs font-semibold uppercase tracking-wide text-ink/70">
              {WEEKDAYS.map((d) => (
                <span key={d}>{d}</span>
              ))}
            </div>
            <div className="mt-1 grid grid-cols-7 gap-1">
              {cells.map((day, i) => {
                if (!day) return <span key={`blank-${i}`} />;
                const inTerm = start <= day && day <= end;
                const weekend = [0, 6].includes(parse(day).getDay());
                const on = inTerm ? eventsOn(day, events) : [];
                const closing = on.find((e) => e.closes_school);
                const happening = on.find((e) => !e.closes_school);
                const shown = closing ?? happening;
                const title = on.map((e) => `${e.title} (${e.kind_label})`).join(", ");
                const clickable = inTerm && (onDayClick || (shown && onEventClick));
                const body = (
                  <>
                    <span
                      className={cn(
                        "inline-flex h-5 min-w-5 items-center justify-center",
                        day === today && "rounded-full bg-ink px-1 text-paper",
                      )}
                    >
                      {Number(day.slice(8))}
                    </span>
                    {shown ? (
                      <span
                        className={cn(
                          "mt-0.5 block truncate rounded-[3px] px-0.5 text-[11px] font-semibold leading-tight",
                          closing ? "bg-accent-2/80 text-ink" : "bg-accent-1 text-cream",
                        )}
                      >
                        {shown.title}
                      </span>
                    ) : null}
                  </>
                );
                const className = cn(
                  "min-h-[2.75rem] rounded-[var(--radius-nb-sm)] p-1 text-left text-xs",
                  // Readable but clearly not a school day: struck through, no paper fill.
                  !inTerm && "text-ink/70 line-through decoration-ink/40",
                  inTerm && weekend && "bg-ink/[0.04] text-ink/70",
                  inTerm && !weekend && !closing && "bg-paper",
                  closing && !weekend && "bg-wash-danger",
                  clickable && "hover:outline hover:outline-1 hover:outline-ink/40",
                );
                return clickable ? (
                  <button
                    key={day}
                    type="button"
                    title={title || undefined}
                    aria-label={`${day}${title ? `: ${title}` : ""}`}
                    className={className}
                    onClick={() => (shown && onEventClick ? onEventClick(shown) : onDayClick?.(day))}
                  >
                    {body}
                  </button>
                ) : (
                  <div key={day} className={className} title={title || undefined}>
                    {body}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

export function CalendarLegend() {
  return (
    <div className="flex flex-wrap items-center gap-4 text-xs text-ink/75">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-3 w-3 rounded-[3px] bg-wash-danger ring-1 ring-ink/20" /> School closed
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-3 w-3 rounded-[3px] bg-accent-1" /> Event (school open)
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-3 w-3 rounded-[3px] bg-ink/[0.06] ring-1 ring-ink/10" /> Weekend
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span aria-hidden className="font-mono text-ink/70 line-through decoration-ink/40">
          7
        </span>{" "}
        Outside the term
      </span>
    </div>
  );
}
