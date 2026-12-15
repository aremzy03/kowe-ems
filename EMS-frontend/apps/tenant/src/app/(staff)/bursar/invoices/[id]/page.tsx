"use client";

import { formatShortDay } from "@/lib/format-date";
import Link from "next/link";
import { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PaymentsTable } from "@/components/finance/PaymentsTable";
import { ResolveOverpaymentModal } from "@/components/finance/ResolveOverpaymentModal";
import {
  Badge,
  Button,
  buttonClass,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Money,
  PageHeader,
  Table,
  TBody,
  TD,
  Textarea,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { financeApi, type InvoiceLineItem } from "@/lib/api/finance";
import { formatApiError } from "@/lib/api/errors";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

function moneyAmount(value?: string): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function statusLabel(status?: string): string {
  if (status === "paid") return "Paid";
  if (status === "partially_paid") return "Partially paid";
  if (status === "unpaid") return "Unpaid";
  if (status === "cancelled") return "Cancelled";
  return status || "—";
}

function statusVariant(status?: string): "success" | "warning" | "info" | "default" {
  if (status === "cancelled") return "default";
  if (status === "paid") return "success";
  if (status === "partially_paid") return "warning";
  return "info";
}

function termLabel(session?: string, term?: string): string {
  return [session, term].filter(Boolean).join(" · ") || "—";
}

type Action =
  | { type: "cancel" }
  | { type: "add" }
  | { type: "remove"; line: InvoiceLineItem };

export default function BursarInvoiceDetailPage() {
  const financeBase = useFinanceBase();
  const params = useParams<{ id: string }>();
  const invoiceId = params.id;
  const { role } = useAppSession();
  const isAdmin = role === "admin";
  const qc = useQueryClient();
  const [action, setAction] = useState<Action | null>(null);
  const [reason, setReason] = useState("");
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const [resolving, setResolving] = useState(false);

  function openAction(next: Action) {
    setReason("");
    setDescription("");
    setAmount("");
    act.reset();
    setAction(next);
  }

  const act = useMutation({
    mutationFn: (a: Action) => {
      if (a.type === "cancel") return financeApi.cancelInvoice(invoiceId, reason.trim());
      if (a.type === "add")
        return financeApi.addInvoiceLine(invoiceId, {
          description: description.trim(),
          amount: amount.trim(),
          reason: reason.trim(),
        });
      return financeApi.removeInvoiceLine(invoiceId, a.line.id, reason.trim());
    },
    onSuccess: (updated, a) => {
      qc.setQueryData(["finance", "invoice", invoiceId], updated);
      void qc.invalidateQueries({ queryKey: ["finance"] });
      setAction(null);
      setToast(
        a.type === "cancel"
          ? "Invoice cancelled. It no longer counts in any total."
          : a.type === "add"
            ? "Charge added to the invoice."
            : `Removed “${a.line.name}” from the invoice.`,
      );
    },
  });

  const invoice = useQuery({
    queryKey: ["finance", "invoice", invoiceId],
    queryFn: () => financeApi.getInvoice(invoiceId),
    enabled: Boolean(invoiceId),
  });

  const data = invoice.data;
  const balance = moneyAmount(data?.outstanding_amount);
  const payments = data?.payments ?? [];
  const cancelled = data?.status === "cancelled";
  const editable = isAdmin && data && !cancelled && data.status !== "paid";
  const canCancel = isAdmin && data && !cancelled && moneyAmount(data.amount_paid) === 0;
  const removed = data?.removed_lines ?? [];
  const actionValid =
    reason.trim().length > 0 &&
    (action?.type !== "add" || (description.trim().length > 0 && Number(amount) > 0));

  return (
    <div className="space-y-6">
      <PageHeader
        title={data?.student_name || "Invoice"}
        description={
          data
            ? [data.admission_number, termLabel(data.session_name, data.term_name)]
                .filter(Boolean)
                .join(" · ") || "Line items and payment history"
            : "Line items and payment history"
        }
        actions={
          <div className="flex flex-col items-start gap-3 sm:items-end">
            {/* Where to go: plain links. What to do: buttons, the main one last and filled. */}
            <nav aria-label="Related pages" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
              <Link href={`${financeBase}/invoices`} className="font-medium text-ink underline">
                All invoices
              </Link>
              {data?.student ? (
                <Link
                  href={`${financeBase}/students/${data.student}`}
                  className="font-medium text-ink underline"
                >
                  Fee history
                </Link>
              ) : null}
            </nav>
            <div className="flex flex-wrap gap-2 sm:justify-end">
              {data && !cancelled ? (
                <Link
                  href={`${financeBase === "/bursar" ? "/bursar" : "/admin/finance"}/discounts?student=${data.student ?? ""}&term=${data.term ?? ""}`}
                  className={buttonClass({ variant: "secondary", size: "sm" })}
                >
                  {isAdmin ? "Add discount" : "Propose discount"}
                </Link>
              ) : null}
              {editable ? (
                <Button size="sm" variant="secondary" onClick={() => openAction({ type: "add" })}>
                  Add charge
                </Button>
              ) : null}
              {canCancel ? (
                <Button size="sm" variant="secondary" onClick={() => openAction({ type: "cancel" })}>
                  Cancel invoice
                </Button>
              ) : null}
              {data && balance > 0 && !cancelled ? (
                <Link
                  href={`${financeBase}/payments/manual?invoice=${data.id}`}
                  className={buttonClass({ size: "sm" })}
                >
                  Record payment
                </Link>
              ) : null}
            </div>
          </div>
        }
      />

      {invoice.isLoading ? (
        <p className="text-sm text-ink/70">Loading invoice…</p>
      ) : invoice.error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(invoice.error, "Could not load this invoice")}
        </p>
      ) : data ? (
        <>
          {cancelled ? (
            <div className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-ink/[0.06] px-4 py-3 text-sm">
              <p className="font-semibold">Cancelled — not counted in any total and can&apos;t be paid.</p>
              <p className="mt-1 text-ink/75">
                {[
                  data.cancelled_by_name ? `By ${data.cancelled_by_name}` : null,
                  data.cancelled_at ? formatShortDay(data.cancelled_at) : null,
                ]
                  .filter(Boolean)
                  .join(", ")}
                {data.cancel_reason ? `: “${data.cancel_reason}”` : ""}
              </p>
            </div>
          ) : null}
          <div className="grid gap-3 sm:grid-cols-3">
            <Card>
              <CardBody>
                <p className="text-sm text-ink/70">Amount</p>
                <p className="mt-1 text-lg font-bold">
                  <Money amount={moneyAmount(data.total_amount)} />
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardBody>
                <p className="text-sm text-ink/70">Paid</p>
                <p className="mt-1 text-lg font-bold">
                  <Money amount={moneyAmount(data.amount_paid)} />
                </p>
                <p className="mt-1 text-xs text-ink/70">
                  Successful payments only. Pending Paystack is not counted.
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-sm text-ink/70">Balance</p>
                  <p className="mt-1 text-lg font-bold">
                    <Money amount={balance} />
                  </p>
                </div>
                <span className="inline-flex flex-wrap gap-1.5">
                  {data.is_optional ? <Badge variant="info">Optional: never chased if unpaid</Badge> : null}
                  <Badge variant={statusVariant(data.status)}>
                    {statusLabel(data.status)}
                  </Badge>
                </span>
              </CardBody>
            </Card>
          </div>

          {moneyAmount(data.overpaid_amount) > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 text-sm">
              <p>
                This invoice was overpaid by <Money amount={moneyAmount(data.overpaid_amount)} />,
                usually two payments for the same fees. Carry it to the student&apos;s next bill or
                record the refund.
              </p>
              <Button size="sm" variant="secondary" onClick={() => setResolving(true)}>
                Resolve
              </Button>
            </div>
          ) : null}

          {(data.overpayment_resolutions ?? []).length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Overpayment carried over or refunded</CardTitle>
              </CardHeader>
              <CardBody>
                <ul className="space-y-2 text-sm">
                  {(data.overpayment_resolutions ?? []).map((row) => (
                    <li key={row.id} className="flex flex-wrap justify-between gap-2">
                      <span>
                        {row.kind === "credit" ? (
                          <>
                            Carried to{" "}
                            {row.target_invoice ? (
                              <Link href={`${financeBase}/invoices/${row.target_invoice}`} className="underline">
                                {row.target_term_name}
                              </Link>
                            ) : (
                              row.target_term_name
                            )}
                            {row.receipt_number ? (
                              <span className="text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                                {" "}
                                {row.receipt_number}
                              </span>
                            ) : null}
                          </>
                        ) : (
                          <>
                            Refunded by {row.refund_method_label.toLowerCase()}
                            {row.refund_reference ? ` (${row.refund_reference})` : ""}
                          </>
                        )}
                        <span className="block text-xs text-ink/70">
                          {[row.reason, row.created_by_name,
                            formatShortDay(row.created_at)]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </span>
                      <Money amount={moneyAmount(row.amount)} />
                    </li>
                  ))}
                </ul>
              </CardBody>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle>Line items</CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              {(data.line_items ?? []).length === 0 ? (
                <p className="p-4 text-sm text-ink/70">No line items on this invoice.</p>
              ) : (
                <Table>
                  <THead>
                    <TR>
                      <TH>Item</TH>
                      <TH className="text-right">Amount</TH>
                      {editable ? (
                        <TH>
                          <span className="sr-only">Actions</span>
                        </TH>
                      ) : null}
                    </TR>
                  </THead>
                  <TBody>
                    {(data.line_items ?? []).map((item) => (
                      <TR key={item.id}>
                        <TD>
                          <span>{item.name || "Fee"}</span>
                          {item.kind && item.kind !== "fee" ? (
                            <Badge className="ml-2" variant={item.kind === "adjustment" ? "success" : "info"}>
                              {item.kind_label ?? ""}
                            </Badge>
                          ) : null}
                          {item.kind !== "fee" && item.added_reason ? (
                            <span className="block text-xs text-ink/70">
                              {item.added_reason}
                              {item.added_by_name ? ` · ${item.added_by_name}` : ""}
                            </span>
                          ) : null}
                        </TD>
                        <TD className="text-right">
                          <Money amount={moneyAmount(item.amount)} />
                        </TD>
                        {editable ? (
                          <TD className="text-right">
                            {item.kind !== "adjustment" ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => openAction({ type: "remove", line: item })}
                              >
                                Remove
                              </Button>
                            ) : null}
                          </TD>
                        ) : null}
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardBody>
          </Card>

          {removed.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Removed from this invoice</CardTitle>
              </CardHeader>
              <CardBody>
                <ul className="space-y-2 text-sm">
                  {removed.map((item) => (
                    <li key={item.id} className="flex flex-wrap justify-between gap-2">
                      <span>
                        <span className="line-through">{item.name}</span>
                        <span className="block text-xs text-ink/70">
                          {item.removed_reason}
                          {item.removed_by_name ? ` · ${item.removed_by_name}` : ""}
                        </span>
                      </span>
                      <Money className="text-ink/70 line-through" amount={moneyAmount(item.amount)} />
                    </li>
                  ))}
                </ul>
              </CardBody>
            </Card>
          ) : null}

          {!isAdmin && !cancelled ? (
            <p className="text-sm text-ink/70">
              Only a school admin can cancel this invoice or change its lines.
            </p>
          ) : null}

          <Card>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>Payments</CardTitle>
              <Link
                href={`${financeBase}/payments?invoice=${data.id}`}
                className="text-sm font-medium text-ink underline"
              >
                Open in ledger
              </Link>
            </CardHeader>
            <CardBody className="p-0">
              <PaymentsTable
                payments={payments}
                emptyHeadline="No payments on this invoice"
                emptyBody="Record cash or a bank transfer, or wait for a parent Paystack checkout to appear here. Pending checkouts are not paid."
              />
            </CardBody>
          </Card>
        </>
      ) : null}

      <Modal
        open={action !== null}
        onClose={() => !act.isPending && setAction(null)}
        title={
          action?.type === "cancel"
            ? "Cancel this invoice?"
            : action?.type === "add"
              ? "Add a charge"
              : action?.type === "remove"
                ? `Remove “${action.line.name}”?`
                : ""
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setAction(null)} disabled={act.isPending}>
              Keep as is
            </Button>
            <Button
              size="sm"
              variant={action?.type === "add" ? "primary" : "destructive"}
              disabled={!actionValid || act.isPending}
              onClick={() => action && act.mutate(action)}
            >
              {act.isPending
                ? "Saving…"
                : action?.type === "cancel"
                  ? "Cancel invoice"
                  : action?.type === "add"
                    ? "Add charge"
                    : "Remove"}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          {action?.type === "cancel" ? (
            <p className="text-ink/80">
              Use this when the invoice was billed in error, for example the wrong class or a
              student who has left. It stays on record but no longer counts as owed, and parents
              can&apos;t pay it. Generate invoices won&apos;t bill these fees again.
            </p>
          ) : null}
          {action?.type === "remove" ? (
            <p className="text-ink/80">
              The invoice total goes down by <Money amount={moneyAmount(action.line.amount)} />. The
              line stays on record, and Generate invoices won&apos;t add it back.
            </p>
          ) : null}
          {action?.type === "add" ? (
            <div className="grid gap-3 sm:grid-cols-[1fr_10rem]">
              <div>
                <Label htmlFor="line-desc">What is it for?</Label>
                <Input
                  id="line-desc"
                  maxLength={150}
                  value={description}
                  placeholder="e.g. Lost library book"
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="line-amount">Amount (₦)</Label>
                <Input
                  id="line-amount"
                  inputMode="decimal"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))}
                />
              </div>
            </div>
          ) : null}
          <div>
            <Label htmlFor="action-reason">Reason (kept in the finance log)</Label>
            <Textarea
              id="action-reason"
              rows={2}
              maxLength={300}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          {act.isError ? <p role="alert" className="text-danger-ink">{formatApiError(act.error, "Could not save")}</p> : null}
        </div>
      </Modal>
      <ResolveOverpaymentModal
        invoiceId={resolving ? invoiceId : null}
        onClose={() => setResolving(false)}
        onDone={(message) => {
          setResolving(false);
          setToast(message);
        }}
      />
      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
