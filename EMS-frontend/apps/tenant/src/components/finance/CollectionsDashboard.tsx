"use client";

import {
  Card,
  EmptyState,
  KpiCard,
  Money,
  SectionError,
  SectionLoading,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { formatNairaTotal } from "@/lib/format-money";

/** Bucket fields shared by overall and by_class rows from collections API. */
export type CollectionsBucket = {
  invoiced_total?: string | number;
  collected_total?: string | number;
  outstanding_total?: string | number;
  overpaid_total?: string | number;
  collection_rate?: string | number;
  invoice_count?: number;
  paid_count?: number;
  partially_paid_count?: number;
  unpaid_count?: number;
};

export type CollectionsByClassRow = CollectionsBucket & {
  class_level_id?: string | null;
  class_level_name?: string;
};

export type CollectionsDashboardData = CollectionsBucket & {
  term?: {
    id?: string;
    name?: string;
    session?: string;
    is_active?: boolean;
  };
  by_class?: CollectionsByClassRow[];
  /** Invoices paid above their total, largest first. */
  overpaid_invoices?: OverpaidInvoiceRow[];
};

export type OverpaidInvoiceRow = {
  invoice_id: string;
  student_name: string;
  admission_number: string;
  class_level_name: string | null;
  total_amount: string;
  amount_paid: string;
  overpaid_amount: string;
};

export type CollectionsDashboardProps = {
  data?: CollectionsDashboardData | null;
  isLoading?: boolean;
  error?: Error | unknown | null;
  /** When true, skip the outer empty/loading wrappers used by full pages. */
  compact?: boolean;
  /** Coral margin on the class ledger. One sheet per view. */
  ledger?: boolean;
  onRetry?: () => void;
};

const MONEY_KPI = "col-span-2 lg:col-span-2 2xl:col-span-1";
const COUNT_KPI = "col-span-1 lg:col-span-3 2xl:col-span-1";

function moneyNumber(value?: string | number): number {
  const n = Number(value ?? 0);
  return Number.isFinite(n) ? n : 0;
}

function rateLabel(value?: string | number): string {
  const n = moneyNumber(value);
  return `${n.toFixed(2)}%`;
}

function countPhrase(count: number, singular: string, plural: string): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

/**
 * Outstanding-fee fact, or null when nothing is unpaid. Where the debt sits
 * when several classes owe, since the cards already give the total.
 */
export function collectionsPencilNote(
  data?: CollectionsDashboardData | null,
): string | null {
  if (!data) return null;
  const unpaid = data.unpaid_count ?? 0;
  const outstanding = moneyNumber(data.outstanding_total);
  if (outstanding <= 0 && unpaid <= 0) return null;
  const owing = (data.by_class ?? []).filter((row) => moneyNumber(row.outstanding_total) > 0);
  if (outstanding > 0 && owing.length > 1) {
    const top = owing.reduce((a, b) =>
      moneyNumber(b.outstanding_total) > moneyNumber(a.outstanding_total) ? b : a,
    );
    const owed = moneyNumber(top.outstanding_total);
    const share = Math.round((owed / outstanding) * 100);
    return `${share}% of what's still owed sits with ${top.class_level_name ?? "one class"} (${formatNairaTotal(owed)}).`;
  }
  if (outstanding > 0 && unpaid > 0) {
    return `${formatNairaTotal(outstanding)} is still outstanding on ${countPhrase(unpaid, "unpaid invoice", "unpaid invoices")}.`;
  }
  if (outstanding > 0) {
    return `${formatNairaTotal(outstanding)} is still outstanding this term.`;
  }
  return `${countPhrase(unpaid, "unpaid invoice remains", "unpaid invoices remain")} this term.`;
}

export function CollectionsDashboard({
  data,
  isLoading,
  error,
  compact = false,
  ledger = false,
  onRetry,
}: CollectionsDashboardProps) {
  if (isLoading) {
    return <SectionLoading label="Loading collections…" />;
  }

  if (error) {
    return <SectionError what="collections" error={error} onRetry={onRetry} />;
  }

  if (!data) {
    if (compact) return null;
    return (
      <EmptyState
        headline="No collection data"
        body="Pick an active term or generate invoices to see collection metrics."
      />
    );
  }

  const byClass = data.by_class ?? [];
  const termLabel = [data.term?.session, data.term?.name]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="space-y-4">
      {termLabel ? (
        <p className="text-sm text-ink/70">
          Term{" "}
          <span className="font-mono">{termLabel}</span>
        </p>
      ) : null}

      {/* Below lg: money figures full width, rate and invoice count side by side. */}
      {/* lg: three money cards over two halves, so no row is left with a hole. */}
      {/* Five across only on wide screens; narrower cards clip large naira totals. */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6 2xl:grid-cols-5">
        <KpiCard
          className={MONEY_KPI}
          label="Invoiced"
          value={formatNairaTotal(moneyNumber(data.invoiced_total))}
        />
        <KpiCard
          className={MONEY_KPI}
          label="Collected"
          value={formatNairaTotal(moneyNumber(data.collected_total))}
          tone="green"
        />
        <KpiCard
          className={MONEY_KPI}
          label="Outstanding"
          value={formatNairaTotal(moneyNumber(data.outstanding_total))}
          tone="coral"
        />
        <KpiCard
          className={COUNT_KPI}
          label="Collection rate"
          value={rateLabel(data.collection_rate)}
          rate={moneyNumber(data.collection_rate)}
          rateTone="green"
        />
        <KpiCard
          className={COUNT_KPI}
          label="Invoices"
          value={String(data.invoice_count ?? 0)}
          delta={`Paid ${data.paid_count ?? 0} · Partial ${data.partially_paid_count ?? 0} · Unpaid ${data.unpaid_count ?? 0}`}
        />
      </div>

      {/* Phone: one compact card per class instead of a six-column table. */}
      <ul className="space-y-2 sm:hidden" aria-label="Collections by class">
        {byClass.length === 0 ? (
          <li className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card p-4 text-sm text-ink/70">
            No invoices for this term yet.
          </li>
        ) : (
          byClass.map((row, i) => {
            const rate = Math.max(0, Math.min(100, moneyNumber(row.collection_rate)));
            return (
              <li
                key={row.class_level_id ?? row.class_level_name ?? i}
                className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card p-4"
              >
                <div className="flex items-baseline justify-between gap-3">
                  <p className="font-heading font-semibold">
                    {row.class_level_name ?? "Unassigned"}
                  </p>
                  <p className="font-mono text-sm text-ink/75">
                    {rateLabel(row.collection_rate)} · {countPhrase(row.invoice_count ?? 0, "invoice", "invoices")}
                  </p>
                </div>
                <div className="mt-2 h-1.5 w-full border border-ink bg-kraft" aria-hidden>
                  <div className="h-full bg-success" style={{ width: `${rate}%` }} />
                </div>
                <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <dt className="text-ink/70">Invoiced</dt>
                    <dd className="mt-0.5 text-sm [overflow-wrap:anywhere]"><Money amount={moneyNumber(row.invoiced_total)} /></dd>
                  </div>
                  <div>
                    <dt className="text-ink/70">Collected</dt>
                    <dd className="mt-0.5 text-sm text-success-ink [overflow-wrap:anywhere]"><Money amount={moneyNumber(row.collected_total)} /></dd>
                  </div>
                  <div>
                    <dt className="text-ink/70">Outstanding</dt>
                    <dd className="mt-0.5 text-sm text-accent-2-ink [overflow-wrap:anywhere]"><Money amount={moneyNumber(row.outstanding_total)} /></dd>
                  </div>
                </dl>
              </li>
            );
          })
        )}
      </ul>

      <Card ledger={ledger} className="hidden overflow-hidden sm:block">
          <Table bare>
            <THead>
              <TR>
                <TH>Class</TH>
                <TH className="text-right">Invoiced</TH>
                <TH className="text-right">Collected</TH>
                <TH className="text-right">Outstanding</TH>
                <TH className="text-right">Rate</TH>
                <TH className="text-right">Invoices</TH>
              </TR>
            </THead>
            <TBody>
              {byClass.length === 0 ? (
                <TR>
                  <TD colSpan={6} className="text-sm text-ink/70">
                    No invoices for this term yet.
                  </TD>
                </TR>
              ) : (
                byClass.map((row, i) => (
                  <TR key={row.class_level_id ?? row.class_level_name ?? i}>
                    <TD className="font-medium">
                      {row.class_level_name ?? "Unassigned"}
                    </TD>
                    <TD className="text-right">
                      <Money amount={moneyNumber(row.invoiced_total)} />
                    </TD>
                    <TD className="text-right">
                      <Money amount={moneyNumber(row.collected_total)} />
                    </TD>
                    <TD className="text-right">
                      <Money amount={moneyNumber(row.outstanding_total)} />
                    </TD>
                    <TD className="font-mono text-right tabular-nums">
                      {rateLabel(row.collection_rate)}
                    </TD>
                    <TD className="font-mono text-right tabular-nums">
                      {row.invoice_count ?? 0}
                    </TD>
                  </TR>
                ))
              )}
            </TBody>
          </Table>
      </Card>

    </div>
  );
}

