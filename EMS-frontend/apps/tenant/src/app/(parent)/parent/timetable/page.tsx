"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, CardBody, EmptyState, PageHeader } from "@/components/ui";
import { TimetableGrid } from "@/components/timetable/TimetableGrid";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { pdfName, timetableApi, todayWeekday } from "@/lib/api/timetable";
import { useParentChildren } from "@/lib/parent/children";
import { useMediaQuery } from "@/lib/use-media-query";

/** The selected child's class timetable this term (item 14d). */
export default function ParentTimetablePage() {
  const { selected } = useParentChildren();
  const termId = selected?.currentTermId ?? "";
  const grid = useQuery({
    queryKey: ["timetable", "child", selected?.id, termId],
    queryFn: () => timetableApi.grid({ student: selected!.id, term: termId }),
    enabled: Boolean(selected?.id && termId),
    retry: false,
  });
  const phone = useMediaQuery("(max-width: 639px)");
  const today = todayWeekday();
  const [day, setDay] = useState<number>(today ?? 1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const g = grid.data;

  if (!selected) return <EmptyState headline="Select a child" body="Link a student to see their timetable." />;
  if (!termId) {
    return <EmptyState headline="Not in a class yet" body="The timetable shows once the school places your child in a class." />;
  }

  async function download() {
    if (!g || !selected) return;
    setBusy(true);
    setError(null);
    try {
      downloadBlob(
        await timetableApi.pdf({ student: selected.id, term: termId }),
        pdfName(g.class.name, g.term.session, g.term.name),
      );
    } catch (err) {
      setError(formatApiError(err, "Download failed"));
    } finally {
      setBusy(false);
    }
  }

  const periods = new Map((g?.periods ?? []).map((p) => [p.id, p]));
  const dayLessons = (g?.cells ?? [])
    .filter((c) => c.weekday === day)
    .map((c) => ({ c, p: periods.get(c.period)! }))
    .sort((a, b) => a.p.start.localeCompare(b.p.start));

  return (
    <div className="mx-auto w-full max-w-5xl space-y-4">
      <PageHeader
        title="Timetable"
        description={g ? `${selected.name} · ${g.class.name} · ${g.term.session} ${g.term.name} term` : selected.name}
        actions={
          g && g.cells.length ? (
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void download()}>
              {busy ? "Preparing…" : "Download PDF"}
            </Button>
          ) : null
        }
      />
      {grid.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {grid.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(grid.error, "Could not load the timetable")}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}
      {g && g.cells.length === 0 ? (
        <EmptyState headline="No timetable yet" body="It shows here once the school builds this term's timetable." />
      ) : null}
      {g && g.cells.length > 0 ? (
        phone ? (
          <Card>
            <CardBody className="space-y-3">
              <div className="flex gap-1" role="tablist" aria-label="Day">
                {g.days.map((d) => (
                  <Button
                    key={d.n}
                    role="tab"
                    aria-selected={day === d.n}
                    size="sm"
                    variant={day === d.n ? "primary" : "ghost"}
                    onClick={() => setDay(d.n)}
                  >
                    {d.name.slice(0, 3)}
                  </Button>
                ))}
              </div>
              {dayLessons.length === 0 ? (
                <p className="text-sm text-ink/70">No lessons.</p>
              ) : (
                <ol className="divide-y divide-ink/15">
                  {dayLessons.map(({ c, p }) => (
                    <li key={c.period} className="flex items-baseline gap-3 py-2 text-sm">
                      <span className="w-24 shrink-0 text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                        {p.start}–{p.end}
                      </span>
                      <span>
                        <span className="block font-semibold">{c.subject_name}</span>
                        <span className="block text-xs text-ink/70">{c.teacher_name}</span>
                      </span>
                    </li>
                  ))}
                </ol>
              )}
            </CardBody>
          </Card>
        ) : (
          <Card>
            <CardBody className="p-2 sm:p-4">
              <TimetableGrid grid={g} today={today} />
            </CardBody>
          </Card>
        )
      ) : null}
    </div>
  );
}
