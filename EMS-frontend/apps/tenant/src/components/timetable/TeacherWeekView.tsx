"use client";

import { cn } from "@/lib/cn";
import type { TeacherWeek } from "@/lib/api/timetable";

/** A teacher's week as one column per day (item 14d). */
export function TeacherWeekView({ week, today }: { week: TeacherWeek; today?: number | null }) {
  return (
    <div className="grid gap-3 sm:grid-cols-5">
      {week.days.map((d, i) => {
        const lessons = week.lessons.filter((l) => l.weekday === d.n);
        return (
          <section
            key={d.n}
            aria-label={d.name}
            className={cn(
              "rounded-[var(--radius-nb-sm)] border border-ink/25 bg-paper-card p-2",
              today === d.n && "border-ink bg-wash-info",
            )}
          >
            <h3 className="mb-2 flex items-baseline justify-between text-sm font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
              <span>
                {d.name}
                {today === d.n ? <span className="ml-1 text-xs font-normal text-ink/65">today</span> : null}
              </span>
              <span className="text-xs font-normal text-ink/60">
                {week.per_day[i]} {week.per_day[i] === 1 ? "lesson" : "lessons"}
              </span>
            </h3>
            {lessons.length === 0 ? (
              <p className="text-xs text-ink/55">No lessons</p>
            ) : (
              <ul className="space-y-1.5">
                {lessons.map((l, j) => (
                  <li
                    key={j}
                    className={cn(
                      "rounded-[var(--radius-nb-sm)] border px-2 py-1 text-sm",
                      l.clash ? "border-danger bg-wash-danger" : "border-ink/15 bg-paper",
                    )}
                  >
                    <span className="block text-xs text-ink/65" style={{ fontFamily: "var(--font-mono)" }}>
                      {l.start}–{l.end}
                    </span>
                    <span className="block font-semibold">{l.class_name}</span>
                    <span className="block text-xs">{l.subject_name}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
