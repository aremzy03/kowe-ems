"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, DeleteButton, EditButton, Input, Label } from "@/components/ui";
import { ConfirmDeleteModal, Modal } from "@/components/ui/client";
import type { ClassLevel } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type FeeStructure } from "@/lib/api/finance";
import { formatNaira } from "@/lib/format-money";
import type { FeeDraft } from "./AddFeeForm";

function naira(value: string | number) {
  return formatNaira(Number(value) || 0);
}

type Group = { key: string; name: string; optional: boolean; fees: FeeStructure[] };

/** Fees with the same name (and kind) together, e.g. Tuition for JSS1 to SS3. */
function groupFees(fees: FeeStructure[], levels: ClassLevel[]): Group[] {
  const order = new Map(levels.map((l, i) => [l.id, i]));
  const groups = new Map<string, Group>();
  for (const fee of fees) {
    const key = `${fee.name.trim().toLowerCase()}|${fee.is_optional}`;
    if (!groups.has(key)) groups.set(key, { key, name: fee.name, optional: fee.is_optional, fees: [] });
    groups.get(key)!.fees.push(fee);
  }
  for (const g of groups.values()) {
    g.fees.sort((a, b) => (order.get(a.class_level ?? "") ?? -1) - (order.get(b.class_level ?? "") ?? -1));
  }
  // Required fees first, then optional; each alphabetical.
  return [...groups.values()].sort(
    (a, b) => Number(a.optional) - Number(b.optional) || a.name.localeCompare(b.name),
  );
}

function groupSummary(group: Group, levels: ClassLevel[]) {
  const amounts = group.fees.map((f) => Number(f.amount));
  const lo = Math.min(...amounts);
  const hi = Math.max(...amounts);
  const everyClass = group.fees.some((f) => !f.class_level);
  const classes = everyClass
    ? "Every class"
    : group.fees.length === levels.length
      ? "All classes"
      : `${group.fees.length} ${group.fees.length === 1 ? "class" : "classes"}`;
  return `${classes} · ${lo === hi ? `${formatNaira(lo)} each` : `${formatNaira(lo)} to ${formatNaira(hi)}`}`;
}

function EditFeeModal({
  fee,
  onClose,
  announce,
}: {
  fee: FeeStructure | null;
  onClose: () => void;
  announce: (message: string) => void;
}) {
  return (
    <Modal open={Boolean(fee)} onClose={onClose} title={fee ? `Edit ${fee.name}` : "Edit fee"}>
      {fee ? <EditFeeForm key={fee.id} fee={fee} onClose={onClose} announce={announce} /> : null}
    </Modal>
  );
}

