"use client";

import { formatShortDay } from "@/lib/format-date";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Label,
  Textarea,
  Badge,
  EmptyState,
  Money,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { financeApi, type Payment } from "@/lib/api/finance";
import { formatApiError } from "@/lib/api/errors";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useAuth } from "@/lib/auth/auth-provider";
import { useFinanceBase } from "@/lib/finance/use-finance-base";
import { ReceiptButton } from "@/components/finance/ReceiptButton";
import { CheckGatewayButton } from "@/components/finance/CheckGatewayButton";
import type { GatewayCheckResult } from "@/lib/api/finance";

function moneyAmount(value?: string | null): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

/** "3 Dec 2026", in local time: slicing the UTC string can show the wrong day. */
function formatWhen(iso?: string | null): string {
  return formatShortDay(iso);
}

function methodLabel(payment: Payment): string {
  if (payment.gateway === "manual") {
    if (payment.method === "bank_transfer") return "Bank transfer";
    if (payment.method === "cash") return "Cash";
    return "Manual";
  }
  if (payment.gateway === "paystack") return "Paystack";
  if (payment.gateway === "credit") return "Carried-over credit";
  return payment.gateway || "—";
}

/** Whole days since an ISO timestamp (0 when unknown). */
function daysSince(iso?: string | null): number {
  if (!iso) return 0;
  const ms = Date.now() - new Date(iso).getTime();
  return Number.isFinite(ms) ? Math.floor(ms / 86_400_000) : 0;
}

function paymentStatusLabel(status?: string): string {
  if (status === "success") return "Success";
  if (status === "pending") return "Pending";
  if (status === "failed") return "Failed";
  if (status === "reversed") return "Reversed";
  return status || "—";
}

function paymentStatusVariant(
  status?: string,
): "success" | "warning" | "danger" | "info" {
  if (status === "success") return "success";
  if (status === "pending") return "warning";
  if (status === "failed") return "danger";
  if (status === "reversed") return "danger";
  return "info";
}

export type PaymentsTableProps = {
  payments: Payment[];
  /** Ledger shows student + invoice link; invoice detail hides those columns. */
  showStudent?: boolean;
  emptyHeadline?: string;
  emptyBody?: string;
};

