"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
} from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Toast, SearchPicker } from "@/components/ui/client";
import {
  academicsApi,
  type ClassSubjectAssignment,
} from "@/lib/api/academics";
import { assessmentApi, type AssessmentComponent } from "@/lib/api/assessment";
import { formatApiError, partialBulkFailureMessage } from "@/lib/api/errors";
import { useMediaQuery } from "@/lib/use-media-query";
import { confirmDiscard, useUnsavedChanges } from "@/lib/unsaved-changes";

type SchemeComponent = AssessmentComponent & {
  weight_percentage?: string | number;
};

type BroadsheetRow = {
  student: string;
  student_name: string;
  admission_number?: string;
  cells?: Record<string, string | number | null>;
};

type BroadsheetPayload = {
  rows?: BroadsheetRow[];
  is_published?: boolean;
  class_level_name?: string;
  arm_name?: string;
};

const SCORE_PATTERN = /^\d+(\.\d{1,2})?$/;

function assignmentLabel(assignment: ClassSubjectAssignment): string {
  const subject = assignment.subject_name || assignment.subject;
  const level = assignment.class_level_name || assignment.class_level;
  const arm = assignment.arm_name || "";
  const term = assignment.term_name || assignment.term;
  return [subject, [level, arm].filter(Boolean).join(" "), term].join(" · ");
}

/** "80.00" → "80", "70.50" → "70.5"; anything else as it came. */
function plainNumber(value: string | number | null | undefined): string {
  if (value == null) return "";
  const text = String(value).trim();
  const n = Number(text);
  return text !== "" && Number.isFinite(n) ? String(n) : text;
}

function componentMeta(component: SchemeComponent): string {
  const weight = plainNumber(component.weight_percentage);
  const max = plainNumber(component.max_score);
  const parts: string[] = [];
  if (weight) parts.push(`${weight}%`);
  if (max) parts.push(`out of ${max}`);
  return parts.join(" · ");
}

function cellKey(studentId: string, componentId: string): string {
  return `${studentId}:${componentId}`;
}

/** Why a typed score can't be saved, or null when it can (blank = skipped). */
function scoreError(raw: string, component: SchemeComponent): string | null {
  const value = raw.trim();
  if (!value) return null;
  if (!SCORE_PATTERN.test(value)) return "Numbers only, up to 2 decimals";
  const max = Number(component.max_score);
  if (Number.isFinite(max) && Number(value) > max) return `Max is ${max}`;
  return null;
}

/** True when a typed score differs from the saved one ("80" matches "80.00"). */
function scoreChanged(typed: string, saved: string): boolean {
  const a = typed.trim();
  const b = saved.trim();
  if (!a || a === b) return false;
  return !(b !== "" && Number(a) === Number(b));
}

/** Sticky first column so names stay put while scores scroll (item 11h). */
const STICKY = "sticky left-0 z-10 bg-paper-card";

