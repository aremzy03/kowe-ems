"use client";

import Link from "next/link";
import { ExportButton } from "@/components/exports/ExportButton";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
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
import {
  academicsApi,
  currentTerm,
  type Arm,
  type ClassLevel,
  type Term,
} from "@/lib/api/academics";
import { assessmentApi, downloadBlob } from "@/lib/api/assessment";
import { classHref } from "@/lib/api/classes";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";

type PublishResult = Awaited<ReturnType<typeof assessmentApi.publish>>;

function plural(count: number, singular: string, pluralForm = `${singular}s`) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

function describePublish(result: PublishResult): string[] {
  const lines: string[] = [];
  if (result.newly_published_count === 0) {
    lines.push(
      `Results were already published. ${plural(result.published_count, "student summary", "student summaries")} ${result.published_count === 1 ? "is" : "are"} on record, and nothing new was released.`,
    );
  } else if (result.newly_published_count === result.published_count) {
    lines.push(
      `Results published. ${plural(result.newly_published_count, "student summary", "student summaries")} ${result.newly_published_count === 1 ? "was" : "were"} released just now. Parents can open results and the report card.`,
    );
  } else {
    lines.push(
      `Results published. ${plural(result.newly_published_count, "student summary", "student summaries")} ${result.newly_published_count === 1 ? "was" : "were"} released just now. ${plural(result.published_count, "summary", "summaries")} ${result.published_count === 1 ? "is" : "are"} published in total.`,
    );
  }
  if (result.students_without_summary > 0) {
    const missing = result.students_without_summary;
    lines.push(
      `${plural(missing, "enrolled student")} ${missing === 1 ? "has" : "have"} no result summary, so ${missing === 1 ? "that student stays" : "they stay"} unpublished until this class is recomputed.`,
    );
  }
  const when = new Date(result.published_at);
  if (!Number.isNaN(when.getTime())) {
    lines.push(
      `Marked published ${new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(when)}.`,
    );
  }
  return lines;
}

function publishErrorMessage(err: unknown): string {
  if (!(err instanceof ApiRequestError)) {
    return err instanceof Error ? err.message : "Publish failed";
  }
  const mapped = mapDrfErrors(err.data);
  if (mapped.form) return mapped.form;
  const fieldText = Object.values(mapped.fields).filter(Boolean).join(" ");
  if (fieldText) return fieldText;
  return err.message;
}

type BroadsheetPayload = {
  columns: { key: string; label: string; kind: string }[];
  rows: { student: string; student_name: string; admission_number: string; cells: Record<string, unknown> }[];
};

function cellText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object" && value !== null && "score" in value) {
    return cellText((value as { score: unknown }).score);
  }
  return String(value);
}

