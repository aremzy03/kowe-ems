"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, Label, Money, Textarea } from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type ReversalRequest } from "@/lib/api/finance";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

type Decision = { type: "approve" | "decline"; request: ReversalRequest };

/**
 * Receipts a bursar asked to have reversed (item 10i). Admins reverse or
 * decline; a bursar sees their own requests waiting. Hidden when empty.
 */
export function ReversalRequestsPanel() {
  const { role } = useAppSession();
  const isAdmin = role === "admin";
  const base = useFinanceBase();
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["finance", "reversal-requests", "pending"],
    queryFn: () => financeApi.reversalRequests("pending"),
  });
  const [decision, setDecision] = useState<Decision | null>(null);
  const [note, setNote] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const decide = useMutation({
    mutationFn: (d: Decision) =>
      d.type === "approve"
        ? financeApi.approveReversalRequest(d.request.id, note.trim())
        : financeApi.declineReversalRequest(d.request.id, note.trim()),
    onSuccess: (_row, d) => {
      setDecision(null);
      setToast(d.type === "approve" ? "Receipt reversed." : "Request declined; the receipt stays.");
      void qc.invalidateQueries({ queryKey: ["finance"] });
    },
  });
  const rows = list.data?.results ?? [];
  if (rows.length === 0) return <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />;

  return (
    <section id="reversal-requests" aria-labelledby="reversal-heading" className="space-y-2 scroll-mt-6">
      <h2 id="reversal-heading" className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
        {isAdmin ? "Reversal requests" : "Your reversal requests"}
      </h2>
      <p className="text-sm text-ink/70">
        {isAdmin
          ? "The bursar asked for these receipts to be reversed. Until you decide, the money still counts as paid."
          : "Waiting for a school admin. Until they decide, the money still counts as paid."}
      </p>
      <Card className="overflow-hidden">
        <ul className="divide-y divide-rule">
          {rows.map((row) => (
            <li key={row.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 text-sm">
              <span className="min-w-0">
                <span className="font-semibold">{row.student_name}</span>{" "}
                <Money amount={Number(row.payment_amount)} /> {row.method ? row.method.toLowerCase() : ""}{" "}
                <span className="text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                  {row.receipt_number}
                </span>
                <span className="block text-ink/75">
                  “{row.reason}” · {row.requested_by_name} ·{" "}
                  <Link href={`${base}/invoices/${row.invoice_id}`} className="underline">
                    Invoice
                  </Link>
                </span>
              </span>
              {isAdmin ? (
                <span className="flex gap-2">
                  <Button
                    size="sm"
                    variant="destructive"
                    onClick={() => {
                      setNote("");
                      decide.reset();
                      setDecision({ type: "approve", request: row });
                    }}
                  >
                    Reverse
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      setNote("");
                      decide.reset();
                      setDecision({ type: "decline", request: row });
                    }}
                  >
                    Decline
                  </Button>
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      </Card>
      <Modal
        open={decision !== null}
        onClose={() => !decide.isPending && setDecision(null)}
        title={decision?.type === "approve" ? "Reverse this receipt?" : "Keep this receipt?"}
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setDecision(null)} disabled={decide.isPending}>
              Back
            </Button>
            <Button
              size="sm"
              variant={decision?.type === "approve" ? "destructive" : "primary"}
              disabled={decide.isPending || (decision?.type === "decline" && !note.trim())}
              onClick={() => decision && decide.mutate(decision)}
            >
              {decide.isPending ? "Saving…" : decision?.type === "approve" ? "Reverse receipt" : "Decline request"}
            </Button>
          </>
        }
      >
        {decision ? (
          <div className="space-y-3 text-sm">
            <p>
              <Money amount={Number(decision.request.payment_amount)} /> for {decision.request.student_name},
              receipt <span style={{ fontFamily: "var(--font-mono)" }}>{decision.request.receipt_number}</span>.
              {decision.type === "approve"
                ? " The payment is marked reversed and the invoice balance goes back up."
                : " The receipt stays and the bursar sees your reason."}
            </p>
            <div>
              <Label htmlFor="reversal-note">
                {decision.type === "approve" ? "Note (optional)" : "Why the receipt stays"}
              </Label>
              <Textarea id="reversal-note" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            {decide.isError ? (
              <p role="alert" className="text-danger-ink">{formatApiError(decide.error, "Could not save")}</p>
            ) : null}
          </div>
        ) : null}
      </Modal>
      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </section>
  );
}
