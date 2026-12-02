"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Card,
  CardBody,
  EmptyState,
  Label,
  Money,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type FinanceAuditEntry } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

const ACTIONS: Record<string, string> = {
  manual_payment_recorded: "Manual payment recorded",
  payment_reversed: "Payment reversed",
  overpayment_detected: "Overpayment detected",
  payment_account_submitted: "Bank account submitted",
  payment_account_approved: "Bank account approved",
  payment_account_rejected: "Bank account rejected",
  fee_structure_created: "Fee created",
  fee_structure_updated: "Fee changed",
  fee_structure_deleted: "Fee deleted",
  gateway_checked: "Checked with Paystack",
};

const CHECK_OUTCOMES: Record<string, string> = {
  paid: "confirmed paid, invoice credited",
  failed: "failed at Paystack",
  abandoned: "abandoned, closed",
  pending: "still pending",
  mismatch: "amount mismatch, not credited",
  already_paid: "already paid",
};

function formatWhen(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(d);
}

function describe(entry: FinanceAuditEntry): string {
  const d = entry.details ?? {};
  switch (entry.action) {
    case "manual_payment_recorded":
      return [d.method === "bank_transfer" ? "Bank transfer" : "Cash", d.reference].filter(Boolean).join(" · ");
    case "payment_reversed":
      return [d.reference, d.reason ? `“${d.reason}”` : null].filter(Boolean).join(" · ");
    case "overpayment_detected":
      return [d.reference, d.gateway].filter(Boolean).join(" · ");
    case "fee_structure_updated":
      return `${d.name ?? "Fee"}: ${d.previous_amount ?? "?"} → ${entry.amount ?? "?"}`;
    case "fee_structure_created":
    case "fee_structure_deleted":
      return d.name ?? "";
    case "payment_account_submitted":
      return [d.account_name, d.bank_name, d.account].filter(Boolean).join(" · ");
    case "payment_account_rejected":
      return d.reason ? `“${d.reason}”` : "";
    case "gateway_checked":
      return [d.reference, CHECK_OUTCOMES[d.outcome ?? ""] ?? d.outcome].filter(Boolean).join(" · ");
    default:
      return "";
  }
}

export default function FinanceAuditPage() {
  const financeBase = useFinanceBase();
  const [action, setAction] = useState("");
  const logs = useQuery({
    queryKey: ["finance", "audit", action],
    queryFn: () => financeApi.auditLogs(action ? { action } : undefined),
  });
  const rows = logs.data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Finance log"
        description="Every change to money in this school: receipts, reversals, overpayments, fee changes and the bank account. Entries can't be edited or deleted."
      />
      <Card>
        <CardBody className="flex flex-wrap items-end gap-3">
          <div className="min-w-[14rem]">
            <Label htmlFor="audit-action">Show</Label>
            <Select id="audit-action" value={action} onChange={(e) => setAction(e.target.value)}>
              <option value="">Everything</option>
              {Object.entries(ACTIONS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </Select>
          </div>
        </CardBody>
      </Card>
      <Card>
        <CardBody className="p-0">
          {logs.isLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : logs.isError ? (
            <p className="p-4 text-sm text-danger">{formatApiError(logs.error, "Could not load the finance log")}</p>
          ) : rows.length === 0 ? (
            <div className="p-4">
              <EmptyState headline="Nothing yet" body="Entries appear when payments are recorded, reversed or fees change." aside={null} />
            </div>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>When</TH>
                  <TH>What</TH>
                  <TH className="text-right">Amount</TH>
                  <TH>Details</TH>
                  <TH>By</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {rows.map((entry) => (
                  <TR key={entry.id}>
                    <TD className="whitespace-nowrap text-sm">{formatWhen(entry.created_at)}</TD>
                    <TD className="text-sm font-medium">{ACTIONS[entry.action] ?? entry.action}</TD>
                    <TD className="text-right">
                      {entry.amount ? <Money amount={Number(entry.amount)} /> : "—"}
                    </TD>
                    <TD className="max-w-[22rem] text-sm text-ink/80">{describe(entry) || "—"}</TD>
                    <TD className="text-sm" title={entry.actor_email ?? undefined}>{entry.actor_name ?? entry.actor_email ?? "System"}</TD>
                    <TD className="text-right">
                      {entry.invoice_id ? (
                        <Link href={`${financeBase}/invoices/${entry.invoice_id}`} className="text-sm font-medium underline">
                          Invoice
                        </Link>
                      ) : null}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
