"use client";

import { formatShortDay } from "@/lib/format-date";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExportButton } from "@/components/exports/ExportButton";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  KpiCard,
  Label,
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
import { formatNaira } from "@/lib/format-money";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

/** YYYY-MM-DD in the browser's time zone (Lagos for schools). */
function isoDay(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function shiftDays(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return isoDay(d);
}

function startOfWeek(): string {
  const d = new Date();
  const back = (d.getDay() + 6) % 7; // Monday
  d.setDate(d.getDate() - back);
  return isoDay(d);
}

function prettyDay(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

const n = (value?: string) => Number(value ?? 0);

/**
 * End-of-day reconciliation (item 10e): what came in between two dates, by
 * cash, transfer and Paystack, matched against the cash box and bank.
 */
export function CollectionsReport() {
  const base = useFinanceBase();
  const today = isoDay(new Date());
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const report = useQuery({
    queryKey: ["finance", "collections-report", from, to],
    queryFn: () => financeApi.collectionsReport(from, to),
    enabled: Boolean(from && to),
  });
  const data = report.data;
  const single = from === to;
  const title = single ? prettyDay(from) : `${prettyDay(from)} – ${prettyDay(to)}`;

  function preset(start: string, end: string) {
    setFrom(start);
    setTo(end);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Collections by date"
        description="Money received, by cash, bank transfer and Paystack. Use it to match the cash box and the bank statement."
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button size="sm" variant="secondary" onClick={() => window.print()} disabled={!data}>
              Print
            </Button>
            <ExportButton
              kind="collections"
              name={`collections-${from}-to-${to}`}
              params={{ from, to, export: "csv" }}
              disabled={!data || data.totals.count + data.refunds.length === 0}
            />
          </div>
        }
      />

      <Card className="print:hidden">
        <CardBody className="flex flex-wrap items-end gap-3">
          <div>
            <Label htmlFor="report-from">From</Label>
            <Input id="report-from" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="report-to">To</Label>
            <Input id="report-to" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
          </div>
          <div className="flex flex-wrap gap-2 pb-0.5">
            <Button size="sm" variant="ghost" onClick={() => preset(today, today)}>
              Today
            </Button>
            <Button size="sm" variant="ghost" onClick={() => preset(shiftDays(-1), shiftDays(-1))}>
              Yesterday
            </Button>
            <Button size="sm" variant="ghost" onClick={() => preset(startOfWeek(), today)}>
              This week
            </Button>
          </div>
        </CardBody>
      </Card>

      <p className="text-sm font-semibold">{title}</p>

      {report.isLoading ? (
        <p className="text-sm text-ink/70">Loading…</p>
      ) : report.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(report.error, "Could not load the report")}
        </p>
      ) : data ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Cash" value={formatNaira(n(data.totals.cash))} />
            <KpiCard label="Bank transfer" value={formatNaira(n(data.totals.bank_transfer))} />
            <KpiCard label="Paystack" value={formatNaira(n(data.totals.paystack))} />
            <KpiCard
              label="Total received"
              value={formatNaira(n(data.totals.total))}
              tone="green"
              delta={`${data.totals.count} ${data.totals.count === 1 ? "payment" : "payments"}`}
            />
          </div>
          {n(data.refunds_total.total) > 0 ? (
            <p className="text-sm">
              Refunds paid out: <Money amount={n(data.refunds_total.total)} /> (cash{" "}
              <Money amount={n(data.refunds_total.cash)} />). Cash that should be in the box:{" "}
              <strong>
                <Money amount={n(data.cash_in_hand)} />
              </strong>
              .
            </p>
          ) : null}

          {data.totals.count === 0 && data.refunds.length === 0 ? (
            <EmptyState headline="Nothing received" body="No successful payments in these dates." />
          ) : (
            <>
              {data.by_recorder.length > 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle>Cash and transfers by who recorded them</CardTitle>
                  </CardHeader>
                  <CardBody className="p-0">
                    <Table>
                      <THead>
                        <TR>
                          <TH>Recorded by</TH>
                          <TH className="text-right">Cash</TH>
                          <TH className="text-right">Bank transfer</TH>
                          <TH className="text-right">Receipts</TH>
                        </TR>
                      </THead>
                      <TBody>
                        {data.by_recorder.map((row) => (
                          <TR key={row.name ?? "—"}>
                            <TD>{row.name ?? "—"}</TD>
                            <TD className="text-right"><Money amount={n(row.cash)} /></TD>
                            <TD className="text-right"><Money amount={n(row.bank_transfer)} /></TD>
                            <TD className="text-right">{row.count}</TD>
                          </TR>
                        ))}
                      </TBody>
                    </Table>
                  </CardBody>
                </Card>
              ) : null}

              {!single && data.by_day.length > 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle>By day</CardTitle>
                  </CardHeader>
                  <CardBody className="p-0">
                    <Table>
                      <THead>
                        <TR>
                          <TH>Day</TH>
                          <TH className="text-right">Cash</TH>
                          <TH className="text-right">Transfer</TH>
                          <TH className="text-right">Paystack</TH>
                          <TH className="text-right">Total</TH>
                        </TR>
                      </THead>
                      <TBody>
                        {data.by_day.map((row) => (
                          <TR key={row.date}>
                            <TD>{prettyDay(row.date)}</TD>
                            <TD className="text-right"><Money amount={n(row.cash)} /></TD>
                            <TD className="text-right"><Money amount={n(row.bank_transfer)} /></TD>
                            <TD className="text-right"><Money amount={n(row.paystack)} /></TD>
                            <TD className="text-right font-semibold"><Money amount={n(row.total)} /></TD>
                          </TR>
                        ))}
                      </TBody>
                    </Table>
                  </CardBody>
                </Card>
              ) : null}

              {data.payments.length > 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle>Payments</CardTitle>
                  </CardHeader>
                  <CardBody className="p-0">
                    <Table stack>
                      <THead>
                        <TR>
                          <TH>{single ? "Time" : "Date"}</TH>
                          <TH>Receipt</TH>
                          <TH>Student</TH>
                          <TH>Method</TH>
                          <TH className="text-right">Amount</TH>
                          <TH>Recorded by</TH>
                        </TR>
                      </THead>
                      <TBody>
                        {data.payments.map((p) => (
                          <TR key={p.id}>
                            <TD className="whitespace-nowrap">
                              {single ? time(p.paid_at) : `${formatShortDay(p.paid_at)}, ${time(p.paid_at)}`}
                            </TD>
                            <TD style={{ fontFamily: "var(--font-mono)" }} className="text-xs">
                              {p.receipt_number ?? "—"}
                            </TD>
                            <TD>
                              <Link href={`${base}/invoices/${p.invoice_id}`} className="underline-offset-2 hover:underline">
                                {p.student_name}
                              </Link>
                              <span className="block text-xs text-ink/70">{p.term_name}</span>
                            </TD>
                            <TD>{p.method_label}</TD>
                            <TD className="text-right"><Money amount={n(p.amount)} /></TD>
                            <TD>{p.recorded_by_name ?? (p.method === "paystack" ? "Parent online" : "—")}</TD>
                          </TR>
                        ))}
                      </TBody>
                    </Table>
                  </CardBody>
                </Card>
              ) : null}

              {data.refunds.length > 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle>Refunds paid out</CardTitle>
                  </CardHeader>
                  <CardBody>
                    <ul className="space-y-2 text-sm">
                      {data.refunds.map((r) => (
                        <li key={r.id} className="flex flex-wrap justify-between gap-2">
                          <span>
                            {r.student_name} · {r.method_label}
                            {r.reference ? ` (${r.reference})` : ""}
                            <span className="block text-xs text-ink/70">
                              {r.reason} · {r.recorded_by_name}
                            </span>
                          </span>
                          <Money amount={-n(r.amount)} />
                        </li>
                      ))}
                    </ul>
                  </CardBody>
                </Card>
              ) : null}
            </>
          )}
          <p className="text-xs text-ink/70">
            Successful payments by the date they were paid. Reversed receipts and overpayments carried
            between invoices are not counted.
          </p>
        </>
      ) : null}
    </div>
  );
}
