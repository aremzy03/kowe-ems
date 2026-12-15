"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  Money,
  PageHeader,
  SectionError,
} from "@/components/ui";
import {
  financeApi,
  type GatewayCheckResult,
  type Invoice,
  type Payment,
} from "@/lib/api/finance";
import { formatDateTime } from "@/lib/format-date";
import { useParentChildren } from "@/lib/parent/children";
import { CheckGatewayButton } from "@/components/finance/CheckGatewayButton";
import { ReceiptButton } from "@/components/finance/ReceiptButton";

const STATUS_LABEL: Record<string, string> = {
  success: "Paid",
  pending: "Not confirmed",
  failed: "Failed",
  reversed: "Reversed",
};

function methodLabel(payment: Payment): string {
  if (payment.gateway !== "manual") return "Paystack";
  return payment.method === "bank_transfer" ? "Bank transfer" : "Cash";
}

/** Payment attempts on one invoice, with dates and a status check for unconfirmed Paystack ones. */
function PaymentRows({
  payments,
  checks,
  onCheck,
}: {
  payments: Payment[];
  checks: Record<string, GatewayCheckResult>;
  onCheck: (id: string, result: GatewayCheckResult) => void;
}) {
  return (
    <ul className="space-y-2 border-t border-ink/15 pt-3 text-sm">
      {payments.map((payment) => {
        const online = payment.gateway !== "manual";
        const unconfirmed = online && payment.status === "pending";
        const check = checks[payment.id];
        const when = payment.status === "success" ? payment.paid_at : payment.created_at;
        return (
          <li key={payment.id} className="space-y-2">
            <div className="flex flex-wrap items-start justify-between gap-2 text-ink/80">
              <span>
                <span className={unconfirmed ? "font-semibold text-ink" : undefined}>
                  {STATUS_LABEL[payment.status] ?? payment.status}
                </span>{" "}
                · {methodLabel(payment)}
                <span className="block text-xs text-ink/70">{formatDateTime(when)}</span>
              </span>
              <span className="flex items-center gap-2" style={{ fontFamily: "var(--font-mono)" }}>
                <Money amount={Number(payment.amount ?? 0)} />
                {payment.receipt_number ? (
                  <ReceiptButton
                    paymentId={payment.id}
                    receiptNumber={payment.receipt_number}
                    mine
                  />
                ) : null}
              </span>
            </div>
            {unconfirmed ? (
              <div className="rounded-md border-2 border-ink bg-wash-warning p-3 text-sm">
                <p>
                  The school hasn&apos;t received confirmation of this payment yet. If money left
                  your account, <strong>don&apos;t pay again</strong>. Check its status first.
                </p>
                <div className="mt-2">
                  <CheckGatewayButton
                    paymentId={payment.id}
                    mine
                    variant="secondary"
                    label="Check payment status"
                    onResult={(result) => onCheck(payment.id, result)}
                  />
                </div>
                <p className="mt-2 text-xs text-ink/70">
                  Still not confirmed? Give the bursar this reference:{" "}
                  <span style={{ fontFamily: "var(--font-mono)" }}>{payment.reference}</span>
                </p>
              </div>
            ) : null}
            {check ? (
              <p
                role="status"
                className={
                  check.outcome === "paid" || check.outcome === "already_paid"
                    ? "text-sm text-success-ink"
                    : "text-sm text-ink/80"
                }
              >
                {check.message}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function feeVariant(status?: string): "success" | "warning" | "danger" | "info" {
  const s = (status ?? "").toLowerCase();
  if (s.includes("paid") && !s.includes("un")) return "success";
  if (s.includes("partial")) return "warning";
  if (s.includes("overdue")) return "danger";
  return "info";
}

function balanceOf(inv: Invoice): number {
  if (inv.outstanding_amount != null && inv.outstanding_amount !== "") {
    const remaining = Number(inv.outstanding_amount);
    return Number.isFinite(remaining) ? Math.max(0, remaining) : 0;
  }
  const due = Number(inv.amount_due ?? inv.total_amount ?? 0);
  const paid = Number(inv.amount_paid ?? 0);
  return Math.max(0, due - paid);
}

const INVOICE_STATUS: Record<string, string> = {
  unpaid: "Unpaid",
  partially_paid: "Part paid",
  paid: "Paid",
  cancelled: "Cancelled",
};

export default function ParentFeesPage() {
  const { selected, children } = useParentChildren();
  const { data, isLoading, error: fetchError, refetch } = useQuery({
    queryKey: ["finance", "my-invoices"],
    queryFn: () => financeApi.myInvoices(),
  });
  const allInvoices = useMemo(() => data ?? [], [data]);
  // Only when there's nothing to show: a failed refresh keeps the last list.
  const error = data === undefined ? fetchError : null;
  // Follow the child chip, with an "All children" option (item 12h).
  const [everyone, setEveryone] = useState(false);
  const several = children.length > 1;
  const invoices = useMemo(
    () =>
      several && !everyone && selected
        ? allInvoices.filter((inv) => inv.student === selected.id)
        : allInvoices,
    [allInvoices, several, everyone, selected],
  );
  const [picked, setPicked] = useState<string[]>([]);
  // Check results live here: a checked row can change status and lose its box.
  const [checks, setChecks] = useState<Record<string, GatewayCheckResult>>({});

  const openInvoices = useMemo(
    () => invoices.filter((inv) => balanceOf(inv) > 0),
    [invoices],
  );
  const selectedInvoices = openInvoices.filter((inv) => picked.includes(inv.id));
  const selectedTotal = selectedInvoices.reduce(
    (sum, inv) => sum + balanceOf(inv),
    0,
  );

  function toggle(id: string) {
    setPicked((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  const payHref =
    selectedInvoices.length === 1
      ? `/parent/fees/pay?invoice=${selectedInvoices[0].id}`
      : `/parent/fees/pay?invoices=${selectedInvoices.map((inv) => inv.id).join(",")}`;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-4">
      <PageHeader
        title="Fees"
        description={
          (several && !everyone && selected
            ? `Invoices for ${selected.name}. `
            : "Invoices for your linked children. ") + "Tick more than one to pay them together."
        }
      />
      {several ? (
        <div className="flex gap-2" role="group" aria-label="Whose invoices">
          <Button size="sm" variant={everyone ? "ghost" : "primary"} aria-pressed={!everyone} onClick={() => setEveryone(false)}>
            {selected ? `Only ${selected.name}` : "Selected child"}
          </Button>
          <Button size="sm" variant={everyone ? "primary" : "ghost"} aria-pressed={everyone} onClick={() => setEveryone(true)}>
            All children
          </Button>
        </div>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-ink/70">Loading invoices…</p>
      ) : null}
      {error ? (
        <SectionError what="your invoices" error={error} onRetry={() => void refetch()} />
      ) : null}

      {selectedInvoices.length > 0 ? (
        <Card>
          <CardBody className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm text-ink/70">
                {selectedInvoices.length === 1
                  ? "1 invoice selected"
                  : `${selectedInvoices.length} invoices selected`}
              </p>
              <p className="text-lg font-bold">
                <Money amount={selectedTotal} />
              </p>
            </div>
            <Link href={payHref}>
              <Button size="sm">
                {selectedInvoices.length > 1 ? "Pay together" : "Pay selected"}
              </Button>
            </Link>
          </CardBody>
        </Card>
      ) : null}

      {isLoading || error ? null : invoices.length === 0 ? (
        <Card>
          <CardBody>
            <p className="text-ink/75">No invoices for your linked children.</p>
          </CardBody>
        </Card>
      ) : (
        <ul className="space-y-3">
          {invoices.map((inv) => {
            const balance = balanceOf(inv);
            const chargeName = inv.line_items
              ?.map((item) => item.name)
              .filter(Boolean)
              .join(", ");
            return (
              <li key={inv.id}>
                <Card>
                  <CardBody className="space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                          {inv.student_name ?? "Student"}
                        </p>
                        <p className="text-sm text-ink/70">
                          {[inv.session_name, inv.term_name].filter(Boolean).join(" · ") ||
                            "Invoice"}
                          {chargeName ? ` · ${chargeName}` : ""}
                        </p>
                      </div>
                      <span className="flex flex-wrap gap-1.5">
                        {inv.is_optional ? <Badge variant="info">Optional</Badge> : null}
                        <Badge variant={feeVariant(inv.status)}>
                          {INVOICE_STATUS[inv.status ?? ""] ?? inv.status ?? "—"}
                        </Badge>
                      </span>
                    </div>
                    {inv.is_optional && inv.status !== "paid" ? (
                      <p className="text-sm text-ink/75">
                        Pay this only if you want it. Leaving it unpaid is fine and is never counted as owed.
                      </p>
                    ) : null}
                    <div className="flex flex-wrap items-end justify-between gap-3">
                      <div>
                        <p className="text-sm text-ink/70">{inv.is_optional ? "Amount" : "Amount due"}</p>
                        <p className="font-semibold">
                          <Money
                            amount={Number(inv.total_amount ?? inv.amount_due ?? 0)}
                          />
                        </p>
                        <p className="mt-1 text-sm text-ink/70">Balance</p>
                        <p className="text-lg font-bold">
                          <Money amount={balance} />
                        </p>
                      </div>
                      {balance > 0 ? (
                        <label className="flex items-center gap-2 text-sm font-medium">
                          <input
                            type="checkbox"
                            checked={picked.includes(inv.id)}
                            onChange={() => toggle(inv.id)}
                          />
                          Include
                        </label>
                      ) : null}
                    </div>
                    {(inv.payments ?? []).length > 0 ? (
                      <PaymentRows
                        payments={inv.payments ?? []}
                        checks={checks}
                        onCheck={(id, result) =>
                          setChecks((current) => ({ ...current, [id]: result }))
                        }
                      />
                    ) : null}
                  </CardBody>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
