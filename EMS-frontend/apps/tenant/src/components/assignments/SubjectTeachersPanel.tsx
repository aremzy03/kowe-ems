"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { TeacherPicker, type TeacherOption } from "@/components/assignments/TeacherPicker";
import { TabCheck } from "@/components/setup/StepTabs";
import {
  academicsApi,
  type ClassSubjectAssignment,
  type Subject,
  type Term,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import {
  plural,
  shortList,
  subjectCoverage,
  subjectsFor,
  teacherName,
  type ClassRow,
} from "@/lib/assignments";
import { cn } from "@/lib/cn";

type Change = { row: ClassRow; subject: Subject; existing?: ClassSubjectAssignment; teacher: string };

function Chevron({ open }: { open: boolean }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={cn("size-4 shrink-0 transition-transform", open && "rotate-90")} fill="none">
      <path d="M9 6l6 6-6 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * One line per class: how many of its subjects have a teacher and which are
 * missing. Opening a class shows a teacher picker for each of its subjects.
 */
export function SubjectTeachersPanel({
  term,
  rows,
  subjects,
  assignments,
  empty,
  teachers,
  names,
  openArm,
  setOpenArm,
  announce,
}: {
  term: Term;
  rows: ClassRow[];
  subjects: Subject[];
  assignments: ClassSubjectAssignment[];
  /** Arms with no students this term: listed, but not counted as missing. */
  empty: Set<string>;
  teachers: TeacherOption[];
  names: Map<string, string>;
  openArm: string | null;
  setOpenArm: (arm: string | null) => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [saving, setSaving] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const key = (row: ClassRow, subject: Subject) => `${row.arm.id}:${subject.id}`;

  const save = useMutation({
    mutationFn: async ({ row, subject, existing, teacher }: Change) => {
      if (!teacher && existing) return academicsApi.classSubjectAssignments.remove(existing.id);
      if (existing) return academicsApi.classSubjectAssignments.update(existing.id, { teacher });
      return academicsApi.classSubjectAssignments.create({
        teacher,
        subject: subject.id,
        class_level: row.level.id,
        arm: row.arm.id,
        term: term.id,
      });
    },
    onMutate: (change) => {
      const k = key(change.row, change.subject);
      setSaving((s) => new Set(s).add(k));
      setErrors((e) => {
        const next = { ...e };
        delete next[k];
        return next;
      });
    },
    onSuccess: (_data, { row, subject, teacher }) => {
      announce(
        teacher
          ? `${teacherName(names, teacher)} now teaches ${subject.name} in ${row.label}.`
          : `${subject.name} in ${row.label} no longer has a teacher.`,
      );
    },
    onError: (err, change) => {
      setErrors((e) => ({ ...e, [key(change.row, change.subject)]: formatApiError(err, "Could not save. Try again.") }));
    },
    onSettled: (_data, _err, change) => {
      setSaving((s) => {
        const next = new Set(s);
        next.delete(key(change.row, change.subject));
        return next;
      });
      void qc.invalidateQueries({ queryKey: ["academics", "class-subject-assignments"] });
      void qc.invalidateQueries({ queryKey: ["academics", "todos"] });
      void qc.invalidateQueries({ queryKey: ["academics", "setup"] });
    },
  });

  const coverage = new Map(rows.map((row) => [row.arm.id, subjectCoverage(row, subjects, assignments)]));
  const missingRows = rows.filter((row) => !empty.has(row.arm.id) && coverage.get(row.arm.id)?.needsWork);
  const shown = onlyMissing ? missingRows : rows;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-prose text-sm text-ink/75">
          Each class needs a teacher for every subject it takes, or nobody can enter those marks. Open a class to choose its
          teachers.
        </p>
        {missingRows.length && missingRows.length < rows.length ? (
          <label className="inline-flex min-h-11 items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 accent-[var(--color-accent-1)]"
              checked={onlyMissing}
              onChange={(e) => setOnlyMissing(e.target.checked)}
            />
            Only the {plural(missingRows.length, "class", "classes")} still missing teachers
          </label>
        ) : null}
      </div>

      <ul className="divide-y divide-rule rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card">
        {shown.map((row) => {
          const cov = coverage.get(row.arm.id)!;
          const open = openArm === row.arm.id;
          const noStudents = empty.has(row.arm.id);
          const panelId = `subjects-${row.arm.id}`;
          const own = assignments.filter((a) => a.arm === row.arm.id);
          // A class with a list shows its list, plus anything taught that is not on it.
          // Without a list every subject is offered.
          const listed = cov.hasList ? subjectsFor(row.level, subjects) : subjects;
          const extra = cov.hasList
            ? subjects.filter((s) => !listed.some((l) => l.id === s.id) && own.some((a) => a.subject === s.id))
            : [];
          const summary = (noStudents ? "No students yet · " : "") + (cov.hasList
            ? cov.missing.length
              ? `${cov.taught} of ${cov.total} subjects · needs ${shortList(cov.missing.map((s) => s.name))}`
              : `All ${plural(cov.total, "subject")} have teachers`
            : own.length
              ? `${plural(own.length, "subject")} with teachers · no subject list yet`
              : "No subject teachers · no subject list yet");
          return (
            <li key={row.arm.id}>
              <button
                type="button"
                id={`class-${row.arm.id}`}
                aria-expanded={open}
                aria-controls={panelId}
                onClick={() => setOpenArm(open ? null : row.arm.id)}
                className="flex min-h-12 w-full items-center gap-3 px-4 py-2 text-left hover:bg-paper-tint/60 [li:first-child>&]:rounded-t-[var(--radius-nb-sm)] [li:last-child>&]:rounded-b-[var(--radius-nb-sm)]"
              >
                <Chevron open={open} />
                <span className="w-24 shrink-0 font-heading font-semibold">{row.label}</span>
                <span className={cn("min-w-0 flex-1 text-sm", cov.needsWork && !noStudents ? "text-ink" : "text-ink/70")}>{summary}</span>
                {cov.needsWork ? null : <TabCheck />}
              </button>
              {open ? (
                <div id={panelId} className="space-y-3 border-t border-rule bg-paper px-4 py-3">
                  {!cov.hasList ? (
                    <p className="text-sm text-ink/75">
                      {row.level.name} has no subject list, so every subject is shown.{" "}
                      <Link href="/admin/academics?tab=classes" className="font-medium text-accent-1-ink underline underline-offset-2">
                        Choose the subjects {row.level.name} takes
                      </Link>{" "}
                      to see exactly what is missing.
                    </p>
                  ) : null}
                  <div className="grid gap-x-6 gap-y-2 md:grid-cols-2">
                    {[...listed, ...extra].map((subject) => {
                      const existing = own.find((a) => a.subject === subject.id);
                      const k = key(row, subject);
                      const id = `teach-${k}`;
                      const error = errors[k];
                      return (
                        <div key={subject.id}>
                          <div className="flex items-center gap-3">
                            <label htmlFor={id} className="w-40 shrink-0 text-sm">
                              <span className={cn(!existing && cov.hasList && "font-semibold")}>{subject.name}</span>
                              {!existing && cov.hasList ? <span className="sr-only"> (needs a teacher)</span> : null}
                            </label>
                            <div className="min-w-0 flex-1">
                              <TeacherPicker
                                id={id}
                                value={existing?.teacher ?? ""}
                                teachers={teachers}
                                className="w-full"
                                currentName={
                                  existing ? teacherName(names, existing.teacher, existing.teacher_email) : undefined
                                }
                                clearLabel="Remove"
                                clearAriaLabel={`Remove the ${subject.name} teacher of ${row.label}`}
                                onChange={(teacher) => {
                                  if (teacher !== (existing?.teacher ?? "")) save.mutate({ row, subject, existing, teacher });
                                }}
                              />
                            </div>
                            {saving.has(k) ? <span className="text-xs text-ink/70">Saving…</span> : null}
                          </div>
                          {error ? (
                            <p id={`${id}-error`} role="alert" className="mt-1 text-sm font-medium text-danger-ink">
                              {error}
                            </p>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
