"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, CardBody, EmptyState, PageHeader } from "@/components/ui";
import { TeacherWeekView } from "@/components/timetable/TeacherWeekView";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { pdfName, timetableApi, todayWeekday } from "@/lib/api/timetable";

/** The teacher's own week across all their classes (item 14d). */
export default function TeacherTimetablePage() {
  const week = useQuery({ queryKey: ["timetable", "my-week"], queryFn: () => timetableApi.teacherWeek() });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const w = week.data;

  async function download() {
    if (!w) return;
    setBusy(true);
    setError(null);
    try {
      downloadBlob(await timetableApi.pdf({ term: w.term.id }), pdfName(w.teacher.name, w.term.session, w.term.name));
    } catch (err) {
      setError(formatApiError(err, "Download failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="My timetable"
        description={w ? `${w.term.session} · ${w.term.name} term · ${w.total} ${w.total === 1 ? "lesson" : "lessons"} a week` : "Your lessons this term"}
        actions={
          w && w.total ? (
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void download()}>
              {busy ? "Preparing…" : "Download PDF"}
            </Button>
          ) : null
        }
      />
      {week.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {week.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(week.error, "Could not load your timetable")}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}
      {w && w.total === 0 ? (
        <EmptyState headline="No timetable yet" body="Your lessons show here once the school builds this term's timetable." />
      ) : null}
      {w && w.total > 0 ? (
        <Card>
          <CardBody>
            <TeacherWeekView week={w} today={todayWeekday()} />
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