export function PaymentsTable({
  payments,
  showStudent = false,
  emptyHeadline = "No payments yet",
  emptyBody = "Recorded cash, transfers, and Paystack checkouts will show here.",
}: PaymentsTableProps) {
  const financeBase = useFinanceBase();
  const { role } = useAppSession();
  const myId = useAuth().profile?.id;
  const queryClient = useQueryClient();
  const [reversing, setReversing] = useState<Payment | null>(null);
  // Bursars ask an admin instead of reversing (item 10i).
  const asRequest = role !== "admin";
  const [reason, setReason] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["finance"] });
    void queryClient.invalidateQueries({ queryKey: ["academics", "student-profile"] });
  };
  const reverse = useMutation({
    mutationFn: async (args: { id: string; reason: string }): Promise<void> => {
      if (asRequest) await financeApi.requestReversal(args.id, args.reason);
      else await financeApi.reversePayment(args.id, args.reason);
    },
    onSuccess: () => {
      setReversing(null);
      setReason("");
      setToast(asRequest ? "Sent to the admins to approve." : "Payment reversed.");
      refresh();
    },
  });
  const withdraw = useMutation({
    mutationFn: (paymentId: string) => financeApi.withdrawReversalRequest(paymentId),
    onSuccess: () => {
      setToast("Request withdrawn.");
      refresh();
    },
  });
  const send = useMutation({
    mutationFn: (paymentId: string) => financeApi.sendReceipt(paymentId),
    onSuccess: (res) => setToast(res.detail),
    onError: (err) => setToast(formatApiError(err, "Could not send the receipt")),
  });
  // Only admins may void a receipt, and only a successful manual one;
  // Paystack payments are refunded through Paystack.
  const canReverse = (p: Payment) =>
    (role === "admin" || (role === "bursar" && !p.pending_reversal)) &&
    p.gateway === "manual" &&
    p.status === "success";
  const canWithdraw = (p: Payment) =>
    Boolean(p.pending_reversal) && p.status === "success" && p.pending_reversal?.requested_by_id === myId;
  const canSend = (p: Payment) => p.status === "success" && Boolean(p.receipt_number);
  const anyReversible = payments.some(canReverse);
  // Online attempts staff can re-check with Paystack.
  const canCheck = (p: Payment) =>
    (role === "admin" || role === "bursar") &&
    p.gateway === "paystack" &&
    (p.status === "pending" || p.status === "failed");
  const [checks, setChecks] = useState<Record<string, GatewayCheckResult>>({});
  const anyReceipt = payments.some((p) => Boolean(p.receipt_number));
  const showActions =
    showStudent || anyReversible || anyReceipt || payments.some(canCheck) || payments.some(canWithdraw);

  if (payments.length === 0) {
    return (
      <div className="p-4">
        <EmptyState headline={emptyHeadline} body={emptyBody} />
      </div>
    );
  }

  return (
    <>
    <Table>
      <THead>
        <TR>
          <TH>Date</TH>
          {showStudent ? <TH>Student</TH> : null}
          <TH className="text-right">Amount</TH>
          <TH>Method</TH>
          <TH>Reference / receipt</TH>
          <TH>Status</TH>
          {showActions ? <TH /> : null}
        </TR>
      </THead>
      <TBody>
        {payments.map((payment) => (
          <TR key={payment.id}>
            <TD className="whitespace-nowrap">{formatWhen(payment.paid_at || payment.created_at)}</TD>
            {showStudent ? (
              <TD>
                <div>{payment.student_name || "Student"}</div>
                {payment.admission_number ? (
                  <div
                    className="text-xs text-ink/70"
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    {payment.admission_number}
                  </div>
                ) : null}
              </TD>
            ) : null}
            <TD className="text-right">
              <Money amount={moneyAmount(payment.amount)} />
            </TD>
            <TD>{methodLabel(payment)}</TD>
            <TD>
              {payment.gateway === "manual" ? (
                // Manual rows: the teller / transfer reference staff typed;
                // the generated manual-<id> means nothing to a person.
                payment.notes ? (
                  <span style={{ fontFamily: "var(--font-mono)" }} className="text-xs">
                    {payment.notes}
                  </span>
                ) : (
                  <span className="text-xs text-ink/70">No reference</span>
                )
              ) : (
                <span style={{ fontFamily: "var(--font-mono)" }} className="text-xs">
                  {payment.reference}
                </span>
              )}
              {payment.receipt_number ? (
                <div
                  className="text-xs font-semibold"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {payment.receipt_number}
                </div>
              ) : null}
            </TD>
            <TD>
              <Badge variant={paymentStatusVariant(payment.status)}>
                {paymentStatusLabel(payment.status)}
              </Badge>
              {Number(payment.overpayment_amount ?? 0) > 0 ? (
                <div className="mt-1 text-xs text-ink/70">
                  Overpaid <Money amount={Number(payment.overpayment_amount)} />
                </div>
              ) : null}
              {payment.gateway === "paystack" && payment.status === "pending" && daysSince(payment.created_at) >= 1 ? (
                <div className="mt-1 text-xs text-ink/70">
                  Waiting {daysSince(payment.created_at)} day{daysSince(payment.created_at) === 1 ? "" : "s"}
                </div>
              ) : null}
              {checks[payment.id] ? (
                <div
                  role="status"
                  className={`mt-1 max-w-[18rem] text-xs ${
                    checks[payment.id].outcome === "paid"
                      ? "font-medium text-success-ink"
                      : checks[payment.id].outcome === "mismatch"
                        ? "text-danger-ink"
                        : "text-ink/70"
                  }`}
                >
                  {checks[payment.id].message}
                </div>
              ) : null}
              {payment.pending_reversal && payment.status === "success" ? (
                <div className="mt-1 max-w-[18rem] text-xs text-accent-2-ink">
                  Reversal requested
                  {payment.pending_reversal.requested_by_name ? ` by ${payment.pending_reversal.requested_by_name}` : ""}:{" "}
                  “{payment.pending_reversal.reason}”
                </div>
              ) : null}
              {payment.status === "reversed" && payment.reversal_reason ? (
                <div className="mt-1 max-w-[16rem] text-xs text-ink/70">
                  {payment.reversal_reason}
                </div>
              ) : null}
            </TD>
            {showActions ? (
              <TD className="whitespace-nowrap text-right">
                {payment.receipt_number ? (
                  <ReceiptButton paymentId={payment.id} receiptNumber={payment.receipt_number} />
                ) : null}
                {canCheck(payment) ? (
                  <CheckGatewayButton
                    paymentId={payment.id}
                    onResult={(r) => setChecks((prev) => ({ ...prev, [payment.id]: r }))}
                  />
                ) : null}
                {showStudent && payment.invoice ? (
                  <Link
                    href={`${financeBase}/invoices/${payment.invoice}`}
                    className="ml-2 text-sm font-medium text-ink underline"
                  >
                    Invoice
                  </Link>
                ) : null}
                {canSend(payment) ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-2"
                    disabled={send.isPending && send.variables === payment.id}
                    onClick={() => send.mutate(payment.id)}
                  >
                    {send.isPending && send.variables === payment.id ? "Sending…" : "Send to parent"}
                  </Button>
                ) : null}
                {canReverse(payment) ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-2"
                    onClick={() => {
                      reverse.reset();
                      setReason(role === "admin" ? (payment.pending_reversal?.reason ?? "") : "");
                      setReversing(payment);
                    }}
                  >
                    {asRequest ? "Request reversal" : "Reverse"}
                  </Button>
                ) : null}
                {canWithdraw(payment) && asRequest ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-2"
                    disabled={withdraw.isPending}
                    onClick={() => withdraw.mutate(payment.id)}
                  >
                    Withdraw request
                  </Button>
                ) : null}
              </TD>
            ) : null}
          </TR>
        ))}
      </TBody>
    </Table>
    <Modal
      open={reversing !== null}
      onClose={() => !reverse.isPending && setReversing(null)}
      title={asRequest ? "Ask an admin to reverse this receipt" : "Reverse payment"}
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={() => setReversing(null)} disabled={reverse.isPending}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            size="sm"
            disabled={reverse.isPending || !reason.trim()}
            onClick={() => reversing && reverse.mutate({ id: reversing.id, reason: reason.trim() })}
          >
            {reverse.isPending ? "Saving…" : asRequest ? "Send request" : "Reverse payment"}
          </Button>
        </>
      }
    >
      {reversing ? (
        <div className="space-y-3 text-sm">
          <p>
            Reverse the <Money amount={moneyAmount(reversing.amount)} />{" "}
            {methodLabel(reversing).toLowerCase()} receipt{" "}
            <span style={{ fontFamily: "var(--font-mono)" }}>{reversing.reference}</span>
            {reversing.student_name ? ` for ${reversing.student_name}` : ""}?
          </p>
          <p className="text-ink/70">
            {asRequest
              ? "Only a school admin can reverse a receipt. They are emailed and see your reason; until they decide, the money still counts as paid."
              : "Use this when a receipt was recorded by mistake. The payment stays in the ledger marked “Reversed”, the invoice balance goes back up, and the reversal is written to the finance log."}
          </p>
          <div className="space-y-1.5">
            <Label htmlFor="reverse-reason">Reason</Label>
            <Textarea
              id="reverse-reason"
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Recorded twice; the parent paid once."
            />
          </div>
          {reverse.isError ? (
            <p role="alert" className="text-danger-ink">{formatApiError(reverse.error, "Could not save")}</p>
          ) : null}
        </div>
      ) : null}
    </Modal>
    <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </>
  );
}
