"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Input, Label } from "@/components/ui";
import { SearchPicker } from "@/components/ui/client";
import type { ClassLevel, Term } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type FeeStructure } from "@/lib/api/finance";
import { formatNaira } from "@/lib/format-money";
import { cn } from "@/lib/cn";
import { termLabel } from "@/lib/terms";

type Scope = "all" | "range" | "pick";

/** What the form starts with, e.g. "Add to more classes" on a fee. */
export type FeeDraft = { name?: string; amount?: string; optional?: boolean; classIds?: string[] };

const SUGGESTIONS = [
  "Tuition",
  "PTA levy",
  "Development levy",
  "Examination fee",
  "Sports fee",
  "Textbooks",
  "Uniform",
  "Bus fare",
  "Lunch",
  "Excursion",
];
/** Charges parents usually choose to pay or not. */
const USUALLY_OPTIONAL = /uniform|bus|transport|lunch|meal|excursion|trip|club|lesson|boarding/i;

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";
const CHIP =
  "flex min-h-11 items-center gap-2 rounded-[var(--radius-nb-sm)] border border-rule bg-paper-card px-3 text-sm has-[:checked]:border-ink has-[:checked]:bg-wash-info";

function cleanAmount(value: string) {
  return value.replace(/[,\s₦]/g, "");
}

