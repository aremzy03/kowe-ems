"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Modal, Toast, SearchPicker } from "@/components/ui/client";
import { TeacherWeekView } from "@/components/timetable/TeacherWeekView";
import { TimetableGrid } from "@/components/timetable/TimetableGrid";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { pdfName, timetableApi, type CopyResult, type TimetableCell, type TimetableGrid as Grid } from "@/lib/api/timetable";
import { cn } from "@/lib/cn";

type Pick = { weekday: number; periodId: string; cell?: TimetableCell };

/** Build and check each class's timetable (item 14b–c). */
export default function AdminTimetablePage() {
  const qc = useQueryClient();
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const levels = useQuery({ queryKey: ["academics", "class-levels"], queryFn: () => academicsApi.classLevels.list() });
  const arms = useQuery({ queryKey: ["academics", "arms"], queryFn: () => academicsApi.arms.list() });

  const [termId, setTermId] = useState("");
  const [armId, setArmId] = useState("");
  const [view, setView] = useState<"classes" | "teachers">("classes");
  const [teacherId, setTeacherId] = useState("");
  const [pick, setPick] = useState<Pick | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [copied, setCopied] = useState<CopyResult | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const sortedTerms = useMemo(
    () => [...(terms.data ?? [])].sort((a, b) => (a.start_date ?? "").localeCompare(b.start_date ?? "")),
    [terms.data],
  );
  useEffect(() => {
    if (!termId && terms.data) setTermId(currentTerm(terms.data)?.id ?? sortedTerms[sortedTerms.length - 1]?.id ?? "");
  }, [terms.data, termId, sortedTerms]);
  const termIndex = sortedTerms.findIndex((t) => t.id === termId);
  const previousTerm = termIndex > 0 ? sortedTerms[termIndex - 1] : undefined;
  const termLabel = (id?: string) => {
    const t = sortedTerms.find((x) => x.id === id);
    return t ? `${t.session_name ?? ""} ${t.name} term`.trim() : "";
  };

  const levelName = useMemo(() => new Map((levels.data ?? []).map((l) => [l.id, l.name])), [levels.data]);
  const classes = useMemo(
    () =>
      (arms.data ?? [])
        .map((a) => ({ id: a.id, name: `${levelName.get(a.class_level) ?? ""} ${a.name}`.trim() }))
        .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })),
    [arms.data, levelName],
  );
  useEffect(() => {
    if (!armId && classes.length) setArmId(classes[0].id);
  }, [classes, armId]);

  const gridKey = ["timetable", "grid", termId, armId];
  const grid = useQuery({
    queryKey: gridKey,
    queryFn: () => timetableApi.grid({ term: termId, arm: armId }),
    enabled: Boolean(termId && armId && view === "classes"),
  });
  const teachers = useQuery({
    queryKey: ["timetable", "teachers", termId],
    queryFn: () => timetableApi.teachers(termId),
    enabled: Boolean(termId && view === "teachers"),
  });
  const week = useQuery({
    queryKey: ["timetable", "teacher-week", termId, teacherId],
    queryFn: () => timetableApi.teacherWeek({ term: termId, teacher: teacherId }),
    enabled: Boolean(termId && teacherId && view === "teachers"),
  });

  const setCell = useMutation({
    mutationFn: (subject: string | null) =>
      timetableApi.setCell({ term: termId, arm: armId, weekday: pick!.weekday, period: pick!.periodId, subject }),
    onSuccess: (next) => {
      qc.setQueryData(gridKey, next);
      void qc.invalidateQueries({ queryKey: ["timetable", "teachers"] });
      setPick(null);
      setPickError(null);
    },
    onError: (err) => setPickError(formatApiError(err, "Could not place the lesson")),
  });

  const target = useMutation({
    mutationFn: (body: { subject: string; periods_per_week: number | null }) =>
      timetableApi.setTarget({ class_level: grid.data!.class.class_level, ...body }),
    onSuccess: () => {
      setError(null);
      void qc.invalidateQueries({ queryKey: ["timetable", "grid"] });
    },
    onError: (err) => setError(formatApiError(err, "Could not save the target")),
  });

  const copy = useMutation({
    mutationFn: (one: boolean) =>
      timetableApi.copy({ source_term: previousTerm!.id, target_term: termId, arm: one ? armId : undefined }),
    onSuccess: (result) => {
      setCopied(result);
      setError(null);
      setToast(`Copied ${result.created} lessons from ${termLabel(previousTerm?.id)}.`);
      void qc.invalidateQueries({ queryKey: ["timetable"] });
    },
    onError: (err) => setError(formatApiError(err, "Could not copy")),
  });

  async function download(key: string, params: Parameters<typeof timetableApi.pdf>[0], name: string) {
    setBusy(key);
    setError(null);
    try {
      downloadBlob(await timetableApi.pdf(params), name);
    } catch (err) {
      setError(formatApiError(err, "Download failed"));
    } finally {
      setBusy(null);
    }
  }

  const g: Grid | undefined = grid.data;
  const pickedPeriod = g?.periods.find((p) => p.id === pick?.periodId);
  const pickedDay = g?.days.find((d) => d.n === pick?.weekday);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Timetable"
        description="Click a slot to place a subject. The teacher comes from Assignments, and a teacher can't be in two classes at once."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/admin/timetable/bells">
              <Button size="sm" variant="ghost">
                Bell times
              </Button>
            </Link>
            <Button
              size="sm"
              variant="secondary"
              disabled={!termId || busy === "all"}
              onClick={() => download("all", { term: termId, all: "1" }, pdfName("all-classes", termLabel(termId)))}
            >
              {busy === "all" ? "Preparing…" : "All classes (PDF)"}
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap items-end gap-3">
        <div>
          <Label htmlFor="tt-term">Term</Label>
          <Select id="tt-term" value={termId} onChange={(e) => setTermId(e.target.value)}>
            {[...sortedTerms].reverse().map((t) => (
              <option key={t.id} value={t.id}>
                {termLabel(t.id)}
                {t.is_active ? " (current)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex gap-2" role="tablist">
          {(["classes", "teachers"] as const).map((v) => (
            <Button key={v} role="tab" aria-selected={view === v} size="sm" variant={view === v ? "primary" : "ghost"} onClick={() => setView(v)}>
              {v === "classes" ? "Classes" : "Teachers"}
            </Button>
          ))}
        </div>
        {view === "classes" ? (
          <div>
            <Label htmlFor="tt-class">Class</Label>
            <SearchPicker
              id="tt-class"
              value={armId}
              onChange={setArmId}
              options={classes.map((c) => ({ id: c.id, label: c.name }))}
              placeholder="Type a class, e.g. JSS1"
            />
          </div>
        ) : null}
      </div>

      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}

      {copied && copied.skipped.length ? (
        <Card>
          <CardHeader className="flex items-center justify-between gap-2">
            <CardTitle>{copied.skipped.length} lessons were not copied</CardTitle>
            <Button size="sm" variant="ghost" onClick={() => setCopied(null)}>
              Dismiss
            </Button>
          </CardHeader>
          <CardBody>
            <ul className="space-y-1 text-sm">
              {copied.skipped.map((s, i) => (
                <li key={i}>
                  <span className="font-medium">
                    {s.class_name}, {s.day} {s.period}, {s.subject}:
                  </span>{" "}
                  {s.reason}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}

      {view === "classes" ? (
        !classes.length ? (
          <EmptyState headline="No classes yet" body="Add class levels and arms on the Academics page first." />
        ) : grid.isLoading ? (
          <p className="text-sm text-ink/70">Loading…</p>
        ) : grid.isError ? (
          <p role="alert" className="text-sm text-danger-ink">
            {formatApiError(grid.error, "Could not load the timetable")}
          </p>
        ) : g ? (
          <div className="grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
            <Card>
              <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>
                  {g.class.name}
                  <span className="ml-2 text-sm font-normal text-ink/70">{g.schedule ? `${g.schedule.name} bell times` : ""}</span>
                </CardTitle>
                <div className="flex flex-wrap gap-2">
                  {g.cells.length === 0 && previousTerm ? (
                    <>
                      <Button size="sm" disabled={copy.isPending} onClick={() => copy.mutate(false)}>
                        Copy all classes from {termLabel(previousTerm.id)}
                      </Button>
                      <Button size="sm" variant="ghost" disabled={copy.isPending} onClick={() => copy.mutate(true)}>
                        Copy {g.class.name} only
                      </Button>
                    </>
                  ) : null}
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={busy === "class"}
                    onClick={() => download("class", { term: termId, arm: armId }, pdfName(g.class.name, termLabel(termId)))}
                  >
                    {busy === "class" ? "Preparing…" : "PDF"}
                  </Button>
                </div>
              </CardHeader>
              <CardBody className="p-2 sm:p-4">
                {g.periods.length === 0 ? (
                  <p className="text-sm text-ink/70">
                    No bell times yet. <Link href="/admin/timetable/bells" className="underline">Set them up</Link>.
                  </p>
                ) : (
                  <TimetableGrid
                    grid={g}
                    onPick={(weekday, periodId, cell) => {
                      setPickError(null);
                      setPick({ weekday, periodId, cell });
                    }}
                  />
                )}
              </CardBody>
            </Card>

            <div className="space-y-4">
              {g.warnings.length ? (
                <Card className="bg-wash-warning">
                  <CardBody className="space-y-1 text-sm">
                    <p className="font-semibold">Check these</p>
                    <ul className="list-disc space-y-1 pl-5">
                      {g.warnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </CardBody>
                </Card>
              ) : null}
              <Card>
                <CardHeader>
                  <CardTitle>Lessons a week</CardTitle>
                </CardHeader>
                <CardBody className="p-0">
                  {g.subjects.length === 0 ? (
                    <p className="p-4 text-sm text-ink/70">
                      No subjects assigned to {g.class.name} this term.{" "}
                      <Link href="/admin/assignments" className="underline">
                        Assign teachers
                      </Link>{" "}
                      first.
                    </p>
                  ) : (
                    <Table bare>
                      <THead>
                        <TR>
                          <TH>Subject</TH>
                          <TH className="text-right">Placed</TH>
                          <TH className="text-right">Target</TH>
                        </TR>
                      </THead>
                      <TBody>
                        {g.subjects.map((s) => (
                          <TR key={s.subject}>
                            <TD>
                              <span className="font-medium">{s.name}</span>
                              <span className="block text-xs text-ink/70">{s.teacher_name}</span>
                            </TD>
                            <TD
                              className={cn(
                                "text-right",
                                s.target != null && s.placed !== s.target && "font-semibold text-accent-2-ink",
                              )}
                              style={{ fontFamily: "var(--font-mono)" }}
                            >
                              {s.placed}
                            </TD>
                            <TD className="w-20 text-right">
                              <Input
                                key={`${s.subject}-${s.target}`}
                                aria-label={`Lessons a week for ${s.name}`}
                                inputMode="numeric"
                                className="w-16 text-right"
                                defaultValue={s.target ?? ""}
                                placeholder="—"
                                onBlur={(e) => {
                                  const raw = e.target.value.trim();
                                  const next = raw === "" ? null : Number(raw);
                                  if (next === s.target) return;
                                  target.mutate({ subject: s.subject, periods_per_week: next });
                                }}
                              />
                            </TD>
                          </TR>
                        ))}
                      </TBody>
                    </Table>
                  )}
                </CardBody>
              </Card>
              <p className="text-xs text-ink/70">Targets apply to every arm of the class level, in every term.</p>
            </div>
          </div>
        ) : null
      ) : (
        <div className="space-y-4">
          <Card>
            <CardBody className="p-0">
              {teachers.isLoading ? (
                <p className="p-4 text-sm text-ink/70">Loading…</p>
              ) : !teachers.data?.teachers.length ? (
                <p className="p-4 text-sm text-ink/70">No teachers are assigned to subjects this term.</p>
              ) : (
                <Table bare>
                  <THead>
                    <TR>
                      <TH>Teacher</TH>
                      {teachers.data.days.map((d) => (
                        <TH key={d} className="text-right">
                          {d.slice(0, 3)}
                        </TH>
                      ))}
                      <TH className="text-right">Week</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {teachers.data.teachers.map((t) => (
                      <TR key={t.teacher} className={teacherId === t.teacher ? "bg-wash-info" : undefined}>
                        <TD>
                          <button type="button" className="font-medium underline-offset-2 hover:underline" onClick={() => setTeacherId(t.teacher)}>
                            {t.name}
                          </button>
                        </TD>
                        {t.per_day.map((n, i) => (
                          <TD
                            key={i}
                            className={cn("text-right", n > 6 && "font-bold text-danger-ink")}
                            style={{ fontFamily: "var(--font-mono)" }}
                          >
                            {n}
                          </TD>
                        ))}
                        <TD className="text-right font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
                          {t.total}
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardBody>
          </Card>
          {week.data ? (
            <Card>
              <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>{week.data.teacher.name}</CardTitle>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy === "teacher"}
                  onClick={() => download("teacher", { term: termId, teacher: teacherId }, pdfName(week.data!.teacher.name, termLabel(termId)))}
                >
                  {busy === "teacher" ? "Preparing…" : "PDF"}
                </Button>
              </CardHeader>
              <CardBody>
                <TeacherWeekView week={week.data} />
              </CardBody>
            </Card>
          ) : (
            <p className="text-sm text-ink/70">Pick a teacher to see their week. More than 6 lessons in a day shows in red.</p>
          )}
        </div>
      )}

      <Modal
        open={pick !== null && Boolean(g)}
        onClose={() => setPick(null)}
        title={`${g?.class.name ?? ""}, ${pickedDay?.name ?? ""} ${pickedPeriod?.label ?? ""} (${pickedPeriod?.start ?? ""}–${pickedPeriod?.end ?? ""})`}
        footer={
          <>
            {pick?.cell ? (
              <Button variant="secondary" disabled={setCell.isPending} onClick={() => setCell.mutate(null)}>
                Clear slot
              </Button>
            ) : null}
            <Button variant="ghost" onClick={() => setPick(null)}>
              Cancel
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {pick?.cell?.clash ? (
            <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-danger px-3 py-2 text-sm">{pick.cell.clash}</p>
          ) : null}
          {g?.subjects.length ? (
            <ul className="grid gap-2 sm:grid-cols-2">
              {g.subjects.map((s) => (
                <li key={s.subject}>
                  <button
                    type="button"
                    disabled={setCell.isPending}
                    onClick={() => setCell.mutate(s.subject)}
                    className={cn(
                      "w-full rounded-[var(--radius-nb-sm)] border px-3 py-2 text-left text-sm hover:border-ink",
                      pick?.cell?.subject === s.subject ? "border-ink bg-wash-info" : "border-ink/25 dark:border-ink/40 bg-paper-card",
                    )}
                  >
                    <span className="block font-semibold">{s.name}</span>
                    <span className="block text-xs text-ink/70">
                      {s.teacher_name} · {s.placed}
                      {s.target != null ? ` of ${s.target}` : ""} a week
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm">No subjects are assigned to this class this term.</p>
          )}
          {pickError ? (
            <p role="alert" className="text-sm text-danger-ink">
              {pickError}
            </p>
          ) : null}
        </div>
      </Modal>

      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
