"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { academicsApi, type ClassPresetGroup, type ClassPresetResult } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";

const GROUPS: { key: ClassPresetGroup; label: string; classes: string; count: number }[] = [
  { key: "nursery", label: "Nursery", classes: "Nursery 1–2", count: 2 },
  { key: "primary", label: "Primary", classes: "Primary 1–6", count: 6 },
  { key: "jss", label: "Junior secondary", classes: "JSS1–3", count: 3 },
  { key: "ss", label: "Senior secondary", classes: "SS1–3", count: 3 },
];

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

export function presetMessage(result: ClassPresetResult) {
  const levels = result.created_levels.length;
  const arms = result.created_arms.length;
  if (!levels && !arms) return "All of those classes already exist. Nothing was added.";
  const parts = [levels ? plural(levels, "class level") : null, arms ? plural(arms, "arm") : null].filter(Boolean);
  return `Added ${parts.join(" and ")}.${result.skipped ? ` ${result.skipped} already existed and were left alone.` : ""}`;
}

/** The form: which school sections, and A or A and B arms. */
function PresetForm({ onDone, onCancel }: { onDone: (result: ClassPresetResult) => void; onCancel?: () => void }) {
  const qc = useQueryClient();
  const [groups, setGroups] = useState<ClassPresetGroup[]>([]);
  const [twoArms, setTwoArms] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const levels = GROUPS.filter((g) => groups.includes(g.key)).reduce((n, g) => n + g.count, 0);
  const classes = levels * (twoArms ? 2 : 1);

  const apply = useMutation({
    mutationFn: () => academicsApi.classLevels.preset({ groups, arms: twoArms ? ["A", "B"] : ["A"] }),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["academics"] });
      setGroups([]);
      onDone(result);
    },
    onError: (err) => setError(formatApiError(err, "Could not add the classes. Try again.")),
  });

  return (
    <div className="space-y-4">
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Sections your school has</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {GROUPS.map((g) => (
            <label
              key={g.key}
              className="flex items-start gap-3 rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card px-3 py-2 has-[:checked]:bg-wash-info"
            >
              <input
                type="checkbox"
                className={`${CHECKBOX} mt-0.5`}
                checked={groups.includes(g.key)}
                onChange={() =>
                  setGroups(groups.includes(g.key) ? groups.filter((x) => x !== g.key) : [...groups, g.key])
                }
              />
              <span>
                <span className="block text-sm font-semibold">{g.label}</span>
                <span className="block text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                  {g.classes}
                </span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Arms in each class</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex items-center gap-2">
            <input type="radio" name="preset-arms" className={CHECKBOX} checked={!twoArms} onChange={() => setTwoArms(false)} />
            One arm (A)
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="preset-arms" className={CHECKBOX} checked={twoArms} onChange={() => setTwoArms(true)} />
            Two arms (A and B)
          </label>
        </div>
        <p className="text-xs text-ink/70">You can add or rename arms on each class afterwards.</p>
      </fieldset>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => apply.mutate()} disabled={!groups.length || apply.isPending}>
          {apply.isPending
            ? "Adding…"
            : !groups.length
              ? "Choose a section"
              : onCancel
                ? "Add missing classes" // the school has classes, so the count would overstate
                : `Add ${plural(classes, "class", "classes")}`}
        </Button>
        {onCancel ? (
          <Button size="sm" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
      </div>
      <p className="text-xs text-ink/70">Classes you already have are kept; only missing ones are added.</p>
    </div>
  );
}

/** Shown instead of the empty state when the school has no classes yet. */
export function ClassPresetPanel({ onDone }: { onDone: (message: string) => void }) {
  return (
    <div className="space-y-3 rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper-card p-4 shadow-nb-sm">
      <div>
        <h3 className="text-base font-bold" style={{ fontFamily: "var(--font-heading)" }}>
          Start with the standard classes
        </h3>
        <p className="text-sm text-ink/70">
          Pick your school&apos;s sections and we&apos;ll add each class with its arms. Or type your own classes above.
        </p>
      </div>
      <PresetForm onDone={(result) => onDone(presetMessage(result))} />
    </div>
  );
}

/** Smaller action once the school has classes. */
export function ClassPresetButton({ onDone }: { onDone: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        Add standard classes
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Add standard classes" className="w-[min(100%-2rem,32rem)]">
        <PresetForm
          onCancel={() => setOpen(false)}
          onDone={(result) => {
            setOpen(false);
            onDone(presetMessage(result));
          }}
        />
      </Modal>
    </>
  );
}
