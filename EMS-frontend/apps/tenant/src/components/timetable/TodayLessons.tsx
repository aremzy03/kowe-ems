"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui";
import { timetableApi, todayWeekday } from "@/lib/api/timetable";

type Row = { key: string; start: string; end: string; title: string; detail: string };

function List({ rows, href, empty }: { rows: Row[]; href: string; empty: string }) {
  return (
    <Card>
      <CardHeader className="flex items-center justify-between gap-2">
        <CardTitle as="h2">Today&apos;s lessons</CardTitle>
        <Link href={href} className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-1-ink underline-offset-2 hover:underline sm:min-h-0">
          Whole week
        </Link>
      </CardHeader>
      <CardBody>
        {rows.length === 0 ? (
          <p className="text-sm text-ink/70">{empty}</p>
        ) : (
          <ol className="divide-y divide-ink/15">
            {rows.map((r) => (
              <li key={r.key} className="flex items-baseline gap-3 py-1.5 text-sm">
                <span className="w-24 shrink-0 text-xs text-ink/70 font-mono">
                  {r.start}–{r.end}
                </span>
                <span className="font-semibold">{r.title}</span>
                <span className="text-ink/70">{r.detail}</span>
              </li>
            ))}
          </ol>
        )}
      </CardBody>
    </Card>
  );
}

/** Teacher Home: today's lessons across all classes (item 14d). Hidden until a timetable exists. */
export function TeacherToday() {
  const week = useQuery({ queryKey: ["timetable", "my-week"], queryFn: () => timetableApi.teacherWeek() });
  const today = todayWeekday();
  if (!week.data || week.data.total === 0) return null;
  const rows = week.data.lessons
    .filter((l) => l.weekday === today)
    .map((l, i) => ({ key: String(i), start: l.start, end: l.end, title: l.class_name, detail: l.subject_name }));
  return <List rows={rows} href="/teacher/timetable" empty={today ? "No lessons today." : "No lessons at the weekend."} />;
}

/** Parent Home: today's lessons for the selected child's class (item 14d). */
export function ChildToday({ childId, termId }: { childId: string; termId: string }) {
  const grid = useQuery({
    queryKey: ["timetable", "child", childId, termId],
    queryFn: () => timetableApi.grid({ student: childId, term: termId }),
    enabled: Boolean(childId && termId),
    retry: false,
  });
  const today = todayWeekday();
  if (!grid.data || grid.data.cells.length === 0) return null;
  const periods = new Map(grid.data.periods.map((p) => [p.id, p]));
  const rows = grid.data.cells
    .filter((c) => c.weekday === today)
    .map((c) => ({ c, p: periods.get(c.period)! }))
    .sort((a, b) => a.p.start.localeCompare(b.p.start))
    .map(({ c, p }) => ({ key: `${c.period}`, start: p.start, end: p.end, title: c.subject_name, detail: c.teacher_name }));
  return <List rows={rows} href="/parent/timetable" empty={today ? "No lessons today." : "No lessons at the weekend."} />;
}
