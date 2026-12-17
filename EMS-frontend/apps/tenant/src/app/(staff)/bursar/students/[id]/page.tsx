"use client";

import { formatShortDay } from "@/lib/format-date";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ReceiptButton } from "@/components/finance/ReceiptButton";
import {
  Badge,
  buttonClass,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  KpiCard,
  Money,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { formatApiError } from "@/lib/api/errors";
import { financeApi } from "@/lib/api/finance";
import { formatNaira, formatNairaTotal } from "@/lib/format-money";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

const n = (value?: string | null) => Number(value ?? 0);

function statusVariant(status: string): "success" | "warning" | "info" | "default" {
  if (status === "paid") return "success";
  if (status === "partially_paid") return "warning";
  if (status === "cancelled") return "default";
  return "info";
}

function paymentMethod(p: { gateway: string; method: string | null }): string {
  if (p.gateway === "paystack") return "Paystack";
  if (p.gateway === "credit") return "Carried-over credit";
  if (p.method === "bank_transfer") return "Bank transfer";
  if (p.method === "cash") return "Cash";
  return "Manual";
}

const PAYMENT_STATUS: Record<string, string> = {
  success: "Paid",
  pending: "Pending",
  failed: "Failed",
  reversed: "Reversed",
};

/** A student's fees across every term, for bursars and admins (item 10f). */
export default function StudentFeesPage() {
  const { id } = useParams<{ id: string }>();
  const base = useFinanceBase();
  const history = useQuery({
    queryKey: ["finance", "student-fees", id],
    queryFn: () => financeApi.studentFees(id),
    enabled: Boolean(id),
  });
  const data = history.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title={data?.student.name ?? "Student fees"}
        description={
          data
            ? [data.student.admission_number, data.student.class_name].filter(Boolean).join(" · ")
            : "Fees across every term"
        }
        actions={
          <Link href={`${base}/students`} className="text-sm font-medium text-ink underline">
            Find another student
          </Link>
        }
      />

      {history.isLoading ? (
        <p className="text-sm text-ink/70">Loading…</p>
      ) : history.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(history.error, "Could not load this student's fees")}
        </p>
      ) : data ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Billed" value={formatNairaTotal(n(data.totals.billed))} />
            <KpiCard label="Paid" value={formatNairaTotal(n(data.totals.paid))} tone="green" />
            <KpiCard label="Still owed" value={formatNairaTotal(n(data.totals.outstanding))} tone="coral" />
            <KpiCard
              label="Overpaid"
              value={formatNairaTotal(n(data.totals.credit))}
              delta={n(data.totals.credit) > 0 ? "Carry over or refund it from the invoice" : undefined}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Invoices</CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              {data.invoices.length === 0 ? (
                <div className="p-4">
                  <EmptyState headline="No invoices" body="This student has not been billed yet." />
                </div>
              ) : (
                <Table stack>
                  <THead>
                    <TR>
                      <TH>Term</TH>
                      <TH className="text-right">Amount</TH>
                      <TH className="text-right">Paid</TH>
                      <TH className="text-right">Balance</TH>
                      <TH>Status</TH>
                      <TH />
                    </TR>
                  </THead>
                  <TBody>
                    {data.invoices.map((inv) => (
                      <TR key={inv.id}>
                        <TD>{inv.term_name}</TD>
                        <TD className="text-right"><Money amount={n(inv.total_amount)} /></TD>
                        <TD className="text-right"><Money amount={n(inv.amount_paid)} /></TD>
                        <TD className="text-right">
                          <Money amount={n(inv.outstanding_amount)} />
                          {n(inv.overpaid_amount) > 0 ? (
                            <span className="block text-xs text-accent-2-ink">
                              {formatNaira(n(inv.overpaid_amount))} over
                            </span>
                          ) : null}
                        </TD>
                        <TD>
                          <Badge variant={statusVariant(inv.status)}>{inv.status_label}</Badge>
                        </TD>
                        <TD className="text-right">
                          <div className="flex items-center justify-end gap-3">
                            <Link
                              href={`${base}/invoices/${inv.id}`}
                              className="inline-flex min-h-9 items-center text-sm font-medium underline"
                            >
                              View
                            </Link>
                            {n(inv.outstanding_amount) > 0 ? (
                              <Link
                                href={`${base}/payments/manual?invoice=${inv.id}`}
                                aria-label={`Record a payment for ${inv.term_name}`}
                                className={buttonClass({ variant: "secondary", size: "sm", className: "whitespace-nowrap" })}
                              >
                                Record payment
                              </Link>
                            ) : null}
                          </div>
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Payments</CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              {data.payments.length === 0 ? (
                <p className="p-4 text-sm text-ink/70">No payments yet.</p>
              ) : (
                <Table stack>
                  <THead>
                    <TR>
                      <TH>Date</TH>
                      <TH>Term</TH>
                      <TH>Method</TH>
                      <TH className="text-right">Amount</TH>
                      <TH>Status</TH>
                      <TH />
                    </TR>
                  </THead>
                  <TBody>
                    {data.payments.map((p) => (
                      <TR key={p.id}>
                        <TD className="whitespace-nowrap">{formatShortDay(p.paid_at ?? p.created_at)}</TD>
                        <TD>{p.term_name}</TD>
                        <TD>
                          {paymentMethod(p)}
                          {p.recorded_by_name ? (
                            <span className="block text-xs text-ink/70">{p.recorded_by_name}</span>
                          ) : null}
                        </TD>
                        <TD className="text-right"><Money amount={n(p.amount)} /></TD>
                        <TD>{PAYMENT_STATUS[p.status] ?? p.status}</TD>
                        <TD className="text-right">
                          {p.receipt_number ? (
                            <ReceiptButton paymentId={p.id} receiptNumber={p.receipt_number} />
                          ) : null}
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Parents and guardians</CardTitle>
            </CardHeader>
            <CardBody>
              {data.guardians.length === 0 ? (
                <p className="text-sm text-ink/70">No guardian is linked to this student.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {data.guardians.map((g, i) => (
                    <li key={`${g.name}-${i}`} className="flex flex-wrap justify-between gap-2">
                      <span>
                        <span className="font-medium">{g.name}</span> · {g.relationship}
                        {g.is_primary_contact ? " · primary contact" : ""}
                        {!g.has_account ? (
                          <span className="block text-xs text-ink/70">No parent account yet</span>
                        ) : null}
                      </span>
                      {g.phone_number ? (
                        <a href={`tel:${g.phone_number}`} className="-my-2.5 inline-flex min-h-11 items-center font-mono underline sm:my-0 sm:min-h-0">
                          {g.phone_number}
                        </a>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </>
      ) : null}
    </div>
  );
}
