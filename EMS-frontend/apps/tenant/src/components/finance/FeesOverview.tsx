"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CollectionsDashboard,
  collectionsPencilNote,
  type CollectionsDashboardData,
} from "@/components/finance/CollectionsDashboard";
import { OverpaymentsPanel } from "@/components/finance/OverpaymentsPanel";
import { UnbilledFeesNotice } from "@/components/finance/UnbilledFeesNotice";
import { Card, CardBody, EmptyState, Label, Money, PencilAside, Select } from "@/components/ui";
import { academicsApi, currentTerm, type Term } from "@/lib/api/academics";
import { financeApi } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

function termLabel(term: Term): string {
  return [term.session_name, term.name].filter(Boolean).join(" · ") || "Term";
}

/**
 * Collections for a chosen term (current by default), what is still owed
 * from earlier terms, and overpayments to resolve (items 10d, 10g).
 */
export function FeesOverview({ showUnbilled = false }: { showUnbilled?: boolean }) {
  const base = useFinanceBase();
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const current = currentTerm(terms.data);
  const [picked, setPicked] = useState("");
  const termId = picked || current?.id || "";
  const ordered = useMemo(
    () =>
      [...(terms.data ?? [])].sort((a, b) => (b.start_date ?? "").localeCompare(a.start_date ?? "")),
    [terms.data],
  );
  const collections = useQuery({
    queryKey: ["finance", "collections", termId],
    queryFn: () => financeApi.collectionsDashboard(termId) as Promise<CollectionsDashboardData>,
    enabled: Boolean(termId),
  });
  const arrears = useQuery({
    queryKey: ["finance", "arrears", termId],
    queryFn: () => financeApi.arrears(termId),
    enabled: Boolean(termId),
  });

  if (!terms.isLoading && !termId) {
    const hasTerms = (terms.data?.length ?? 0) > 0;
    return (
      <EmptyState
        headline={hasTerms ? "No current term" : "No terms yet"}
        body={
          hasTerms
            ? "Set the current term in Academics. Collections use that term."
            : "Create an academic term before viewing collections."
        }
      />
    );
  }

  const note = collectionsPencilNote(collections.data);
  const owed = Number(arrears.data?.outstanding_total ?? 0);
  const viewingPast = Boolean(current && termId !== current.id);

  return (
    <div className="space-y-4">
      {ordered.length > 1 ? (
        <div className="max-w-xs">
          <Label htmlFor="collections-term">Term</Label>
          <Select id="collections-term" value={termId} onChange={(e) => setPicked(e.target.value)}>
            {ordered.map((term) => (
              <option key={term.id} value={term.id}>
                {termLabel(term)}
                {term.is_active ? " (current)" : ""}
              </option>
            ))}
          </Select>
        </div>
      ) : null}

      {showUnbilled && !viewingPast ? <UnbilledFeesNotice termId={termId} /> : null}
      {note && !viewingPast ? <PencilAside>{note}</PencilAside> : null}

      <CollectionsDashboard
        data={collections.data}
        isLoading={terms.isLoading || collections.isLoading}
        error={collections.error}
        onRetry={() => void collections.refetch()}
        ledger
      />

      {owed > 0 ? (
        <Card>
          <CardBody className="space-y-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                Owed from earlier terms
              </h3>
              <p className="text-sm text-ink/75">
                <strong className="text-accent-2-ink">
                  <Money amount={owed} />
                </strong>{" "}
                · {arrears.data?.student_count} {arrears.data?.student_count === 1 ? "student" : "students"}
              </p>
            </div>
            <ul className="divide-y divide-rule text-sm">
              {(arrears.data?.by_term ?? []).map((row) => (
                <li key={row.term_id} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                  <Link
                    href={`${base}/invoices?term=${row.term_id}&balance=outstanding`}
                    className="font-medium underline underline-offset-2"
                  >
                    {row.term_name}
                  </Link>
                  <span className="text-ink/75">
                    <Money amount={Number(row.outstanding)} /> on {row.invoice_count}{" "}
                    {row.invoice_count === 1 ? "invoice" : "invoices"}
                  </span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}

      <OverpaymentsPanel invoiceHrefBase={`${base}/invoices`} />
    </div>
  );
}
