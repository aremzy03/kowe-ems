"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Input } from "@/components/ui";
import { academicsApi, type Session } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { suggestTermDates } from "@/lib/term-dates";

type Row = { name: string; start: string; end: string };

function listNames(names: string[]) {
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * Every missing term of a session in one go, with suggested dates to adjust.
 * Give it a ``key`` of the session and missing names so it resets when they change.
 */
export function TermsPlanner({
  session,
  missing,
  onDone,
}: {
  session: Session;
  missing: string[];
  onDone: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [rows, setRows] = useState<Row[]>(() =>
    missing.map((name) => ({ name, ...suggestTermDates(session, name) })),
  );
  const [error, setError] = useState<string | null>(null);
  const invalid = rows.some((row) => !row.start || !row.end || row.end < row.start);

  const add = useMutation({
    mutationFn: async () => {
      const added: string[] = [];
      for (const row of rows) {
        try {
          await academicsApi.terms.create({
            session: session.id,
            name: row.name,
            start_date: row.start,
            end_date: row.end,
            is_active: false,
          });
          added.push(row.name);
        } catch (err) {
          throw { err, added, failed: row.name };
        }
      }
      return added;
    },
    onMutate: () => setError(null),
    onSuccess: (added) => {
      void qc.invalidateQueries({ queryKey: ["academics"] });
      onDone(`${listNames(added)} terms added to ${session.name}.`);
    },
    onError: (failure: { err: unknown; added: string[]; failed: string }) => {
      void qc.invalidateQueries({ queryKey: ["academics"] });
      const done = failure.added.length ? `${listNames(failure.added)} added. ` : "";
      setError(
        `${done}Could not add the ${failure.failed} term: ${formatApiError(failure.err, "try again.")}`,
      );
    },
  });

  function update(index: number, field: "start" | "end", value: string) {
    setRows((current) => current.map((row, i) => (i === index ? { ...row, [field]: value } : row)));
  }

  return (
    <form
      className="space-y-3 rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper-card p-4 shadow-nb-sm"
      aria-labelledby="terms-planner-heading"
      onSubmit={(event) => {
        event.preventDefault();
        if (!invalid && !add.isPending) add.mutate();
      }}
    >
      <div>
        <h3 id="terms-planner-heading" className="font-heading text-base font-bold">
          Add the {listNames(missing)} terms together
        </h3>
        <p className="text-sm text-ink/75">
          Dates are suggested from the usual school calendar. Change them to match yours, or add
          one term at a time below.
        </p>
      </div>
      <div className="space-y-4">
        {rows.map((row, index) => (
          <fieldset
            key={row.name}
            className="m-0 grid min-w-0 items-end gap-2 border-0 p-0 sm:grid-cols-[6rem_1fr_1fr] [&>*]:min-w-0"
          >
            <legend className="sr-only">{row.name} term</legend>
            <p className="font-heading text-sm font-semibold sm:pb-3">{row.name} term</p>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">Start</span>
              <Input
                type="date"
                value={row.start}
                min={session.start_date}
                max={session.end_date}
                onChange={(event) => update(index, "start", event.target.value)}
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">End</span>
              <Input
                type="date"
                value={row.end}
                min={row.start || session.start_date}
                max={session.end_date}
                aria-invalid={Boolean(row.start && row.end && row.end < row.start) || undefined}
                onChange={(event) => update(index, "end", event.target.value)}
              />
            </label>
          </fieldset>
        ))}
      </div>
      {invalid ? (
        <p className="text-sm font-medium text-danger-ink">Each term needs a start date and an end date on or after it.</p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <Button type="submit" size="sm" className="min-h-11" disabled={invalid || add.isPending}>
        {add.isPending ? "Adding…" : `Add ${rows.length} terms`}
      </Button>
    </form>
  );
}
