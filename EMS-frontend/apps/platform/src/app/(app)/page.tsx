"use client";

import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  Input,
  Label,
  ListCard,
  Money,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { fetchRevenue, type RevenuePeriod } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";

function errorText(err: unknown) {
  if (err instanceof ApiRequestError) return mapDrfErrors(err.data).form ?? err.message;
  return err instanceof Error ? err.message : "Failed to load";
}

function formatDay(value: string) {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

function periodLabel(period: RevenuePeriod) {
  if (period.from && period.to) return `${formatDay(period.from)} – ${formatDay(period.to)}`;
  if (period.from) return `From ${formatDay(period.from)}`;
  if (period.to) return `Up to ${formatDay(period.to)}`;
  return "All time";
}

export default function PlatformRevenuePage() {
  const [draft, setDraft] = useState<RevenuePeriod>({});
  const [period, setPeriod] = useState<RevenuePeriod>({});
  const [formError, setFormError] = useState<string | null>(null);

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ["platform", "revenue", period.from ?? "", period.to ?? ""],
    queryFn: () => fetchRevenue(period),
  });

  function apply(e: FormEvent) {
    e.preventDefault();
    if (draft.from && draft.to && draft.from > draft.to) {
      setFormError("The start date must be on or before the end date.");
      return;
    }
    setFormError(null);
    setPeriod({ from: draft.from || undefined, to: draft.to || undefined });
  }

  function clear() {
    setFormError(null);
    setDraft({});
    setPeriod({});
  }

  const filtered = Boolean(period.from || period.to);

  return (
    <div>
      <PageHeader
        title="Revenue"
        description="Platform commission on online fee payments, across all schools."
      />

      <Card className="mb-6">
        <CardBody>
          <form onSubmit={apply} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="grid flex-1 grid-cols-2 gap-3 sm:max-w-md">
              <div className="space-y-1.5">
                <Label htmlFor="rev-from">From</Label>
                <Input
                  id="rev-from"
                  type="date"
                  value={draft.from ?? ""}
                  onChange={(e) => setDraft((d) => ({ ...d, from: e.target.value }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rev-to">To</Label>
                <Input
                  id="rev-to"
                  type="date"
                  value={draft.to ?? ""}
                  onChange={(e) => setDraft((d) => ({ ...d, to: e.target.value }))}
                />
              </div>
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm">
                Apply
              </Button>
              {filtered || draft.from || draft.to ? (
                <Button type="button" size="sm" variant="secondary" onClick={clear}>
                  Clear
                </Button>
              ) : null}
            </div>
          </form>
          <p className="mt-3 text-sm text-ink/70">
            Showing: <span className="font-medium text-ink">{periodLabel(period)}</span>
            {isFetching && !isLoading ? " · updating…" : null}
          </p>
          {formError ? <p className="mt-2 text-sm text-danger-ink">{formError}</p> : null}
        </CardBody>
      </Card>

      {isLoading ? <p className="text-sm text-ink/70">Loading revenue…</p> : null}
      {error ? <p className="text-sm text-danger-ink">{errorText(error)}</p> : null}

      {data ? (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Card>
              <CardBody className="space-y-1">
                <p className="text-sm font-medium text-ink/70">Gross volume</p>
                <p className="text-xl font-bold sm:text-2xl">
                  <Money amount={Number(data.totals.gross_amount)} />
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1">
                <p className="text-sm font-medium text-ink/70">Commission</p>
                <p className="text-xl font-bold sm:text-2xl">
                  <Money amount={Number(data.totals.commission_amount)} />
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1">
                <p className="text-sm font-medium text-ink/70">Net to schools</p>
                <p className="text-xl font-bold sm:text-2xl">
                  <Money amount={Number(data.totals.net_to_school)} />
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="space-y-1">
                <p className="text-sm font-medium text-ink/70">Transactions</p>
                <p
                  className="text-xl font-bold sm:text-2xl"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {data.totals.transaction_count}
                </p>
              </CardBody>
            </Card>
          </div>

          {data.by_school.length === 0 ? (
            <Card>
              <CardBody className="text-sm text-ink/65">
                No revenue {filtered ? "in this period" : "yet"}.
              </CardBody>
            </Card>
          ) : (
            <>
              <div className="space-y-3 md:hidden">
                {data.by_school.map((row, i) => (
                  <ListCard
                    key={row.tenant_id ?? row.schema_name ?? i}
                    title={row.school_name ?? row.name ?? "—"}
                    meta={row.schema_name}
                    fields={[
                      { label: "Gross", value: <Money amount={Number(row.gross_amount)} /> },
                      {
                        label: "Commission",
                        value: <Money amount={Number(row.commission_amount)} />,
                      },
                      { label: "Net", value: <Money amount={Number(row.net_to_school)} /> },
                      {
                        label: "Payments",
                        value: String(row.transaction_count ?? "—"),
                        mono: true,
                      },
                    ]}
                  />
                ))}
              </div>

              <Card className="hidden md:block">
                <CardBody className="p-0">
                  <Table className="border-0 shadow-none">
                    <THead>
                      <TR>
                        <TH>School</TH>
                        <TH>Schema</TH>
                        <TH>Payments</TH>
                        <TH>Gross</TH>
                        <TH>Commission</TH>
                        <TH>Net</TH>
                      </TR>
                    </THead>
                    <TBody>
                      {data.by_school.map((row, i) => (
                        <TR key={row.tenant_id ?? row.schema_name ?? i}>
                          <TD className="font-medium">{row.school_name ?? row.name ?? "—"}</TD>
                          <TD style={{ fontFamily: "var(--font-mono)" }}>
                            {row.schema_name ?? "—"}
                          </TD>
                          <TD style={{ fontFamily: "var(--font-mono)" }}>
                            {row.transaction_count ?? "—"}
                          </TD>
                          <TD>
                            <Money amount={Number(row.gross_amount)} />
                          </TD>
                          <TD>
                            <Money amount={Number(row.commission_amount)} />
                          </TD>
                          <TD>
                            <Money amount={Number(row.net_to_school)} />
                          </TD>
                        </TR>
                      ))}
                    </TBody>
                  </Table>
                </CardBody>
              </Card>
            </>
          )}
        </>
      ) : null}
    </div>
  );
}
