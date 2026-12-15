"use client";

import Link from "next/link";
import { Suspense } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Card,
  CardBody,
  EmptyState,
  Label,
  Money,
  PageHeader,
  Pager,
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
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

const AUDIT_FILTERS = { action: "" };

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
  reminders_sent: "Fee reminders sent",
  data_exported: "List downloaded",
  payment_account_change_requested: "Bank account change requested",
  payment_account_change_withdrawn: "Bank account change withdrawn",
  payment_account_released: "New bank details allowed",
  adjustment_proposed: "Discount proposed",
  adjustment_approved: "Discount approved",
  adjustment_rejected: "Discount rejected",
  adjustment_removed: "Discount removed",
  invoice_cancelled: "Invoice cancelled",
  line_removed: "Invoice line removed",
  line_added: "Invoice line added",
  overpayment_credited: "Overpayment carried over",
  overpayment_refunded: "Overpayment refunded",
  reversal_requested: "Reversal requested",
  reversal_request_declined: "Reversal request declined",
  receipt_sent: "Receipt sent to parent",
};

const EXPORT_KINDS: Record<string, string> = {
  invoices: "Invoices",
  payments: "Payments",
  fees_owed: "Fees owed",
  collections: "Collections report",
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
    case "payment_account_approved":
      return d.replaced_account ? `Replaced ${d.replaced_account}` : "";
    case "payment_account_rejected":
      return d.reason ? `“${d.reason}”` : "";
    case "gateway_checked":
      return [
        d.reference,
        CHECK_OUTCOMES[d.outcome ?? ""] ?? d.outcome,
        entry.actor ? null : "automatic hourly check",
      ].filter(Boolean).join(" · ");
    case "overpayment_credited":
      return [d.target_term ? `To ${d.target_term}` : null, d.receipt_number].filter(Boolean).join(" · ");
    case "overpayment_refunded":
      return [
        d.method === "bank_transfer" ? "Bank transfer" : d.method === "paystack" ? "Paystack refund" : "Cash",
        d.reference,
        d.reason ? `“${d.reason}”` : null,
      ].filter(Boolean).join(" · ");
    case "reversal_requested":
      return [d.receipt_number, d.reason ? `“${d.reason}”` : null].filter(Boolean).join(" · ");
    case "reversal_request_declined":
      return [d.receipt_number, d.note ? `“${d.note}”` : null].filter(Boolean).join(" · ");
    case "receipt_sent": {
      const n = Number(d.recipients ?? 0);
      return [d.receipt_number, `${n} ${n === 1 ? "parent" : "parents"}`].filter(Boolean).join(" · ");
    }
    case "reminders_sent": {
      const channel =
        d.channel === "both" ? "email and WhatsApp" : d.channel === "whatsapp" ? "WhatsApp" : "email";
      const messages = Number(d.messages ?? 0);
      const guardians = Number(d.guardians ?? 0);
      return `${messages} ${messages === 1 ? "message" : "messages"} to ${guardians} ${guardians === 1 ? "guardian" : "guardians"} by ${channel}`;
    }
    case "data_exported": {
      const rows = Number(d.rows ?? 0);
      return `${EXPORT_KINDS[d.kind ?? ""] ?? d.kind ?? "List"} · ${rows} ${rows === 1 ? "row" : "rows"}`;
    }
    case "payment_account_change_requested":
      return d.reason ? `“${d.reason}”` : "";
    case "payment_account_released":
      return d.account_name ?? "";
    case "adjustment_proposed":
    case "adjustment_approved":
    case "adjustment_rejected":
    case "adjustment_removed":
      return [d.adjustment, d.student, d.reason ? `“${d.reason}”` : null].filter(Boolean).join(" · ");
    case "invoice_cancelled":
      return [d.student, d.reason ? `“${d.reason}”` : null].filter(Boolean).join(" · ");
    case "line_removed":
    case "line_added":
      return [d.line, d.student, d.reason ? `“${d.reason}”` : null].filter(Boolean).join(" · ");
    default:
      return "";
  }
}

export default function FinanceAuditPage() {
  return (
    <Suspense fallback={null}>
      <FinanceAuditInner />
    </Suspense>
  );
}

function FinanceAuditInner() {
  const financeBase = useFinanceBase();
  const list = useListParams({ defaults: AUDIT_FILTERS });
  const { action } = list.filters;
  const logs = useQuery({
    queryKey: ["finance", "audit", action, list.page],
    queryFn: () => financeApi.auditLogs({ action: action || undefined, page: list.page }),
    placeholderData: keepPreviousData,
  });
  useClampPage(list, logs);
  const rows = logs.data?.results ?? [];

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
            <Select id="audit-action" value={action} onChange={(e) => list.setFilter("action", e.target.value)}>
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
            <p className="p-4 text-sm text-danger-ink">{formatApiError(logs.error, "Could not load the finance log")}</p>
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
        {(logs.data?.count ?? 0) > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Finance log"
              page={list.page}
              pageSize={LIST_PAGE_SIZE}
              count={logs.data?.count ?? 0}
              onPage={list.setPage}
              busy={logs.isFetching}
              noun={["entry", "entries"]}
            />
          </div>
        ) : null}
      </Card>
    </div>
  );
}
