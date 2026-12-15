"use client";

import { formatApiError } from "@/lib/api/errors";
import Link from "next/link";
import { Suspense } from "react";
import { ExportButton } from "@/components/exports/ExportButton";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Badge,
  buttonClass,
  Card,
  CardBody,
  EmptyState,
  Input,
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
import { academicsApi, currentTerm, type Term } from "@/lib/api/academics";
import { financeApi, type Invoice } from "@/lib/api/finance";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useFinanceBase } from "@/lib/finance/use-finance-base";
import { useClampPage, useListParams } from "@/lib/list-params";
import { SearchPicker } from "@/components/ui/client";

/** ``term`` absent = the current term (D6); ``all`` = every term. */
const ALL_TERMS = "all";
// Arrears links open this list as ?term=<id>&balance=outstanding.
const INVOICE_FILTERS = { q: "", term: "", class: "", balance: "" };

function termOptionLabel(term: Term): string {
  return [term.session_name, term.name].filter(Boolean).join(" · ") || "Term";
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

function moneyAmount(value?: string): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function termLabel(inv: Invoice): string {
  return [inv.session_name, inv.term_name].filter(Boolean).join(" · ") || "—";
}

export default function BursarInvoicesPage() {
  return (
    <Suspense fallback={<p className="text-sm text-ink/70">Loading invoices…</p>}>
      <InvoicesList />
    </Suspense>
  );
}

function InvoicesList() {
  const financeBase = useFinanceBase();
  const list = useListParams({ defaults: INVOICE_FILTERS });
  const owingOnly = list.filters.balance === "outstanding";

  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const classLevels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: () => academicsApi.classLevels.list(),
    retry: false,
  });
  const current = currentTerm(terms.data);
  const termId = list.filters.term || current?.id || "";
  const termParam = termId === ALL_TERMS ? "" : termId;
  const classLevelId = list.filters.class;
  const filtering = Boolean(list.filters.q || list.filters.term || classLevelId || owingOnly);

  const listParams = {
    ...(termParam ? { term: termParam } : {}),
    ...(classLevelId ? { class_level: classLevelId } : {}),
    ...(owingOnly ? { balance: "outstanding" as const } : {}),
    ...(list.filters.q ? { search: list.filters.q } : {}),
    page: list.page,
  };
  const invoices = useQuery({
    queryKey: ["finance", "invoices", "page", listParams],
    queryFn: () => financeApi.invoicesPage(listParams),
    // One request on load: wait for the current term instead of loading
    // every term first.
    enabled: terms.isSuccess || terms.isError,
    placeholderData: keepPreviousData,
  });
  useClampPage(list, invoices);

  const rows = invoices.data?.results ?? [];
  const total = invoices.data?.count ?? 0;
  const listLoading = invoices.isPending;
  const listError = invoices.error;

  const showClassFilter = (classLevels.data?.length ?? 0) > 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Invoices"
        description="Student bills for this school, with what has been paid and what is still due"
        actions={
          <ExportButton
            kind="invoices"
            name="invoices"
            params={{
              term: termParam,
              class_level: classLevelId,
              balance: owingOnly ? "outstanding" : "",
              search: list.filters.q,
            }}
            disabled={total === 0}
          />
        }
      />

      <Card>
        <CardBody className="flex flex-wrap items-end gap-3">
          <div className="w-full min-w-0 sm:w-64">
            <Label htmlFor="invoice-search">Filter by student</Label>
            <Input
              id="invoice-search"
              type="search"
              placeholder="Name or admission number"
              autoComplete="off"
              value={list.searchInput}
              onChange={(e) => list.setSearch(e.target.value)}
            />
          </div>
          <div className="w-full min-w-0 sm:w-56">
            <Label htmlFor="invoice-term">Term</Label>
            <Select
              id="invoice-term"
              value={termId}
              onChange={(e) =>
                list.setFilter("term", e.target.value === current?.id ? "" : e.target.value)
              }
            >
              {!current ? <option value="">Choose a term</option> : null}
              {(terms.data ?? []).map((term) => (
                <option key={term.id} value={term.id}>
                  {termOptionLabel(term)}
                  {term.id === current?.id ? " (current)" : ""}
                </option>
              ))}
              <option value={ALL_TERMS}>All terms</option>
            </Select>
          </div>
          {showClassFilter ? (
            <div className="w-full min-w-0 sm:w-44">
              <Label htmlFor="invoice-class">Class</Label>
              <SearchPicker
                id="invoice-class"
                value={classLevelId}
                onChange={(next) => list.setFilter("class", next)}
                allLabel="All classes"
                options={(classLevels.data ?? []).map((level) => ({ id: level.id, label: level.name }))}
                placeholder="Type a class, e.g. JSS1"
              />
            </div>
          ) : null}
          <label className="flex min-h-11 items-center gap-2 pb-1 text-sm">
            <input
              type="checkbox"
              className="size-5 accent-accent-1"
              checked={owingOnly}
              onChange={(e) => list.setFilter("balance", e.target.checked ? "outstanding" : "")}
            />
            Only invoices with a balance
          </label>
        </CardBody>
      </Card>

      <Card>
        <CardBody className="p-0">
          {listLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading invoices…</p>
          ) : listError ? (
            <p role="alert" className="p-4 text-sm text-danger-ink">
              {formatApiError(listError, "Could not load invoices")}
            </p>
          ) : total === 0 ? (
            <div className="p-4">
              <EmptyState
                headline={filtering ? "No matching invoices" : "No invoices yet"}
                body={
                  filtering
                    ? "Try another student, term or class, or generate invoices for this class and term."
                    : "Generate invoices for a class and term. They will show up in this list."
                }
              />
            </div>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Student</TH>
                  <TH>Term</TH>
                  <TH className="text-right">Amount</TH>
                  <TH className="text-right">Paid</TH>
                  <TH className="text-right">Balance</TH>
                  <TH>Status</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {rows.map((inv) => {
                  const balance = moneyAmount(inv.outstanding_amount);
                  return (
                    <TR key={inv.id}>
                      <TD>
                        <div>{inv.student_name || "Student"}</div>
                        {inv.admission_number ? (
                          <div
                            className="text-xs text-ink/70"
                            style={{ fontFamily: "var(--font-mono)" }}
                          >
                            {inv.admission_number}
                          </div>
                        ) : null}
                      </TD>
                      <TD>{termLabel(inv)}</TD>
                      <TD className="text-right">
                        <Money amount={moneyAmount(inv.total_amount)} />
                      </TD>
                      <TD className="text-right">
                        <Money amount={moneyAmount(inv.amount_paid)} />
                      </TD>
                      <TD className="text-right">
                        <Money amount={balance} />
                      </TD>
                      <TD>
                        <span className="inline-flex flex-wrap gap-1.5">
                          {inv.is_optional ? <Badge variant="info">Optional</Badge> : null}
                          <Badge variant={statusVariant(inv.status)}>
                            {statusLabel(inv.status)}
                          </Badge>
                        </span>
                      </TD>
                      <TD className="text-right">
                        <div className="flex items-center justify-end gap-3">
                          <Link
                            href={`${financeBase}/invoices/${inv.id}`}
                            className="inline-flex min-h-9 items-center text-sm font-medium text-ink underline"
                          >
                            View
                          </Link>
                          {balance > 0 ? (
                            <Link
                              href={`${financeBase}/payments/manual?invoice=${inv.id}`}
                              aria-label={`Record a payment for ${inv.student_name || "this invoice"}`}
                              className={buttonClass({ variant: "secondary", size: "sm", className: "whitespace-nowrap" })}
                            >
                              Record payment
                            </Link>
                          ) : null}
                        </div>
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardBody>
        {total > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Invoices"
              page={list.page}
              pageSize={LIST_PAGE_SIZE}
              count={total}
              onPage={list.setPage}
              busy={invoices.isFetching}
              noun={["invoice", "invoices"]}
            />
          </div>
        ) : null}
      </Card>
    </div>
  );
}