function plural(n: number, one: string, many = `${one}es`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** "JSS1 to SS3", "JSS1, JSS2 and SS1", "Nursery 1" */
function classSpan(levels: ClassLevel[], all: ClassLevel[]) {
  if (!levels.length) return "";
  if (levels.length === all.length && all.length > 1) return "every class";
  const idx = levels.map((l) => all.findIndex((a) => a.id === l.id));
  const contiguous = idx.every((v, i) => i === 0 || v === idx[i - 1] + 1);
  if (contiguous && levels.length > 2) return `${levels[0].name} to ${levels[levels.length - 1].name}`;
  const names = levels.map((l) => l.name);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
}

/**
 * Add one fee to many classes at once: every class, a range in school
 * order (JSS1 to SS3), or classes picked one by one.
 */
export function AddFeeForm({
  term,
  levels,
  fees,
  draft,
  announce,
  onDone,
}: {
  term: Term;
  /** Every class, in school order. */
  levels: ClassLevel[];
  /** This term's fees, to warn about classes that already have one. */
  fees: FeeStructure[];
  draft?: FeeDraft;
  announce: (message: string) => void;
  onDone?: () => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(draft?.name ?? "");
  const [amount, setAmount] = useState(draft?.amount ?? "");
  const [optional, setOptional] = useState(draft?.optional ?? false);
  const [scope, setScope] = useState<Scope>(draft?.classIds ? "pick" : "all");
  const [from, setFrom] = useState(levels[0]?.id ?? "");
  const [to, setTo] = useState(levels[levels.length - 1]?.id ?? "");
  const [picked, setPicked] = useState<string[]>(draft?.classIds ?? []);
  const [error, setError] = useState<string | null>(null);
  const [skipped, setSkipped] = useState<string[]>([]);

  const fromIndex = levels.findIndex((l) => l.id === from);
  const toIndex = levels.findIndex((l) => l.id === to);
  const chosen: ClassLevel[] =
    scope === "all"
      ? levels
      : scope === "range"
        ? levels.slice(Math.min(fromIndex, toIndex), Math.max(fromIndex, toIndex) + 1)
        : levels.filter((l) => picked.includes(l.id));

  const trimmed = name.trim();
  const sameName = (fee: FeeStructure) => fee.name.trim().toLowerCase() === trimmed.toLowerCase();
  const everyClassFee = trimmed ? fees.find((fee) => !fee.class_level && sameName(fee)) : undefined;
  const already = trimmed
    ? chosen.filter((level) => fees.some((fee) => fee.class_level === level.id && sameName(fee)))
    : [];
  const fresh = chosen.filter((level) => !already.includes(level));
  const amountValue = Number(cleanAmount(amount));
  const amountOk = Boolean(cleanAmount(amount)) && Number.isFinite(amountValue) && amountValue > 0;
  const suggestOptional = !optional && USUALLY_OPTIONAL.test(trimmed);

  const add = useMutation({
    mutationFn: () =>
      financeApi.feeStructures.bulk({
        term: term.id,
        name: trimmed,
        amount: cleanAmount(amount),
        is_optional: optional,
        class_levels: chosen.map((l) => l.id),
      }),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["finance", "fee-structures"] });
      void qc.invalidateQueries({ queryKey: ["finance", "unbilled"] });
      setSkipped(result.skipped);
      if (result.created.length) {
        announce(
          `${trimmed} added to ${result.created.length === levels.length ? "every class" : plural(result.created.length, "class")}${optional ? " as an optional fee" : ""}.`,
        );
        setName("");
        setAmount("");
        setOptional(false);
        if (!result.skipped.length) onDone?.();
      }
    },
    onError: (err) => setError(formatApiError(err, "Could not add the fee. Try again.")),
  });

  const ready = trimmed && amountOk && fresh.length > 0 && !everyClassFee && !add.isPending;

  return (
    <form
      className="space-y-5"
      aria-labelledby="add-fee-title"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) add.mutate();
      }}
    >
      <h2 id="add-fee-title" className="font-heading text-lg font-semibold">
        Add a fee for {termLabel(term)}
      </h2>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <Label htmlFor="fee-name">What is it for?</Label>
          <Input
            id="fee-name"
            list="fee-name-suggestions"
            value={name}
            autoComplete="off"
            placeholder="Tuition"
            onChange={(e) => {
              setName(e.target.value);
              setSkipped([]);
            }}
          />
          <datalist id="fee-name-suggestions">
            {SUGGESTIONS.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
        </div>
        <div>
          <Label htmlFor="fee-amount">Amount per student (₦)</Label>
          <Input
            id="fee-amount"
            className="font-mono"
            inputMode="decimal"
            placeholder="150,000"
            value={amount}
            aria-invalid={amount && !amountOk ? true : undefined}
            aria-describedby={amount && !amountOk ? "fee-amount-error" : undefined}
            onChange={(e) => setAmount(e.target.value)}
          />
          {amount && !amountOk ? (
            <p id="fee-amount-error" role="alert" className="mt-1 text-sm font-medium text-danger-ink">
              Enter an amount above zero, like 150000 or 150,000.
            </p>
          ) : null}
        </div>
      </div>

      <div className="space-y-1">
        <label className="inline-flex min-h-11 items-center gap-3 text-sm font-semibold">
          <input
            type="checkbox"
            className={CHECKBOX}
            checked={optional}
            onChange={(e) => setOptional(e.target.checked)}
            aria-describedby="fee-optional-help"
          />
          Optional: parents choose whether to pay it
        </label>
        <p id="fee-optional-help" className="max-w-prose pl-7 text-sm text-ink/75">
          {optional
            ? "Each student gets it as a separate bill they can skip. An unpaid optional fee never counts as owed, so it stays off balances, debtor lists and reminders."
            : suggestOptional
              ? `Parents often choose whether to pay for ${trimmed.toLowerCase()}. Tick this if they can skip it.`
              : "Leave unticked for fees every student must pay, like tuition."}
        </p>
      </div>

      <fieldset className="space-y-3">
        <legend className="text-sm font-semibold">Which classes pay it?</legend>
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["all", "Every class"],
              ["range", "A range"],
              ["pick", "Choose classes"],
            ] as const
          ).map(([value, label]) => (
            <label key={value} className={CHIP}>
              <input
                type="radio"
                name="fee-scope"
                className={CHECKBOX}
                checked={scope === value}
                onChange={() => setScope(value)}
              />
              {label}
            </label>
          ))}
        </div>

        {scope === "range" ? (
          <div className="grid max-w-md grid-cols-2 gap-3">
            <div>
              <Label htmlFor="fee-from">From</Label>
              <SearchPicker
                id="fee-from"
                value={from}
                onChange={setFrom}
                options={levels.map((l) => ({ id: l.id, label: l.name }))}
                placeholder="Type a class"
              />
            </div>
            <div>
              <Label htmlFor="fee-to">To</Label>
              <SearchPicker
                id="fee-to"
                value={to}
                onChange={setTo}
                options={levels.map((l) => ({ id: l.id, label: l.name }))}
                placeholder="Type a class"
              />
            </div>
          </div>
        ) : null}

        {scope === "pick" ? (
          <div className="flex flex-wrap gap-1.5">
            {levels.map((level) => (
              <label key={level.id} className={CHIP}>
                <input
                  type="checkbox"
                  className={CHECKBOX}
                  checked={picked.includes(level.id)}
                  onChange={() =>
                    setPicked((p) => (p.includes(level.id) ? p.filter((x) => x !== level.id) : [...p, level.id]))
                  }
                />
                {level.name}
              </label>
            ))}
          </div>
        ) : null}
      </fieldset>

      <div
        className={cn(
          "space-y-1 rounded-[var(--radius-nb-sm)] border px-4 py-3 text-sm",
          everyClassFee ? "border-ink bg-wash-warning" : "border-rule bg-paper",
        )}
        aria-live="polite"
      >
        {everyClassFee ? (
          <p>
            {everyClassFee.name} is already set for every class this term, so adding it again would bill students twice.
            Edit that fee instead.
          </p>
        ) : !chosen.length ? (
          <p>Choose at least one class.</p>
        ) : (
          <>
            <p>
              <span className="font-semibold">{trimmed || "This fee"}</span>
              {amountOk ? <> of <span className="font-mono">{formatNaira(amountValue)}</span></> : null}
              {optional ? " (optional)" : ""} for {classSpan(chosen, levels)}
              {chosen.length > 1 ? `: ${plural(chosen.length, "class")}` : ""}.
            </p>
            {already.length ? (
              <p className="text-ink/75">
                {classSpan(already, levels)} already {already.length === 1 ? "has" : "have"} {trimmed} and will be left as{" "}
                {already.length === 1 ? "it is" : "they are"}.
              </p>
            ) : null}
          </>
        )}
      </div>

      {skipped.length ? (
        <ul role="status" className="list-disc space-y-0.5 pl-5 text-sm text-ink/75">
          {skipped.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button type="submit" className="min-h-11" disabled={!ready}>
          {add.isPending
            ? "Adding…"
            : fresh.length > 1
              ? `Add to ${fresh.length === levels.length ? "every class" : plural(fresh.length, "class")}`
              : fresh.length === 1
                ? `Add to ${fresh[0].name}`
                : "Add fee"}
        </Button>
        {onDone ? (
          <Button type="button" variant="ghost" className="min-h-11" onClick={onDone}>
            Cancel
          </Button>
        ) : null}
      </div>
    </form>
  );
}