function EditFeeForm({
  fee,
  onClose,
  announce,
}: {
  fee: FeeStructure;
  onClose: () => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(fee.name);
  const [amount, setAmount] = useState(fee.amount);
  const [optional, setOptional] = useState(fee.is_optional);
  const [error, setError] = useState<string | null>(null);
  const clean = amount.replace(/[,\s₦]/g, "");
  const amountOk = Number(clean) > 0;
  const where = fee.class_level_name ?? "every class";

  const save = useMutation({
    mutationFn: () =>
      financeApi.feeStructures.update(fee.id, {
        name: name.trim(),
        amount: clean,
        ...(fee.is_billed ? {} : { is_optional: optional }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["finance", "fee-structures"] });
      void qc.invalidateQueries({ queryKey: ["finance", "unbilled"] });
      announce(`${name.trim()} for ${where} saved.`);
      onClose();
    },
    onError: (err) => setError(formatApiError(err, "Could not save the fee. Try again.")),
  });

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim() && amountOk && !save.isPending) save.mutate();
      }}
    >
      <p className="text-sm text-ink/75">For {where}.</p>
      <div>
        <Label htmlFor="edit-fee-name">Name</Label>
        <Input id="edit-fee-name" value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <div>
        <Label htmlFor="edit-fee-amount">Amount per student (₦)</Label>
        <Input
          id="edit-fee-amount"
          className="font-mono"
          inputMode="decimal"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
        {fee.is_billed ? (
          <p className="mt-1 text-sm text-ink/75">
            Students already billed keep the amount on their invoice; a new amount applies to bills made from now on.
          </p>
        ) : null}
      </div>
      <div>
        <label className="inline-flex min-h-11 items-center gap-3 text-sm font-semibold">
          <input
            type="checkbox"
            className="h-4 w-4 accent-[var(--color-accent-1)]"
            checked={optional}
            disabled={fee.is_billed}
            aria-describedby={fee.is_billed ? "edit-fee-optional-locked" : undefined}
            onChange={(e) => setOptional(e.target.checked)}
          />
          Optional: parents choose whether to pay it
        </label>
        {fee.is_billed ? (
          <p id="edit-fee-optional-locked" className="pl-7 text-sm text-ink/75">
            Already on invoices, so it stays {fee.is_optional ? "optional" : "required"}.
          </p>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" className="min-h-11" disabled={!name.trim() || !amountOk || save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        <Button type="button" variant="ghost" className="min-h-11" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * This term's fees, one card per fee (Tuition, Bus fare…) listing what each
 * class pays, then what each class pays in total.
 */
export function FeeGroups({
  fees,
  levels,
  onAddMore,
  announce,
}: {
  fees: FeeStructure[];
  levels: ClassLevel[];
  onAddMore: (draft: FeeDraft) => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState<FeeStructure | null>(null);
  const [deleting, setDeleting] = useState<FeeStructure | null>(null);
  const [error, setError] = useState<string | null>(null);
  const groups = groupFees(fees, levels);

  const remove = useMutation({
    mutationFn: (fee: FeeStructure) => financeApi.feeStructures.remove(fee.id),
    onSuccess: (_d, fee) => {
      setDeleting(null);
      setError(null);
      void qc.invalidateQueries({ queryKey: ["finance", "fee-structures"] });
      void qc.invalidateQueries({ queryKey: ["finance", "unbilled"] });
      announce(`${fee.name} for ${fee.class_level_name ?? "every class"} deleted.`);
    },
    onError: (err) => {
      setDeleting(null);
      setError(formatApiError(err, "Could not delete the fee."));
    },
  });

  // What each class pays: required total, plus optional extras.
  const everyClass = fees.filter((f) => !f.class_level);
  const totals = levels.map((level) => {
    const own = [...fees.filter((f) => f.class_level === level.id), ...everyClass];
    const required = own.filter((f) => !f.is_optional).reduce((sum, f) => sum + Number(f.amount), 0);
    const optional = own.filter((f) => f.is_optional).reduce((sum, f) => sum + Number(f.amount), 0);
    return { level, required, optional, count: own.length };
  });

  return (
    <div className="space-y-6">
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}

      <h2 id="fee-groups-title" className="sr-only">
        Fees this term
      </h2>
      <ul aria-labelledby="fee-groups-title" className="grid gap-4 lg:grid-cols-2">
        {groups.map((group) => {
          const covered = new Set(group.fees.map((f) => f.class_level));
          const missing = covered.has(null) ? [] : levels.filter((l) => !covered.has(l.id));
          return (
            <li
              key={group.key}
              className="space-y-3 rounded-[var(--radius-nb)] border border-ink bg-paper-card p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="flex flex-wrap items-center gap-2 font-heading text-base font-semibold">
                    {group.name}
                    {group.optional ? <Badge variant="info">Optional</Badge> : null}
                  </h3>
                  <p className="text-sm text-ink/75">{groupSummary(group, levels)}</p>
                </div>
                {missing.length ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    className="min-h-11"
                    onClick={() =>
                      onAddMore({
                        name: group.name,
                        amount: group.fees[0]?.amount,
                        optional: group.optional,
                        classIds: missing.map((l) => l.id),
                      })
                    }
                  >
                    Add to {missing.length === 1 ? missing[0].name : `${missing.length} more classes`}
                  </Button>
                ) : null}
              </div>
              <ul className="divide-y divide-rule border-t border-rule">
                {group.fees.map((fee) => (
                  <li key={fee.id} className="flex items-center gap-3 py-1.5 text-sm">
                    <span className="min-w-0 flex-1">{fee.class_level_name ?? "Every class"}</span>
                    {fee.is_billed ? <span className="text-xs text-ink/70">Billed</span> : null}
                    <span className="font-mono">{naira(fee.amount)}</span>
                    <span className="flex gap-1">
                      <EditButton label={`${fee.name} for ${fee.class_level_name ?? "every class"}`} onClick={() => setEditing(fee)} />
                      <DeleteButton
                        label={`${fee.name} for ${fee.class_level_name ?? "every class"}`}
                        disabled={remove.isPending || fee.is_billed}
                        title={fee.is_billed ? "Already on invoices, so it can't be deleted" : "Delete"}
                        onClick={() => setDeleting(fee)}
                      />
                    </span>
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ul>

      <section aria-labelledby="class-totals-title" className="space-y-2">
        <h2 id="class-totals-title" className="font-heading text-lg font-semibold">
          What each class pays this term
        </h2>
        <div className="overflow-x-auto rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-ink bg-paper-tint/60">
              <tr>
                <th scope="col" className="px-4 py-2 font-semibold">Class</th>
                <th scope="col" className="px-4 py-2 text-right font-semibold">Required</th>
                <th scope="col" className="px-4 py-2 text-right font-semibold">Optional extras</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {totals.map(({ level, required, optional, count }) => (
                <tr key={level.id}>
                  <th scope="row" className="px-4 py-2 font-medium">{level.name}</th>
                  <td className="px-4 py-2 text-right font-mono">
                    {count ? formatNaira(required) : <span className="font-sans text-danger-ink">No fees yet</span>}
                  </td>
                  <td className="px-4 py-2 text-right font-mono text-ink/75">{optional ? `up to ${formatNaira(optional)}` : "None"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <EditFeeModal fee={editing} onClose={() => setEditing(null)} announce={announce} />
      <ConfirmDeleteModal
        open={Boolean(deleting)}
        onClose={() => setDeleting(null)}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting);
        }}
        title="Delete fee"
        description={
          deleting
            ? `Delete ${deleting.name} for ${deleting.class_level_name ?? "every class"}? Nobody has been billed for it yet.`
            : ""
        }
        pending={remove.isPending}
        confirmLabel="Delete"
      />
    </div>
  );
}
