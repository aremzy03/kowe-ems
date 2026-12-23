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
              "rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-paper-card p-2",
              today === d.n && "border-ink bg-wash-info",
            )}
          >
            <h3 className="mb-2 flex items-baseline justify-between text-sm font-semibold font-heading">
              <span>
                {d.name}
                {today === d.n ? <span className="ml-1 text-xs font-normal text-ink/70">today</span> : null}
              </span>
              <span className="text-xs font-normal text-ink/70">
                {week.per_day[i]} {week.per_day[i] === 1 ? "lesson" : "lessons"}
              </span>
            </h3>
            {lessons.length === 0 ? (
              <p className="text-xs text-ink/70">No lessons</p>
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
                    <span className="flex items-baseline justify-between gap-2">
                      <span className="font-mono text-xs text-ink/70">
                        {l.start}–{l.end}
                      </span>
                      {l.clash ? <span className="text-xs font-semibold text-danger-ink">Clash</span> : null}
                    </span>
                    <span className="block font-semibold">{l.class_name}</span>
                    <span className="block text-xs">{l.subject_name}</span>
                    {l.clash ? (
                      <span className="mt-0.5 block text-xs text-danger-ink">
                        You have another lesson at this time. Ask an admin to fix the timetable.
                      </span>
                    ) : null}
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
