"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Input, Label } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { academicsApi, type Arm, type ClassLevel } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function ArmBulkForm({
  levels,
  arms,
  onDone,
  onCancel,
}: {
  levels: ClassLevel[];
  arms: Arm[];
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const armName = name.trim();
  const hasArm = (levelId: string) =>
    Boolean(armName) &&
    arms.some((arm) => arm.class_level === levelId && arm.name.trim().toLowerCase() === armName.toLowerCase());
  const adding = chosen.filter((id) => !hasArm(id));

  const apply = useMutation({
    mutationFn: () => academicsApi.arms.bulk({ class_levels: adding, name: armName }),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["academics"] });
      onDone(
        result.created.length
          ? `Added arm ${armName} to ${plural(result.created.length, "class", "classes")}.`
          : `Every class you chose already has arm ${armName}.`,
      );
    },
    onError: (err) => setError(formatApiError(err, "Could not add the arm. Try again.")),
  });

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (armName && adding.length && !apply.isPending) apply.mutate();
      }}
    >
      <div className="max-w-48">
        <Label htmlFor="arm-bulk-name">Arm name</Label>
        <Input
          id="arm-bulk-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="C"
          autoComplete="off"
          maxLength={20}
        />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Classes</legend>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="ghost" onClick={() => setChosen(levels.map((l) => l.id))}>
            Choose all
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setChosen([])}>
            Clear
          </Button>
        </div>
        <div className="grid max-h-72 gap-1.5 overflow-y-auto sm:grid-cols-2">
          {levels.map((level) => {
            const already = hasArm(level.id);
            const current = arms.filter((arm) => arm.class_level === level.id).map((arm) => arm.name);
            return (
              <label
                key={level.id}
                className="flex min-h-11 items-center gap-3 rounded-[var(--radius-nb-sm)] border border-rule bg-paper-card px-3 has-[:checked]:border-ink has-[:checked]:bg-wash-info"
              >
                <input
                  type="checkbox"
                  className={CHECKBOX}
                  checked={chosen.includes(level.id)}
                  onChange={() =>
                    setChosen(
                      chosen.includes(level.id)
                        ? chosen.filter((id) => id !== level.id)
                        : [...chosen, level.id],
                    )
                  }
                />
                <span className="min-w-0 text-sm">
                  <span className="font-semibold">{level.name}</span>{" "}
                  <span className="text-ink/70">
                    {already ? `has ${armName}` : current.length ? <span className="font-mono">{current.join(", ")}</span> : "no arms"}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={!armName || !adding.length || apply.isPending}>
          {apply.isPending
            ? "Adding…"
            : !armName
              ? "Type an arm name"
              : !chosen.length
                ? "Choose classes"
                : adding.length
                  ? `Add arm ${armName} to ${plural(adding.length, "class", "classes")}`
                  : `They all have arm ${armName}`}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** One arm, for example C, on many classes at once. */
export function ArmBulkButton({
  levels,
  arms,
  onDone,
}: {
  levels: ClassLevel[];
  arms: Arm[];
  onDone: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        Add an arm to many classes
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Add an arm to many classes"
        className="w-[min(100%-2rem,36rem)]"
      >
        <ArmBulkForm
          levels={levels}
          arms={arms}
          onCancel={() => setOpen(false)}
          onDone={(message) => {
            setOpen(false);
            onDone(message);
          }}
        />
      </Modal>
    </>
  );
}
