"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Label, Select } from "@/components/ui";
import { TeacherPicker, type TeacherOption } from "@/components/assignments/TeacherPicker";
import { academicsApi, type ClassSubjectAssignment, type Subject, type Term } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { plural, shortList, teacherName, termLabel, type ClassRow } from "@/lib/assignments";

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";
const CHIP =
  "flex min-h-11 items-center gap-2 rounded-[var(--radius-nb-sm)] border border-rule bg-paper-card px-3 text-sm has-[:checked]:border-ink has-[:checked]:bg-wash-info";

function refresh(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["academics"] });
}

/** One teacher takes one subject in several classes. */
export function BulkAssignPanel({
  term,
  rows,
  subjects,
  assignments,
  empty,
  teachers,
  names,
  onClose,
  announce,
}: {
  term: Term;
  rows: ClassRow[];
  subjects: Subject[];
  assignments: ClassSubjectAssignment[];
  /** Arms with no students this term: offered, but left out of the quick pick. */
  empty: Set<string>;
  teachers: TeacherOption[];
  names: Map<string, string>;
  onClose: () => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [teacher, setTeacher] = useState("");
  const [subject, setSubject] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  /** Classes someone else already teaches this subject in, after a save. */
  const [taken, setTaken] = useState<{ arms: string[]; messages: string[] } | null>(null);

  const subjectName = subjects.find((s) => s.id === subject)?.name ?? "";
  // Classes whose list includes the subject, plus classes with no list yet.
  const eligible = subject
    ? rows.filter((row) => !row.level.subjects?.length || row.level.subjects.includes(subject))
    : [];
  const holder = (row: ClassRow) => assignments.find((a) => a.arm === row.arm.id && a.subject === subject);
  const free = eligible.filter((row) => !holder(row) && !empty.has(row.arm.id));

  const assign = useMutation({
    mutationFn: (vars: { arms: string[]; replace: boolean }) =>
      academicsApi.classSubjectAssignments.bulk({ teacher, subject, term: term.id, ...vars }),
    onMutate: () => setError(null),
    onSuccess: (result, vars) => {
      refresh(qc);
      const who = teacherName(names, teacher);
      const done = [...result.created, ...result.replaced];
      if (done.length) announce(`${who} now teaches ${subjectName} in ${shortList(done)}.`);
      else if (!result.taken.length) announce(`${who} already teaches ${subjectName} in those classes.`);
      if (result.taken.length && !vars.replace) {
        const takenArms = picked.filter((id) => {
          const row = rows.find((r) => r.arm.id === id);
          const h = row ? holder(row) : undefined;
          return h && h.teacher !== teacher;
        });
        setTaken({ arms: takenArms, messages: result.taken });
      } else {
        setTaken(null);
        onClose();
      }
    },
    onError: (err) => setError(formatApiError(err, "Could not assign. Try again.")),
  });

  function toggle(id: string) {
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
    setTaken(null);
  }

  return (
    <form
      className="space-y-4 rounded-[var(--radius-nb)] border border-ink bg-paper-card p-4"
      aria-labelledby="bulk-assign-title"
      onSubmit={(e) => {
        e.preventDefault();
        if (teacher && subject && picked.length && !assign.isPending) assign.mutate({ arms: picked, replace: false });
      }}
    >
      <h3 id="bulk-assign-title" className="font-heading text-base font-semibold">
        One teacher, several classes
      </h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="bulk-teacher">Teacher</Label>
          <TeacherPicker id="bulk-teacher" value={teacher} teachers={teachers} onChange={setTeacher} />
        </div>
        <div>
          <Label htmlFor="bulk-subject">Subject</Label>
          <Select
            id="bulk-subject"
            className="min-h-11"
            value={subject}
            onChange={(e) => {
              setSubject(e.target.value);
              setPicked([]);
              setTaken(null);
            }}
          >
            <option value="">Choose a subject</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {subject ? (
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">Classes that take {subjectName}</legend>
          {eligible.length ? (
            <>
              {free.length ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="min-h-11"
                  onClick={() => setPicked(free.map((row) => row.arm.id))}
                >
                  Choose the {plural(free.length, "class", "classes")} with no {subjectName} teacher
                </Button>
              ) : null}
              <div className="flex flex-wrap gap-1.5">
                {eligible.map((row) => {
                  const h = holder(row);
                  return (
                    <label key={row.arm.id} className={CHIP}>
                      <input
                        type="checkbox"
                        className={CHECKBOX}
                        checked={picked.includes(row.arm.id)}
                        onChange={() => toggle(row.arm.id)}
                      />
                      <span className="font-medium">{row.label}</span>
                      {empty.has(row.arm.id) ? <span className="text-xs text-ink/70">no students</span> : null}
                      {h ? (
                        <span className="text-xs text-ink/70">{teacherName(names, h.teacher, h.teacher_email)}</span>
                      ) : null}
                    </label>
                  );
                })}
              </div>
            </>
          ) : (
            <p className="text-sm text-ink/75">
              No class has {subjectName} on its subject list. Add it to a class on the academics page first.
            </p>
          )}
        </fieldset>
      ) : null}

      {taken ? (
        <div role="alert" className="space-y-2 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning p-3 text-sm">
          <ul className="list-disc space-y-0.5 pl-5">
            {taken.messages.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
          {taken.arms.length ? (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              className="min-h-11"
              disabled={assign.isPending}
              onClick={() => assign.mutate({ arms: taken.arms, replace: true })}
            >
              Hand {taken.arms.length === 1 ? "it" : "them"} over to {teacherName(names, teacher)}
            </Button>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={!teacher || !subject || !picked.length || assign.isPending}>
          {assign.isPending
            ? "Assigning…"
            : picked.length
              ? `Assign to ${plural(picked.length, "class", "classes")}`
              : "Assign"}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}

/** Carry another term's teachers over where this term has none yet. */
export function CopyTermPanel({
  term,
  sources,
  defaultSource,
  onClose,
  announce,
}: {
  term: Term;
  sources: Term[];
  defaultSource?: string;
  onClose: () => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [from, setFrom] = useState(defaultSource ?? sources[sources.length - 1]?.id ?? "");
  const [subjectTeachers, setSubjectTeachers] = useState(true);
  const [formTeachers, setFormTeachers] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const copy = useMutation({
    mutationFn: () =>
      academicsApi.classSubjectAssignments.copy({
        from_term: from,
        to_term: term.id,
        subject_teachers: subjectTeachers,
        form_teachers: formTeachers,
      }),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      refresh(qc);
      const added = [
        result.subject_teachers ? plural(result.subject_teachers, "subject teacher") : "",
        result.form_teachers ? plural(result.form_teachers, "form teacher") : "",
      ].filter(Boolean);
      const notes = [
        result.already_there ? `${result.already_there} already set this term` : "",
        result.teacher_left ? `${result.teacher_left} skipped because the teacher has left` : "",
      ].filter(Boolean);
      announce(
        `${added.length ? `Copied ${added.join(" and ")}` : "Nothing new to copy"}${notes.length ? ` (${notes.join(", ")})` : ""}.`,
      );
      onClose();
    },
    onError: (err) => setError(formatApiError(err, "Could not copy. Try again.")),
  });

  return (
    <form
      className="space-y-4 rounded-[var(--radius-nb)] border border-ink bg-paper-card p-4"
      aria-labelledby="copy-term-title"
      onSubmit={(e) => {
        e.preventDefault();
        if (from && (subjectTeachers || formTeachers) && !copy.isPending) copy.mutate();
      }}
    >
      <h3 id="copy-term-title" className="font-heading text-base font-semibold">
        Copy teachers into {termLabel(term)}
      </h3>
      <div className="max-w-sm">
        <Label htmlFor="copy-from">From</Label>
        <Select id="copy-from" className="min-h-11" value={from} onChange={(e) => setFrom(e.target.value)}>
          {sources.map((t) => (
            <option key={t.id} value={t.id}>
              {termLabel(t)}
            </option>
          ))}
        </Select>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <label className={CHIP}>
          <input
            type="checkbox"
            className={CHECKBOX}
            checked={subjectTeachers}
            onChange={(e) => setSubjectTeachers(e.target.checked)}
          />
          Subject teachers
        </label>
        <label className={CHIP}>
          <input type="checkbox" className={CHECKBOX} checked={formTeachers} onChange={(e) => setFormTeachers(e.target.checked)} />
          Form teachers
        </label>
      </div>
      <p className="max-w-prose text-sm text-ink/75">
        Only classes and subjects with no teacher this term are filled in. Teachers who have left are skipped.
      </p>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={!from || (!subjectTeachers && !formTeachers) || copy.isPending}>
          {copy.isPending ? "Copying…" : "Copy teachers"}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}
