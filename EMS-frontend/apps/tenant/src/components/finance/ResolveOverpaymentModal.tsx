"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Input, Label, Money, Select, Textarea } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { formatApiError } from "@/lib/api/errors";
import { financeApi } from "@/lib/api/finance";
import { formatNaira } from "@/lib/format-money";

type Mode = "credit" | "refund";

/**
 * Carry an overpayment to another invoice of the same student, or record
 * that it was refunded (item 10d). Opens on one invoice.
 */
export function ResolveOverpaymentModal({
  invoiceId,
  onClose,
  onDone,
}: {
  invoiceId: string | null;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const info = useQuery({
    queryKey: ["finance", "overpayment", invoiceId],
    queryFn: () => financeApi.invoiceOverpayment(invoiceId!),
    enabled: Boolean(invoiceId),
  });
  const [mode, setMode] = useState<Mode>("credit");
  const [target, setTarget] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("bank_transfer");
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");

  const data = info.data;
  const available = Number(data?.unresolved ?? 0);
  const targets = data?.targets ?? [];
  const chosen = targets.find((t) => t.invoice_id === target);

  // Sensible defaults once the numbers arrive: the newest open invoice, and
  // as much as both sides allow.
  useEffect(() => {
    if (!data) return;
    const first = data.targets[0];
    setMode(first ? "credit" : "refund");
    setTarget(first?.invoice_id ?? "");
    const cap = first
      ? Math.min(Number(data.unresolved), Number(first.outstanding_amount))
      : Number(data.unresolved);
    setAmount(cap > 0 ? cap.toFixed(2) : "");
    setReference("");
    setReason("");
  }, [data]);

  const save = useMutation({
    mutationFn: () =>
      mode === "credit"
        ? financeApi.creditOverpayment(invoiceId!, { target_invoice: target, amount, note: reason })
        : financeApi.refundOverpayment(invoiceId!, { amount, method, reference, reason }),
    onSuccess: async (row) => {
      await queryClient.invalidateQueries({ queryKey: ["finance"] });
      onDone(
        row.kind === "credit"
          ? `${formatNaira(Number(row.amount))} carried to ${row.target_term_name}`
          : `Refund of ${formatNaira(Number(row.amount))} recorded`,
      );
    },
  });

  const numeric = Number(amount);
  const cap = mode === "credit" && chosen ? Math.min(available, Number(chosen.outstanding_amount)) : available;
  const valid =
    numeric > 0 &&
    numeric <= cap + 0.001 &&
    (mode === "credit" ? Boolean(target) : reason.trim().length > 0);

  return (
    <Modal
      open={invoiceId !== null}
      onClose={() => !save.isPending && onClose()}
      title="Resolve overpayment"
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose} disabled={save.isPending}>
            Not now
          </Button>
          <Button size="sm" onClick={() => save.mutate()} disabled={!valid || save.isPending}>
            {save.isPending ? "Saving…" : mode === "credit" ? "Carry over" : "Record refund"}
          </Button>
        </>
      }
    >
      {info.isLoading ? (
        <p className="text-sm text-ink/70">Loading…</p>
      ) : info.isError ? (
        <p role="alert" className="text-sm text-danger-ink">{formatApiError(info.error, "Could not load this invoice")}</p>
      ) : data ? (
        <div className="space-y-4 text-sm">
          <p>
            {data.student_name} paid <Money amount={available} /> more than this invoice.
          </p>
          {available <= 0 ? (
            <p className="text-ink/70">Nothing is left to resolve on this invoice.</p>
          ) : (
            <>
              <fieldset className="flex flex-wrap gap-4">
                <legend className="sr-only">What to do with it</legend>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="resolve-mode"
                    checked={mode === "credit"}
                    onChange={() => setMode("credit")}
                    disabled={targets.length === 0}
                  />
                  Carry to another invoice
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="resolve-mode"
                    checked={mode === "refund"}
                    onChange={() => setMode("refund")}
                  />
                  Record a refund
                </label>
              </fieldset>
              {targets.length === 0 ? (
                <p className="text-ink/70">
                  This student has no other invoice with a balance. Generate next term&apos;s invoice
                  first to carry the money over, or record a refund.
                </p>
              ) : null}

              {mode === "credit" && targets.length > 0 ? (
                <div>
                  <Label htmlFor="resolve-target">Invoice</Label>
                  <Select id="resolve-target" value={target} onChange={(e) => setTarget(e.target.value)}>
                    {targets.map((t) => (
                      <option key={t.invoice_id} value={t.invoice_id}>
                        {t.term_name} · owes {formatNaira(Number(t.outstanding_amount))}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : null}

              {mode === "refund" ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label htmlFor="resolve-method">Paid back by</Label>
                    <Select id="resolve-method" value={method} onChange={(e) => setMethod(e.target.value)}>
                      <option value="bank_transfer">Bank transfer</option>
                      <option value="cash">Cash</option>
                      <option value="paystack">Paystack refund</option>
                    </Select>
                  </div>
                  <div>
                    <Label htmlFor="resolve-reference">Reference (optional)</Label>
                    <Input
                      id="resolve-reference"
                      value={reference}
                      maxLength={100}
                      onChange={(e) => setReference(e.target.value)}
                    />
                  </div>
                </div>
              ) : null}

              <div>
                <Label htmlFor="resolve-amount">Amount (₦)</Label>
                <Input
                  id="resolve-amount"
                  inputMode="decimal"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
                <p className="mt-1 text-xs text-ink/70">Up to {formatNaira(cap)}.</p>
              </div>
              <div>
                <Label htmlFor="resolve-reason">
                  {mode === "refund" ? "Who was refunded, and why" : "Note (optional)"}
                </Label>
                <Textarea
                  id="resolve-reason"
                  rows={2}
                  maxLength={300}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </div>
              {mode === "refund" && method === "paystack" ? (
                <p className="text-xs text-ink/70">
                  Make the refund in the Paystack dashboard first; this only records it.
                </p>
              ) : null}
            </>
          )}
          {save.isError ? (
            <p role="alert" className="text-danger-ink">
              {formatApiError(save.error, "Could not save")}
            </p>
          ) : null}
        </div>
      ) : null}
    </Modal>
  );
}
