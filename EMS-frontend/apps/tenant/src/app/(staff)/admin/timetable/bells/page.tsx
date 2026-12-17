"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  Input,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { formatApiError } from "@/lib/api/errors";
import { timetableApi, type BellPeriodRow, type BellScheduleRow, type BellSchedules } from "@/lib/api/timetable";

type Draft = { key: string; id?: string; name: string; periods: (BellPeriodRow & { key: number })[]; lessons: number };

let nextKey = 1;
const withKeys = (periods: BellPeriodRow[]) => periods.map((p) => ({ ...p, key: nextKey++ }));
const draftOf = (s: BellScheduleRow): Draft => ({
  key: s.id,
  id: s.id,
  name: s.name,
  periods: withKeys(s.periods),
  lessons: s.lessons,
});

/** Bell times per class level (item 14a). */
export default function BellTimesPage() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: ["timetable", "bells"], queryFn: () => timetableApi.schedules() });
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [levelError, setLevelError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (data.data) setDrafts(data.data.schedules.map(draftOf));
  }, [data.data]);

  const apply = (next: BellSchedules) => qc.setQueryData(["timetable", "bells"], next);

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body = {
        name: d.name.trim(),
        periods: d.periods.map((p) => ({ id: p.id, label: p.label.trim(), start: p.start, end: p.end, kind: p.kind })),
      };
      return d.id ? timetableApi.saveSchedule(d.id, body) : timetableApi.createSchedule(body);
    },
    onSuccess: (next, d) => {
      apply(next);
      setErrors((e) => ({ ...e, [d.key]: "" }));
      setToast(`${d.name.trim()} saved.`);
    },
    onError: (err, d) => setErrors((e) => ({ ...e, [d.key]: formatApiError(err, "Could not save") })),
  });

  const remove = useMutation({
    mutationFn: (d: Draft) => timetableApi.deleteSchedule(d.id!),
    onSuccess: (next, d) => {
      apply(next);
      setToast(`${d.name} deleted.`);
    },
    onError: (err, d) => setErrors((e) => ({ ...e, [d.key]: formatApiError(err, "Could not delete") })),
  });

  const move = useMutation({
    mutationFn: ({ level, schedule }: { level: string; schedule: string }) => timetableApi.setLevelSchedule(level, schedule),
    onSuccess: (next) => {
      apply(next);
      setLevelError(null);
      setToast("Bell times updated for that class level.");
    },
    onError: (err) => setLevelError(formatApiError(err, "Could not move the class level")),
  });

  const update = (key: string, fn: (d: Draft) => Draft) =>
    setDrafts((list) => list.map((d) => (d.key === key ? fn(d) : d)));

  function addSchedule() {
    const template = drafts[0];
    setDrafts((list) => [
      ...list,
      {
        key: `new-${nextKey++}`,
        name: "",
        lessons: 0,
        periods: withKeys((template?.periods ?? []).map(({ label, start, end, kind }) => ({ label, start, end, kind }))),
      },
    ]);
  }

  return (
    <div className="max-w-4xl space-y-6">
      <PageHeader
        title="Bell times"
        description="The periods each class level follows, Monday to Friday. Breaks show on timetables but take no lessons."
        actions={
          <Link href="/admin/timetable" className="text-sm font-semibold underline-offset-2 hover:underline">
            Back to the timetable
          </Link>
        }
      />
      {data.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}

      {drafts.map((d) => (
        <Card key={d.key}>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <Input
              aria-label="Schedule name"
              className="max-w-xs font-semibold"
              placeholder="e.g. Senior secondary"
              value={d.name}
              onChange={(e) => update(d.key, (x) => ({ ...x, name: e.target.value }))}
            />
            <p className="text-sm text-ink/70">
              {d.id
                ? `Used by ${data.data?.schedules.find((s) => s.id === d.id)?.class_levels.map((l) => l.name).join(", ") || "no class levels"}`
                : "New, not saved yet"}
            </p>
          </CardHeader>
          <CardBody className="space-y-3">
            {d.lessons > 0 ? (
              <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
                {d.lessons === 1 ? "1 lesson is" : `${d.lessons} lessons are`} placed on these times. Changing a time moves those lessons in every term.
              </p>
            ) : null}
            <Table bare>
              <THead>
                <TR>
                  <TH>Period</TH>
                  <TH>Starts</TH>
                  <TH>Ends</TH>
                  <TH>Type</TH>
                  <TH className="text-right">
                    <span className="sr-only">Remove</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {d.periods.map((p) => {
                  const set = (patch: Partial<BellPeriodRow>) =>
                    update(d.key, (x) => ({ ...x, periods: x.periods.map((q) => (q.key === p.key ? { ...q, ...patch } : q)) }));
                  return (
                    <TR key={p.key} className={p.kind === "break" ? "bg-paper-tint/60" : undefined}>
                      <TD className="w-32">
                        <Input aria-label="Period name" value={p.label} maxLength={30} onChange={(e) => set({ label: e.target.value })} />
                      </TD>
                      <TD className="w-36">
                        <Input aria-label={`${p.label} starts`} type="time" value={p.start} onChange={(e) => set({ start: e.target.value })} />
                      </TD>
                      <TD className="w-36">
                        <Input aria-label={`${p.label} ends`} type="time" value={p.end} onChange={(e) => set({ end: e.target.value })} />
                      </TD>
                      <TD className="w-36">
                        <Select
                          aria-label={`${p.label} type`}
                          value={p.kind}
                          onChange={(e) => set({ kind: e.target.value as BellPeriodRow["kind"] })}
                        >
                          <option value="lesson">Lesson</option>
                          <option value="break">Break</option>
                        </Select>
                      </TD>
                      <TD className="text-right">
                        {p.lessons ? (
                          <span className="text-xs text-ink/70">
                            {p.lessons} {p.lessons === 1 ? "lesson" : "lessons"}
                          </span>
                        ) : (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => update(d.key, (x) => ({ ...x, periods: x.periods.filter((q) => q.key !== p.key) }))}
                          >
                            Remove
                          </Button>
                        )}
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  const last = d.periods[d.periods.length - 1];
                  update(d.key, (x) => ({
                    ...x,
                    periods: [...x.periods, { key: nextKey++, label: "", start: last?.end ?? "08:00", end: "", kind: "lesson" }],
                  }));
                }}
              >
                Add period
              </Button>
              <Button size="sm" disabled={save.isPending || !d.name.trim()} onClick={() => save.mutate(d)}>
                Save {d.name.trim() || "schedule"}
              </Button>
              {d.id && (data.data?.schedules.length ?? 0) > 1 ? (
                <Button size="sm" variant="secondary" disabled={remove.isPending} onClick={() => remove.mutate(d)}>
                  Delete schedule
                </Button>
              ) : null}
              {!d.id ? (
                <Button size="sm" variant="ghost" onClick={() => setDrafts((list) => list.filter((x) => x.key !== d.key))}>
                  Cancel
                </Button>
              ) : null}
            </div>
            {errors[d.key] ? (
              <p role="alert" className="text-sm text-danger-ink">
                {errors[d.key]}
              </p>
            ) : null}
          </CardBody>
        </Card>
      ))}

      <Button variant="secondary" onClick={addSchedule}>
        Add bell times for another section
      </Button>

      {data.data && data.data.schedules.length > 1 ? (
        <Card>
          <CardHeader>
            <CardTitle>Which bell times each class level follows</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2">
            <ul className="divide-y divide-ink/15">
              {data.data.levels.map((level) => (
                <li key={level.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span className="font-medium">{level.name}</span>
                  <Select
                    aria-label={`Bell times for ${level.name}`}
                    className="max-w-xs"
                    value={level.schedule}
                    disabled={move.isPending}
                    onChange={(e) => move.mutate({ level: level.id, schedule: e.target.value })}
                  >
                    {data.data.schedules.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </Select>
                </li>
              ))}
            </ul>
            {levelError ? (
              <p role="alert" className="text-sm text-danger-ink">
                {levelError}
              </p>
            ) : null}
          </CardBody>
        </Card>
      ) : null}

      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
