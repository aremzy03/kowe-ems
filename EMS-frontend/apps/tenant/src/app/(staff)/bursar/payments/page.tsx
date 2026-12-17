"use client";

import { formatApiError } from "@/lib/api/errors";
import { Suspense, useMemo } from "react";
import { ExportButton } from "@/components/exports/ExportButton";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { PaymentsTable } from "@/components/finance/PaymentsTable";
import { ReversalRequestsPanel } from "@/components/finance/ReversalRequestsPanel";
import {
  Card,
  CardBody,
  EmptyState,
  Label,
  PageHeader,
  Pager,
  Select,
} from "@/components/ui";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { financeApi } from "@/lib/api/finance";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

/** ``term`` absent = the current term (D6); ``all`` = every term. */
const ALL_TERMS = "all";
const PAYMENT_FILTERS = { status: "", term: "", invoice: "" };

function termOptionLabel(name?: string, session?: string) {
  return [session, name].filter(Boolean).join(" · ") || "Term";
}

function LedgerBody() {
  const list = useListParams({ defaults: PAYMENT_FILTERS });
  const { status, invoice: invoiceId } = list.filters;

  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const current = currentTerm(terms.data);
  // An invoice link shows that invoice's payments whatever the term.
  const termChoice = list.filters.term || (invoiceId ? ALL_TERMS : current?.id || "");
  const termId = termChoice === ALL_TERMS ? "" : termChoice;
  const listParams = {
    ...(invoiceId ? { invoice: invoiceId } : {}),
    ...(status ? { status } : {}),
    ...(termId ? { term: termId } : {}),
    page: list.page,
  };
  const payments = useQuery({
    queryKey: ["finance", "payments", "page", listParams],
    queryFn: () => financeApi.paymentsPage(listParams),
    enabled: terms.isSuccess || terms.isError,
    placeholderData: keepPreviousData,
  });
  useClampPage(list, payments);
  const total = payments.data?.count ?? 0;

  const termOptions = useMemo(() => {
    return (terms.data ?? []).map((term) => ({
      id: term.id,
      label: termOptionLabel(term.name, term.session_name),
    }));
  }, [terms.data]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Payment ledger"
        description="Every recorded payment in this school. Pending Paystack checkouts are listed but are not treated as paid."
        actions={
          <ExportButton
            kind="payments"
            name={status ? `payments-${status}` : "payments"}
            params={{ invoice: invoiceId, status, term: termId }}
            disabled={total === 0}
          />
        }
      />

      <ReversalRequestsPanel />

      <Card>
        <CardBody className="flex flex-wrap items-end gap-3">
          <div className="min-w-[10rem] flex-1">
            <Label htmlFor="ledger-status">Status</Label>
            <Select
              id="ledger-status"
              value={status}
              onChange={(e) => list.setFilter("status", e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="success">Success</option>
              <option value="pending">Pending</option>
              <option value="failed">Failed</option>
              <option value="reversed">Reversed</option>
            </Select>
          </div>
          <div className="min-w-[12rem] flex-1">
            <Label htmlFor="ledger-term">Term</Label>
            <Select
              id="ledger-term"
              value={termChoice}
              onChange={(e) => list.setFilter("term", e.target.value)}
            >
              {!current && !invoiceId ? <option value="">Choose a term</option> : null}
              {termOptions.map((term) => (
                <option key={term.id} value={term.id}>
                  {term.label}
                  {term.id === current?.id ? " (current)" : ""}
                </option>
              ))}
              <option value={ALL_TERMS}>All terms</option>
            </Select>
          </div>
          {invoiceId ? (
            <button
              type="button"
              className="text-sm font-medium text-ink underline"
              onClick={() => list.setFilter("invoice", "")}
            >
              Clear invoice filter
            </button>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardBody className="p-0">
          {payments.isPending ? (
            <p className="p-4 text-sm text-ink/70">Loading payments…</p>
          ) : payments.error ? (
            <p role="alert" className="p-4 text-sm text-danger-ink">
              {formatApiError(payments.error, "Could not load payments")}
            </p>
          ) : total === 0 ? (
            <div className="p-4">
              <EmptyState
                headline="No payments match"
                body="Try another status or term, or record a cash payment from an invoice."
              />
            </div>
          ) : (
            <PaymentsTable payments={payments.data?.results ?? []} showStudent />
          )}
        </CardBody>
        {total > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Payments"
              page={list.page}
              pageSize={LIST_PAGE_SIZE}
              count={total}
              onPage={list.setPage}
              busy={payments.isFetching}
              noun={["payment", "payments"]}
            />
          </div>
        ) : null}
      </Card>
    </div>
  );
}

export default function BursarPaymentsPage() {
  return (
    <Suspense
      fallback={<p className="text-sm text-ink/70">Loading payment ledger…</p>}
    >
      <LedgerBody />
    </Suspense>
  );
}