function MarksGrid({ assignment }: { assignment: ClassSubjectAssignment }) {
  const qc = useQueryClient();
  const phone = useMediaQuery("(max-width: 639px)");
  const formRef = useRef<HTMLFormElement>(null);
  const components = useQuery({
    queryKey: [
      "assessment",
      "my-components",
      assignment.subject,
      assignment.class_level,
      assignment.term,
    ],
    queryFn: () =>
      assessmentApi.myComponents({
        subject: assignment.subject,
        class_level: assignment.class_level,
        term: assignment.term,
      }),
  });
  // Enrollment list is admin-only. Broadsheet rows are the enrolled students
  // for this class, arm, term, and subject.
  const sheet = useQuery({
    queryKey: [
      "assessment",
      "broadsheet",
      assignment.class_level,
      assignment.arm,
      assignment.term,
      assignment.subject,
    ],
    queryFn: async () => {
      const data = await assessmentApi.broadsheet({
        class_level: assignment.class_level,
        arm: assignment.arm,
        term: assignment.term,
        subject: assignment.subject,
      });
      return data as BroadsheetPayload;
    },
  });
  const progress = useQuery({
    queryKey: ["assessment", "my-progress", assignment.term],
    queryFn: () => assessmentApi.myProgress(assignment.term),
  });
  const mine = progress.data?.assignments.find((a) => a.assignment === assignment.id);

  const scheme = useMemo(
    () => (components.data ?? []) as SchemeComponent[],
    [components.data],
  );
  const rows = useMemo(() => sheet.data?.rows ?? [], [sheet.data]);
  const locked = Boolean(sheet.data?.is_published);
  const className = [sheet.data?.class_level_name, sheet.data?.arm_name].filter(Boolean).join(" ") || "this class";
  const [scores, setScores] = useState<Record<string, string>>({});
  // What the server holds, to tell typed-but-unsaved scores apart.
  const [saved, setSaved] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const seeded = useRef(false);

  useEffect(() => {
    if (seeded.current || !sheet.isSuccess || !components.isSuccess) return;
    const next: Record<string, string> = {};
    for (const row of sheet.data?.rows ?? []) {
      for (const component of components.data ?? []) {
        const raw = row.cells?.[`comp_${component.id}`];
        if (raw != null && String(raw).trim() !== "") {
          next[cellKey(row.student, component.id)] = plainNumber(raw);
        }
      }
    }
    setScores(next);
    setSaved(next);
    seeded.current = true;
  }, [sheet.isSuccess, sheet.data, components.isSuccess, components.data]);

  const { filledCount, cellErrors } = useMemo(() => {
    let count = 0;
    const errors: Record<string, string> = {};
    for (const row of rows) {
      for (const component of scheme) {
        const key = cellKey(row.student, component.id);
        const raw = scores[key] ?? "";
        const problem = scoreError(raw, component);
        if (problem) errors[key] = problem;
        else if (raw.trim()) count += 1;
      }
    }
    return { filledCount: count, cellErrors: errors };
  }, [rows, scheme, scores]);
  const invalidCount = Object.keys(cellErrors).length;
  // Cleared cells don't count: blanks are never sent, so nothing would be lost.
  const dirty = Object.entries(scores).some(([key, raw]) => scoreChanged(raw, saved[key] ?? ""));
  useUnsavedChanges(dirty && !locked, "scores");

  const save = useMutation({
    mutationFn: (entries: {
      student_id: string;
      assessment_component_id: string;
      score: string;
    }[]) => assessmentApi.bulkUpsertScores({ entries }),
    onSuccess: (data, entries) => {
      void qc.invalidateQueries({ queryKey: ["assessment", "broadsheet"] });
      void qc.invalidateQueries({ queryKey: ["assessment", "my-progress"] });
      const partial = partialBulkFailureMessage(data);
      if (partial) {
        setError(partial);
        return;
      }
      setSaved((current) => {
        const next = { ...current };
        for (const e of entries) next[cellKey(e.student_id, e.assessment_component_id)] = e.score;
        return next;
      });
      setError(null);
      setToast("Scores saved.");
    },
    onError: (err) => {
      setError(formatApiError(err, "Save failed"));
    },
  });

  const scope = {
    subject: assignment.subject,
    class_level: assignment.class_level,
    arm: assignment.arm,
    term: assignment.term,
  };
  const ready = useMutation({
    mutationFn: (on: boolean) => (on ? assessmentApi.markReady(scope) : assessmentApi.unmarkReady(scope)),
    onSuccess: (_data, on) => {
      void qc.invalidateQueries({ queryKey: ["assessment", "my-progress"] });
      setToast(on ? "Marked as ready. Your admin can see it." : "Taken back. Not ready yet.");
    },
    onError: (err) => setError(formatApiError(err, "Could not update")),
  });

  function submit() {
    const entries: {
      student_id: string;
      assessment_component_id: string;
      score: string;
    }[] = [];
    for (const row of rows) {
      for (const component of scheme) {
        const raw = (scores[cellKey(row.student, component.id)] ?? "").trim();
        if (!raw) continue;
        const problem = scoreError(raw, component);
        if (problem) {
          setError(`${row.student_name}, ${component.name}: ${problem}.`);
          return;
        }
        entries.push({
          student_id: row.student,
          assessment_component_id: component.id,
          score: raw,
        });
      }
    }
    if (!entries.length) {
      setError("Enter at least one score.");
      return;
    }
    setError(null);
    save.mutate(entries);
  }

  function focusCell(rowIndex: number, compIndex: number) {
    const el = formRef.current?.querySelector<HTMLInputElement>(`[data-cell="${rowIndex}:${compIndex}"]`);
    if (el) {
      el.focus();
      el.select();
    }
  }

  /** Enter moves down the column, like a spreadsheet (item 11i). */
  function onKeyDown(event: KeyboardEvent<HTMLInputElement>, rowIndex: number, compIndex: number) {
    if (event.key !== "Enter") return;
    event.preventDefault();
    focusCell(event.shiftKey ? rowIndex - 1 : rowIndex + 1, compIndex);
  }

  /** Paste a column (or block) copied from Excel, starting at this cell (item 11i). */
  function onPaste(event: ClipboardEvent<HTMLInputElement>, rowIndex: number, compIndex: number) {
    const text = event.clipboardData.getData("text/plain");
    if (!/[\t\n]/.test(text.trim())) return;
    event.preventDefault();
    const lines = text.replace(/\r/g, "").replace(/\n+$/, "").split("\n");
    setScores((current) => {
      const next = { ...current };
      lines.forEach((line, i) => {
        const row = rows[rowIndex + i];
        if (!row) return;
        line.split("\t").forEach((value, j) => {
          const component = scheme[compIndex + j];
          if (!component) return;
          next[cellKey(row.student, component.id)] = value.trim();
        });
      });
      return next;
    });
    const filled = Math.min(lines.length, rows.length - rowIndex);
    setToast(`Pasted ${filled} ${filled === 1 ? "row" : "rows"}. Check them, then submit.`);
  }

  function scoreInput(row: BroadsheetRow, component: SchemeComponent, rowIndex: number, compIndex: number) {
    const key = cellKey(row.student, component.id);
    const problem = cellErrors[key];
    const errorId = `score-error-${key}`;
    return (
      <>
        <Input
          aria-label={`${row.student_name} ${component.name}`}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? errorId : undefined}
          data-cell={`${rowIndex}:${compIndex}`}
          inputMode="decimal"
          enterKeyHint="next"
          autoComplete="off"
          readOnly={locked}
          value={scores[key] ?? ""}
          onChange={(event) =>
            setScores((current) => ({
              ...current,
              [key]: event.target.value,
            }))
          }
          onKeyDown={(event) => onKeyDown(event, rowIndex, compIndex)}
          onPaste={(event) => onPaste(event, rowIndex, compIndex)}
          className="py-1.5 text-sm read-only:bg-ink/5 read-only:text-ink/70 aria-invalid:border-2 aria-invalid:border-danger aria-invalid:bg-wash-danger"
          style={{ fontFamily: "var(--font-mono)" }}
        />
        {problem ? (
          <span id={errorId} className="mt-1 block text-xs text-danger-ink">
            {problem}
          </span>
        ) : null}
      </>
    );
  }

  const loading = components.isLoading || sheet.isLoading;
  const loadError = components.error ?? sheet.error;
  const ready_ = !loading && !loadError && scheme.length > 0 && rows.length > 0;

  return (
    <>
      {locked ? (
        <div role="status" className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-4 py-3 text-sm">
          <strong>Results for {className} are published.</strong> Marks are locked. Ask an admin to
          unpublish the class if a score needs to change.
        </div>
      ) : null}
      <Card>
        <form
          ref={formRef}
          onSubmit={(event) => {
            event.preventDefault();
            if (save.isPending || !ready_ || locked) return;
            submit();
          }}
        >
          {loading ? (
            <CardBody>
              <p className="text-sm text-ink/70">Loading class list…</p>
            </CardBody>
          ) : loadError ? (
            <CardBody>
              <p className="text-sm text-danger-ink" role="alert">
                {formatApiError(loadError, "Could not load this class.")}
              </p>
            </CardBody>
          ) : scheme.length === 0 ? (
            <CardBody>
              <p className="text-sm text-ink/80">
                {assignment.subject_name ?? "This subject"} in {className} has no assessment scheme yet, so
                there is nothing to mark. A school admin sets it on Assessment scheme; this page opens
                for marks once they do.
              </p>
            </CardBody>
          ) : rows.length === 0 ? (
            <CardBody>
              <p className="text-sm text-ink/80">
                No students are enrolled in this class for the term.
              </p>
            </CardBody>
          ) : phone ? (
            <CardBody className="space-y-3 p-3">
              {rows.map((row, rowIndex) => (
                <fieldset key={row.student} className="rounded-[var(--radius-nb-sm)] border border-rule p-3">
                  <legend className="px-1 text-sm font-semibold">
                    {row.student_name}
                    {row.admission_number ? (
                      <span className="ml-2 text-xs font-normal text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                        {row.admission_number}
                      </span>
                    ) : null}
                  </legend>
                  <div className="grid grid-cols-2 gap-2">
                    {scheme.map((component, compIndex) => (
                      <div key={component.id}>
                        <span className="mb-1 block text-xs text-ink/70">
                          {component.name}
                          {plainNumber(component.max_score) ? ` / ${plainNumber(component.max_score)}` : ""}
                        </span>
                        {scoreInput(row, component, rowIndex, compIndex)}
                      </div>
                    ))}
                  </div>
                </fieldset>
              ))}
            </CardBody>
          ) : (
            <CardBody className="p-0">
              <Table bare>
                <THead>
                  <TR>
                    <TH className={`${STICKY} bg-kraft`}>Student</TH>
                    {scheme.map((component) => (
                      <TH key={component.id}>
                        <span className="block">{component.name}</span>
                        {componentMeta(component) ? (
                          <span className="mt-0.5 block text-xs font-normal text-ink/70">
                            {componentMeta(component)}
                          </span>
                        ) : null}
                      </TH>
                    ))}
                  </TR>
                </THead>
                <TBody>
                  {rows.map((row, rowIndex) => (
                    <TR key={row.student}>
                      <TD className={`${STICKY} min-w-40`}>
                        <span className="block">{row.student_name}</span>
                        {row.admission_number ? (
                          <span
                            className="block text-xs text-ink/70"
                            style={{ fontFamily: "var(--font-mono)" }}
                          >
                            {row.admission_number}
                          </span>
                        ) : null}
                      </TD>
                      {scheme.map((component, compIndex) => (
                        <TD key={component.id} className="min-w-28 align-top">
                          {scoreInput(row, component, rowIndex, compIndex)}
                        </TD>
                      ))}
                    </TR>
                  ))}
                </TBody>
              </Table>
            </CardBody>
          )}
          {!locked && ready_ ? (
            <div className="flex flex-wrap items-center gap-3 border-t border-ink/15 px-5 py-4">
              <Button
                type="submit"
                disabled={save.isPending || !ready_ || filledCount === 0 || invalidCount > 0}
              >
                {save.isPending ? "Saving…" : "Submit scores"}
              </Button>
              <p className="text-sm text-ink/70" aria-live="polite">
                {filledCount} {filledCount === 1 ? "score" : "scores"} ready.
                {invalidCount > 0 ? (
                  <span className="font-medium text-danger-ink">
                    {" "}
                    Fix {invalidCount} {invalidCount === 1 ? "cell" : "cells"} in red
                    to submit.
                  </span>
                ) : (
                  " Blank cells are left unchanged. Enter moves down; you can paste a column from Excel."
                )}
              </p>
            </div>
          ) : null}
          {error ? (
            <p className="px-5 pb-4 text-sm text-danger-ink" role="alert">
              {error}
            </p>
          ) : null}
        </form>
      </Card>

      {ready_ && mine && !locked ? (
        <Card>
          <CardBody className="text-sm">
          {mine.ready_at ? (
            <span className="flex flex-wrap items-center gap-3">
              <span>
                You marked this ready for review on{" "}
                {new Date(mine.ready_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}.
              </span>
              <Button size="sm" variant="ghost" disabled={ready.isPending} onClick={() => ready.mutate(false)}>
                Take back
              </Button>
            </span>
          ) : (
            <span className="flex flex-wrap items-center gap-3">
              <span>
                {mine.is_complete
                  ? "Every student has every score. Let your admin know it's ready."
                  : `${mine.students_complete} of ${mine.student_count} students have every score.`}
              </span>
              <Button size="sm" variant="secondary" disabled={ready.isPending} onClick={() => ready.mutate(true)}>
                Mark ready for review
              </Button>
            </span>
          )}
          </CardBody>
        </Card>
      ) : null}
      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </>
  );
}

