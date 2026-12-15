"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { TeacherPicker, type TeacherOption } from "@/components/assignments/TeacherPicker";
import { TabCheck } from "@/components/setup/StepTabs";
import { academicsApi, type ClassTeacherAssignment, type Term } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { formTeacherFor, plural, teacherName, type ClassRow } from "@/lib/assignments";

type Change = { row: ClassRow; existing?: ClassTeacherAssignment; teacher: string };

/**
 * Every class this term with a form-teacher picker on its row. Picking saves
 * at once; "No form teacher" removes the assignment.
 */
export function FormTeachersPanel({
  term,
  rows,
  assignments,
  empty,
  teachers,
  names,
  announce,
}: {
  term: Term;
  rows: ClassRow[];
  assignments: ClassTeacherAssignment[];
  /** Arms with no students this term: listed, but not counted as missing. */
  empty: Set<string>;
  teachers: TeacherOption[];
  names: Map<string, string>;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [saving, setSaving] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = useMutation({
    mutationFn: async ({ row, existing, teacher }: Change) => {
      if (!teacher && existing) return academicsApi.classTeacherAssignments.remove(existing.id);
      if (existing) return academicsApi.classTeacherAssignments.update(existing.id, { teacher });
      return academicsApi.classTeacherAssignments.create({
        teacher,
        class_level: row.level.id,
        arm: row.arm.id,
        term: term.id,
      });
    },
    onMutate: ({ row }) => {
      setSaving((s) => new Set(s).add(row.arm.id));
      setErrors((e) => {
        const next = { ...e };
        delete next[row.arm.id];
        return next;
      });
    },
    onSuccess: (_data, { row, teacher, existing }) => {
      announce(
        teacher
          ? `${teacherName(names, teacher)} is now form teacher of ${row.label}.`
          : `${row.label} no longer has a form teacher${existing ? ` (was ${teacherName(names, existing.teacher, existing.teacher_email)})` : ""}.`,
      );
    },
    onError: (err, { row }) => {
      setErrors((e) => ({ ...e, [row.arm.id]: formatApiError(err, "Could not save. Try again.") }));
    },
    onSettled: (_data, _err, { row }) => {
      setSaving((s) => {
        const next = new Set(s);
        next.delete(row.arm.id);
        return next;
      });
      void qc.invalidateQueries({ queryKey: ["academics", "class-teacher-assignments"] });
      void qc.invalidateQueries({ queryKey: ["academics", "todos"] });
      void qc.invalidateQueries({ queryKey: ["academics", "setup"] });
    },
  });

  const missing = rows.filter((row) => !empty.has(row.arm.id) && !formTeacherFor(row, assignments));
  const shown = onlyMissing ? missing : rows;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-prose text-sm text-ink/75">
          The form teacher takes attendance and signs the report cards. Pick one for each class; it saves straight away.
        </p>
        {missing.length && missing.length < rows.length ? (
          <label className="inline-flex min-h-11 items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 accent-[var(--color-accent-1)]"
              checked={onlyMissing}
              onChange={(e) => setOnlyMissing(e.target.checked)}
            />
            Only the {plural(missing.length, "class", "classes")} without one
          </label>
        ) : null}
      </div>

      <ul className="divide-y divide-rule rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card">
        {shown.map((row) => {
          const existing = formTeacherFor(row, assignments);
          const id = `form-${row.arm.id}`;
          const error = errors[row.arm.id];
          return (
            <li key={row.arm.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2">
              <div className="w-32 shrink-0">
                <label htmlFor={id} className="inline-flex items-center gap-1.5 font-heading font-semibold">
                  {row.label}
                  {existing ? <TabCheck /> : null}
                </label>
                {empty.has(row.arm.id) ? <p className="text-xs text-ink/70">No students yet</p> : null}
              </div>
              <div className="min-w-0 flex-1 basis-64">
                <div className="flex items-center gap-2">
                  <TeacherPicker
                    id={id}
                    value={existing?.teacher ?? ""}
                    teachers={teachers}
                    className="min-w-0 max-w-sm flex-1"
                    currentName={existing ? teacherName(names, existing.teacher, existing.teacher_email) : undefined}
                    clearLabel="Remove"
                    clearAriaLabel={`Remove the form teacher of ${row.label}`}
                    onChange={(teacher) => {
                      if (teacher !== (existing?.teacher ?? "")) save.mutate({ row, existing, teacher });
                    }}
                  />
                  {saving.has(row.arm.id) ? <span className="text-sm text-ink/70">Saving…</span> : null}
                </div>
                {error ? (
                  <p role="alert" className="mt-1 text-sm font-medium text-danger-ink">
                    {error}
                  </p>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