export default function AdminPublishResultsPage() {
  const queryClient = useQueryClient();
  const levels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: () => academicsApi.classLevels.list(),
  });
  const arms = useQuery({
    queryKey: ["academics", "arms"],
    queryFn: () => academicsApi.arms.list(),
  });
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const sessions = useQuery({
    queryKey: ["academics", "sessions"],
    queryFn: () => academicsApi.sessions.list(),
  });

  const [classLevel, setClassLevel] = useState("");
  const [arm, setArm] = useState("");
  const [term, setTerm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [confirmUnpublish, setConfirmUnpublish] = useState(false);
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);
  const [confirmMissing, setConfirmMissing] = useState(false);
  const [showBroadsheet, setShowBroadsheet] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);

  // A link from a class page opens on that class, arm and term.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const level = params.get("class_level");
    if (!level) return;
    setClassLevel(level);
    setArm(params.get("arm") ?? "");
    const linkedTerm = params.get("term");
    if (linkedTerm) setTerm(linkedTerm);
  }, []);

  // Default to the current term.
  useEffect(() => {
    if (term || !terms.data?.length) return;
    const cur = currentTerm(terms.data);
    if (cur) setTerm((chosen) => chosen || cur.id);
  }, [terms.data, term]);

  const levelOptions = useMemo(() => {
    return [...(levels.data ?? [])].sort((a: ClassLevel, b: ClassLevel) => {
      const byOrder = (a.order ?? 0) - (b.order ?? 0);
      if (byOrder !== 0) return byOrder;
      return a.name.localeCompare(b.name);
    });
  }, [levels.data]);

  const armOptions = useMemo(() => {
    return (arms.data ?? [])
      .filter((item: Arm) => item.class_level === classLevel)
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [arms.data, classLevel]);

  // A class with one arm needs no second choice.
  useEffect(() => {
    if (classLevel && !arm && armOptions.length === 1) setArm(armOptions[0].id);
  }, [classLevel, arm, armOptions]);

  const sessionNames = useMemo(() => {
    return new Map((sessions.data ?? []).map((session) => [session.id, session.name]));
  }, [sessions.data]);

  const catalogError = levels.error ?? arms.error ?? terms.error;
  const catalogsLoading = levels.isLoading || arms.isLoading || terms.isLoading;
  const ready = Boolean(classLevel && arm && term);
  const scope = { class_level: classLevel, arm, term };

  const status = useQuery({
    queryKey: ["assessment", "class-results", classLevel, arm, term],
    queryFn: () => assessmentApi.classResults(scope),
    enabled: ready,
  });
  const broadsheet = useQuery({
    queryKey: ["assessment", "broadsheet", classLevel, arm, term],
    queryFn: () => assessmentApi.broadsheet(scope) as Promise<BroadsheetPayload>,
    enabled: ready && showBroadsheet,
  });

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["assessment"] });
  }

  const publish = useMutation({
    mutationFn: (allowMissingMarks: boolean) =>
      assessmentApi.publish({ ...scope, allow_missing_marks: allowMissingMarks }),
    onMutate: () => {
      setError(null);
      setResult(null);
    },
    onSuccess: (data) => {
      setConfirmMissing(false);
      setResult(data);
      refresh();
    },
    onError: (err) => {
      setConfirmMissing(false);
      // Marks were added or removed since the page loaded: refresh the list.
      if (err instanceof ApiRequestError && (err.data as { code?: string } | null)?.code === "missing_marks") {
        refresh();
      }
      setError(publishErrorMessage(err));
    },
  });

  function startPublish() {
    if ((data?.missing_marks?.missing_scores ?? 0) > 0) setConfirmMissing(true);
    else publish.mutate(false);
  }

  const recompute = useMutation({
    mutationFn: () => assessmentApi.recompute(scope),
    onMutate: () => setError(null),
    onSuccess: () => {
      setToast("Results recomputed: averages and positions are up to date.");
      refresh();
    },
    onError: (err) => setError(publishErrorMessage(err)),
  });

  const unpublish = useMutation({
    mutationFn: () => assessmentApi.unpublish(scope),
    onMutate: () => setError(null),
    onSuccess: (data) => {
      setConfirmUnpublish(false);
      setResult(null);
      setToast(`Unpublished ${data.unpublished_count} result(s). Teachers can correct scores now.`);
      refresh();
    },
    onError: (err) => {
      setConfirmUnpublish(false);
      setError(publishErrorMessage(err));
    },
  });

  const regenerate = useMutation({
    mutationFn: () => assessmentApi.regenerateReportCards(scope),
    onMutate: () => setError(null),
    onSuccess: (data) => {
      setConfirmRegenerate(false);
      setToast(
        `Rebuilding ${plural(data.queued, "report card")}. Parents keep the current copy until the new one is ready.`,
      );
    },
    onError: (err) => {
      setConfirmRegenerate(false);
      setError(publishErrorMessage(err));
    },
  });

  async function downloadReportCard(studentId: string, label: string) {
    setDownloading(studentId);
    setError(null);
    try {
      const blob = await assessmentApi.reportCardPdf(studentId, term);
      downloadBlob(blob, `report-card-${label}.pdf`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Report card download failed");
    } finally {
      setDownloading(null);
    }
  }

  function onClassLevelChange(next: string) {
    setClassLevel(next);
    setArm("");
    setResult(null);
  }

  const data = status.data;
  const anyPublished = (data?.published_count ?? 0) > 0;
  const busy =
    publish.isPending || recompute.isPending || unpublish.isPending || regenerate.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Results"
        description="Compute, review and release a class's term results. Parents see scores and report cards only after publishing."
      />

      {catalogError ? (
        <p className="text-sm text-danger-ink">
          {catalogError instanceof Error ? catalogError.message : "Could not load classes and terms."}
        </p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Class, arm, and term</CardTitle>
        </CardHeader>
        <CardBody>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <Label htmlFor="publish-class-level">Class level</Label>
              <SearchPicker
                id="publish-class-level"
                value={classLevel}
                loading={catalogsLoading}
                onChange={onClassLevelChange}
                options={levelOptions.map((level) => ({ id: level.id, label: level.name }))}
                placeholder="Type a class, e.g. JSS1"
              />
            </div>
            <div>
              <Label htmlFor="publish-arm">Arm</Label>
              <Select
                id="publish-arm"
                value={arm}
                disabled={!classLevel || catalogsLoading}
                onChange={(event) => {
                  setArm(event.target.value);
                  setResult(null);
                }}
              >
                <option value="">{classLevel ? "Select arm" : "Select a class level first"}</option>
                {armOptions.map((item) => (
                  <option key={item.id} value={item.id}>{item.name}</option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="publish-term">Term</Label>
              <Select
                id="publish-term"
                value={term}
                disabled={catalogsLoading}
                onChange={(event) => {
                  setTerm(event.target.value);
                  setResult(null);
                }}
              >
                <option value="">{catalogsLoading ? "Loading…" : "Select term"}</option>
                {(terms.data ?? []).map((item: Term) => {
                  const sessionName = sessionNames.get(item.session);
                  return (
                    <option key={item.id} value={item.id}>
                      {sessionName ? `${item.name} · ${sessionName}` : item.name}
                      {item.is_active ? " (current)" : ""}
                    </option>
                  );
                })}
              </Select>
            </div>
          </div>
          {classLevel ? (
            <p className="mt-3 text-sm">
              <Link
                href={classHref(classLevel, { term, arm })}
                className="font-medium underline underline-offset-2"
              >
                Open the class page
              </Link>
            </p>
          ) : null}
        </CardBody>
      </Card>

      {error ? <p className="text-sm text-danger-ink">{error}</p> : null}

      {ready && status.isLoading ? <p className="text-sm text-ink/70">Loading class results…</p> : null}
      {status.isError ? (
        <p className="text-sm text-danger-ink">{publishErrorMessage(status.error)}</p>
      ) : null}

      {data ? (
        <Card>
          <CardBody className="space-y-4">
            <div className="grid grid-cols-3 gap-3 text-sm">
              {(
                [
                  ["Students", data.student_count],
                  ["Results computed", data.with_summary],
                  ["Published", data.published_count],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 p-3">
                  <p className="text-xs text-ink/70">{label}</p>
                  <p className="text-xl font-bold" style={{ fontFamily: "var(--font-mono)" }}>{value}</p>
                </div>
              ))}
            </div>

            {data.missing_marks?.missing_scores ? (
              <div className="rounded-md border-2 border-ink bg-wash-warning p-3 text-sm" role="status">
                <p className="font-semibold">
                  {plural(data.missing_marks.missing_scores, "mark")} still missing for{" "}
                  {plural(data.missing_marks.students_affected, "student")}
                </p>
                <ul className="mt-1 list-disc pl-5">
                  {data.missing_marks.subjects.map((subject) => (
                    <li key={subject.subject}>
                      {subject.unmarked
                        ? `${subject.subject_name}: no marks entered yet`
                        : `${subject.subject_name}: ${plural(subject.missing_scores, "score")} missing (${plural(subject.students_missing, "student")})`}
                    </li>
                  ))}
                </ul>
                <p className="mt-1 text-ink/75">
                  A subject with no marks at all shows as &ldquo;Not assessed&rdquo; and is left out of
                  the average. A missing score in a partly marked subject counts as 0. Ask the teachers
                  to finish, then recompute.
                </p>
              </div>
            ) : null}

            {data.subjects_ready && data.subjects_ready.length > 0 ? (
              <div className="text-sm">
                <p className="font-semibold">
                  Teachers&apos; sign-off:{" "}
                  {data.subjects_ready.filter((s) => s.is_ready).length} of {data.subjects_ready.length} subjects
                  marked ready for review
                </p>
                <ul className="mt-1 grid gap-x-6 gap-y-1 sm:grid-cols-2">
                  {data.subjects_ready.map((s) => (
                    <li key={s.subject} className="flex justify-between gap-2">
                      <span>
                        {s.subject_name}
                        {s.teachers.length ? (
                          <span className="text-ink/70"> · {s.teachers.join(", ")}</span>
                        ) : null}
                      </span>
                      <span className={s.is_ready ? "font-medium text-success" : "text-ink/70"}>
                        {s.is_ready && s.ready_at
                          ? `Ready ${new Date(s.ready_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`
                          : "Not yet"}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={busy || anyPublished || data.student_count === 0}
                onClick={() => recompute.mutate()}
              >
                {recompute.isPending ? "Recomputing…" : "Recompute"}
              </Button>
              <Button
                size="sm"
                disabled={busy || data.with_summary === 0 || data.published_count === data.with_summary}
                onClick={startPublish}
              >
                {publish.isPending ? "Publishing…" : "Publish"}
              </Button>
              <Button
                variant="destructive"
                size="sm"
                disabled={busy || !anyPublished}
                onClick={() => setConfirmUnpublish(true)}
              >
                Unpublish
              </Button>
              {anyPublished ? (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={busy}
                  onClick={() => setConfirmRegenerate(true)}
                >
                  {regenerate.isPending ? "Regenerating…" : "Regenerate report cards"}
                </Button>
              ) : null}
              <Button variant="ghost" size="sm" onClick={() => setShowBroadsheet((v) => !v)}>
                {showBroadsheet ? "Hide broadsheet" : "Show broadsheet"}
              </Button>
              <ExportButton
                kind="classResults"
                name={`results-${data.class_level_name}-${data.arm_name}-${data.session_name}-${data.term_name}-term`}
                params={scope}
                disabled={data.student_count === 0}
              />
            </div>
            <p className="text-xs text-ink/70">
              {anyPublished
                ? "Published results are locked: scores, recompute and teacher remarks are blocked until you unpublish."
                : data.with_summary < data.student_count
                  ? "Recompute after teachers finish entering marks to calculate averages and positions for every student."
                  : "Review the list below, then publish. Parents are notified by email and WhatsApp."}
            </p>
          </CardBody>
        </Card>
      ) : null}

      {result ? (
        <Card>
          <CardHeader>
            <CardTitle>Publish result</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2 text-sm">
            {describePublish(result).map((line) => (
              <p key={line}>{line}</p>
            ))}
          </CardBody>
        </Card>
      ) : null}

      {data && data.rows.length ? (
        <Card>
          <CardHeader>
            <CardTitle>
              {data.class_level_name} {data.arm_name} · {data.term_name} term
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <Table>
              <THead>
                <TR>
                  <TH>Pos.</TH>
                  <TH>Student</TH>
                  <TH className="text-right">Average</TH>
                  <TH>Status</TH>
                  <TH>Remarks</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {data.rows.map((row) => (
                  <TR key={row.student}>
                    <TD style={{ fontFamily: "var(--font-mono)" }}>{row.class_position ?? "—"}</TD>
                    <TD>
                      <Link href={`/admin/students/${row.student}`} className="font-medium underline-offset-2 hover:underline">
                        {row.student_name}
                      </Link>
                      <div className="text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                        {row.admission_number}
                      </div>
                    </TD>
                    <TD className="text-right" style={{ fontFamily: "var(--font-mono)" }}>
                      {row.overall_average ?? "—"}
                    </TD>
                    <TD>
                      {!row.has_summary ? (
                        <Badge variant="warning">Not computed</Badge>
                      ) : row.is_published ? (
                        <Badge variant="success">Published</Badge>
                      ) : (
                        <Badge variant="info">Draft</Badge>
                      )}
                      {row.missing_marks ? (
                        <span className="mt-1 block text-xs text-danger-ink">
                          {plural(row.missing_marks, "mark")} missing
                        </span>
                      ) : null}
                    </TD>
                    <TD className="text-xs text-ink/70">
                      {[row.has_teacher_remark ? "Teacher" : null, row.has_admin_remark ? "Principal" : null]
                        .filter(Boolean)
                        .join(" · ") || "—"}
                    </TD>
                    <TD className="text-right">
                      {row.has_summary ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={downloading === row.student}
                          onClick={() => downloadReportCard(row.student, row.admission_number)}
                        >
                          {downloading === row.student ? "Preparing…" : "Report card"}
                        </Button>
                      ) : null}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardBody>
        </Card>
      ) : data ? (
        <p className="text-sm text-ink/70">No students are enrolled in this class for the term.</p>
      ) : null}

      {showBroadsheet && ready ? (
        <Card>
          <CardHeader>
            <CardTitle>Broadsheet</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            {broadsheet.isLoading ? (
              <p className="p-4 text-sm text-ink/70">Loading broadsheet…</p>
            ) : broadsheet.isError ? (
              <p className="p-4 text-sm text-danger-ink">{publishErrorMessage(broadsheet.error)}</p>
            ) : broadsheet.data && broadsheet.data.columns.length ? (
              <Table>
                <THead>
                  <TR>
                    <TH>Student</TH>
                    {broadsheet.data.columns.map((col) => (
                      <TH key={col.key} className={col.kind === "subject_total" ? "text-right font-bold" : "text-right"}>
                        {col.label}
                      </TH>
                    ))}
                  </TR>
                </THead>
                <TBody>
                  {broadsheet.data.rows.map((row) => (
                    <TR key={row.student}>
                      <TD className="whitespace-nowrap">{row.student_name}</TD>
                      {broadsheet.data!.columns.map((col) => (
                        <TD key={col.key} className="text-right" style={{ fontFamily: "var(--font-mono)" }}>
                          {cellText(row.cells[col.key])}
                        </TD>
                      ))}
                    </TR>
                  ))}
                </TBody>
              </Table>
            ) : (
              <p className="p-4 text-sm text-ink/70">No assessment scheme or scores for this class yet.</p>
            )}
          </CardBody>
        </Card>
      ) : null}

      <Modal
        open={confirmUnpublish}
        onClose={() => !unpublish.isPending && setConfirmUnpublish(false)}
        title="Unpublish results"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setConfirmUnpublish(false)} disabled={unpublish.isPending}>
              Cancel
            </Button>
            <Button variant="destructive" size="sm" onClick={() => unpublish.mutate()} disabled={unpublish.isPending}>
              {unpublish.isPending ? "Unpublishing…" : "Unpublish"}
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-sm">
          <p>
            Parents of {data?.class_level_name} {data?.arm_name} stop seeing these results and report
            cards until you publish again.
          </p>
          <p className="text-ink/70">
            Teachers can then correct scores; recompute before publishing again. Publishing again
            notifies parents again.
          </p>
        </div>
      </Modal>

      <Modal
        open={confirmRegenerate}
        onClose={() => !regenerate.isPending && setConfirmRegenerate(false)}
        title="Regenerate report cards"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setConfirmRegenerate(false)}
              disabled={regenerate.isPending}
            >
              Cancel
            </Button>
            <Button size="sm" onClick={() => regenerate.mutate()} disabled={regenerate.isPending}>
              {regenerate.isPending ? "Regenerating…" : "Regenerate"}
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-sm">
          <p>
            Report cards for {data?.class_level_name} {data?.arm_name} will be rebuilt with the
            latest attendance and school details. Parents keep seeing the old copy until the new
            one is ready.
          </p>
          <p className="text-ink/70">
            Use this after correcting attendance. Remark and school profile changes rebuild cards
            on their own.
          </p>
        </div>
      </Modal>

      <Modal
        open={confirmMissing}
        onClose={() => !publish.isPending && setConfirmMissing(false)}
        title="Publish with missing marks?"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setConfirmMissing(false)} disabled={publish.isPending}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => publish.mutate(true)} disabled={publish.isPending}>
              {publish.isPending ? "Publishing…" : "Publish anyway"}
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-sm">
          <p>{data?.missing_marks?.message}</p>
          <p className="text-ink/70">
            Parents will see unmarked subjects as &ldquo;Not assessed&rdquo;, and a missing score in a
            partly marked subject as 0. Make sure you recomputed after the last marks were entered.
          </p>
        </div>
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