export default function TeacherMarksPage() {
  const assignments = useQuery({
    queryKey: ["academics", "my-assignments"],
    queryFn: () => academicsApi.myAssignments(),
  });
  // Same query as the home page, so it is usually cached already.
  const progress = useQuery({
    queryKey: ["assessment", "my-progress", "home"],
    queryFn: () => assessmentApi.myProgress(),
  });
  // Newest term first, so the current term is the default.
  const list = useMemo(() => [...(assignments.data ?? [])].reverse(), [assignments.data]);
  const [assignmentId, setAssignmentId] = useState("");

  // With nothing picked, open on the first subject that still needs marks
  // this term, rather than one with no scheme or already published.
  const suggested = useMemo(() => {
    const open = (progress.data?.assignments ?? []).filter((a) => a.components.length > 0 && !a.is_published);
    const pick = open.find((a) => !a.is_complete) ?? open[0];
    return pick ? list.find((assignment) => assignment.id === pick.assignment) : undefined;
  }, [progress.data, list]);
  const selected =
    list.find((assignment) => assignment.id === assignmentId) ?? suggested ?? list[0];

  // Read ?assignment= once on mount; choose() writes it back, so a reload
  // or a shared link opens the same class.
  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get("assignment");
    if (wanted) setAssignmentId(wanted);
  }, []);

  function choose(next: string) {
    setAssignmentId(next);
    const url = new URL(window.location.href);
    url.searchParams.set("assignment", next);
    window.history.replaceState(window.history.state, "", url);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Mark entry"
        description="Enter scores for a class you teach. One save sends the whole grid."
      />
      {assignments.isLoading ? (
        <p className="text-sm text-ink/70">Loading your assignments…</p>
      ) : null}
      {assignments.isError ? (
        <p className="text-sm text-danger-ink" role="alert">
          {formatApiError(assignments.error, "Could not load assignments.")}
        </p>
      ) : null}
      {!assignments.isLoading && !assignments.isError && list.length === 0 ? (
        <EmptyState
          headline="No classes assigned"
          body="When an admin assigns you a subject, class, and term, mark entry shows up here."
        />
      ) : null}
      {selected && (assignmentId || !progress.isLoading) ? (
        <>
          <Card>
            <CardBody>
              <Label htmlFor="marks-assignment">Assignment</Label>
              <SearchPicker
                id="marks-assignment"
                value={selected.id}
                onChange={(next) => confirmDiscard(() => choose(next))}
                options={list.map((assignment) => ({ id: assignment.id, label: assignmentLabel(assignment) }))}
                placeholder="Type a class or subject"
              />
            </CardBody>
          </Card>
          <MarksGrid key={selected.id} assignment={selected} />
        </>
      ) : null}
    </div>
  );
}
