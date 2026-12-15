"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { academicsApi, type ClassLevel, type Subject } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** "12 subjects" for a class row, or a prompt when it has none. */
export function classSubjectsLabel(level: ClassLevel) {
  const n = level.subjects?.length ?? 0;
  return n ? plural(n, "subject") : "Choose subjects";
}

function toggle(list: string[], id: string) {
  return list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
}

function ClassSubjectsForm({
  level,
  levels,
  subjects,
  onDone,
  onCancel,
}: {
  level: ClassLevel;
  levels: ClassLevel[];
  subjects: Subject[];
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState<string[]>(level.subjects ?? []);
  const [alsoFor, setAlsoFor] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const others = levels.filter((item) => item.id !== level.id);

  const save = useMutation({
    mutationFn: () => academicsApi.classLevels.setSubjects([level.id, ...alsoFor], chosen),
    onMutate: () => setError(null),
    onSuccess: (saved) => {
      qc.setQueryData<ClassLevel[]>(["academics", "class-levels"], (current) =>
        current?.map((item) => saved.find((s) => s.id === item.id) ?? item),
      );
      void qc.invalidateQueries({ queryKey: ["academics"] });
      const names = saved.map((item) => item.name);
      onDone(
        `${names.length > 1 ? `${names.length} classes now take` : `${level.name} now takes`} ${plural(chosen.length, "subject")}.`,
      );
    },
    onError: (err) => setError(formatApiError(err, "Could not save the subjects. Try again.")),
  });

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (!save.isPending) save.mutate();
      }}
    >
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Subjects every {level.name} class takes</legend>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="ghost" onClick={() => setChosen(subjects.map((s) => s.id))}>
            Choose all
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setChosen([])}>
            Clear
          </Button>
        </div>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {subjects.map((subject) => (
            <label
              key={subject.id}
              className="flex min-h-11 items-center gap-3 rounded-[var(--radius-nb-sm)] border border-rule bg-paper-card px-3 text-sm has-[:checked]:border-ink has-[:checked]:bg-wash-info"
            >
              <input
                type="checkbox"
                className={CHECKBOX}
                checked={chosen.includes(subject.id)}
                onChange={() => setChosen(toggle(chosen, subject.id))}
              />
              <span className="min-w-0">
                <span className="font-mono text-xs text-ink/75">{subject.code}</span> {subject.name}
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {others.length ? (
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">Give the same list to</legend>
          <div className="flex flex-wrap gap-1.5">
            {others.map((other) => (
              <label
                key={other.id}
                className="flex min-h-11 items-center gap-2 rounded-[var(--radius-nb-sm)] border border-rule bg-paper-card px-3 text-sm has-[:checked]:border-ink has-[:checked]:bg-wash-info"
              >
                <input
                  type="checkbox"
                  className={CHECKBOX}
                  checked={alsoFor.includes(other.id)}
                  onChange={() => setAlsoFor(toggle(alsoFor, other.id))}
                />
                {other.name}
              </label>
            ))}
          </div>
          <p className="text-xs text-ink/70">Their current lists are replaced with this one.</p>
        </fieldset>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={save.isPending}>
          {save.isPending
            ? "Saving…"
            : alsoFor.length
              ? `Save for ${plural(alsoFor.length + 1, "class", "classes")}`
              : `Save ${plural(chosen.length, "subject")}`}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** One dialog for the whole page; ``levelId`` says which class it is open for. */
export function ClassSubjectsModal({
  levelId,
  levels,
  subjects,
  onClose,
  onDone,
}: {
  levelId: string | null;
  levels: ClassLevel[];
  subjects: Subject[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const level = levels.find((item) => item.id === levelId);
  return (
    <Modal
      open={Boolean(level)}
      onClose={onClose}
      title={level ? `Subjects for ${level.name}` : "Subjects"}
      className="w-[min(100%-2rem,40rem)]"
    >
      {level ? (
        subjects.length ? (
          <ClassSubjectsForm
            key={level.id}
            level={level}
            levels={levels}
            subjects={subjects}
            onCancel={onClose}
            onDone={(message) => {
              onClose();
              onDone(message);
            }}
          />
        ) : (
          <p className="text-sm">Add subjects on the Subjects tab first, then choose which ones {level.name} takes.</p>
        )
      ) : null}
    </Modal>
  );
}
