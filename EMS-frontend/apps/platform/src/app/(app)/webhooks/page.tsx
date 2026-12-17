"use client";

import { Suspense } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Badge,
  type BadgeVariant,
  Card,
  CardBody,
  EmptyState,
  ListCard,
  PageHeader,
  Pager,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { fetchWebhookLogs } from "@/lib/api/platform";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

const NO_FILTERS = {};

const OUTCOME_LABEL: Record<string, string> = {
  applied: "Applied",
  error: "Error",
  signature_invalid: "Bad signature",
  invalid_json: "Invalid JSON",
  ignored_event: "Ignored",
  unknown_subaccount: "Unknown subaccount",
  missing_reference: "Missing reference",
  unknown_reference: "Unknown reference",
  rejected: "Rejected (mismatch)",
};

function outcomeVariant(outcome: string): BadgeVariant {
  if (outcome === "applied") return "success";
  if (outcome === "error" || outcome === "signature_invalid") return "danger";
  if (outcome === "ignored_event") return "default";
  return "warning";
}

function formatWhen(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function detailText(errorMessage: string, payloadPreview: string) {
  const error = errorMessage.trim();
  if (error) return error;
  const preview = payloadPreview.trim();
  if (preview) return preview;
  return "—";
}

export default function WebhooksPage() {
  return (
    <Suspense fallback={<p className="text-sm text-ink/70">Loading deliveries…</p>}>
      <WebhooksList />
    </Suspense>
  );
}

function WebhooksList() {
  const list = useListParams({ defaults: NO_FILTERS });
  const webhooks = useQuery({
    queryKey: ["platform", "webhooks", list.page],
    queryFn: () => fetchWebhookLogs({ page: list.page }),
    placeholderData: keepPreviousData,
  });
  const { data, isLoading, error } = webhooks;
  useClampPage(list, webhooks);

  const logs = data?.results ?? [];

  return (
    <div>
      <PageHeader
        title="Webhooks"
        description="Paystack deliveries recorded by the API, newest first. Replay stays on Django."
      />

      {isLoading ? <p className="text-sm text-ink/70">Loading deliveries…</p> : null}
      {error ? (
        <p className="text-sm text-danger-ink">
          {error instanceof Error ? error.message : "Failed to load"}
        </p>
      ) : null}

      {data && logs.length === 0 ? (
        <EmptyState
          headline="No deliveries yet"
          body="Rows appear after Paystack posts to the API."
        />
      ) : null}

      {data && logs.length > 0 ? (
        <div className="space-y-3 md:hidden">
          {logs.map((row) => {
            const detail = detailText(row.error_message, row.payload_preview);
            return (
              <ListCard
                key={row.id}
                title={row.school_name ?? "Unknown school"}
                meta={formatWhen(row.received_at)}
                badge={
                  <>
                    <Badge variant={outcomeVariant(row.outcome)}>
                      {OUTCOME_LABEL[row.outcome] ?? row.outcome}
                    </Badge>
                    {!row.signature_valid ? <Badge variant="danger">Bad signature</Badge> : null}
                  </>
                }
                fields={[
                  { label: "Event", value: row.event || "—", mono: Boolean(row.event) },
                  { label: "Reference", value: row.reference || "—", mono: Boolean(row.reference) },
                  {
                    label: "Subaccount",
                    value: row.subaccount_code || "—",
                    mono: Boolean(row.subaccount_code),
                  },
                  {
                    label: "Detail",
                    value: <span className="line-clamp-3">{detail}</span>,
                  },
                ]}
              />
            );
          })}
        </div>
      ) : null}

      {data && logs.length > 0 ? (
        <Card className="hidden md:block">
          <CardBody className="p-0">
            <Table className="border-0 shadow-none">
              <THead>
                <TR>
                  <TH>Received</TH>
                  <TH>Outcome</TH>
                  <TH>Event</TH>
                  <TH>Reference</TH>
                  <TH>Subaccount</TH>
                  <TH>School</TH>
                  <TH>Signature</TH>
                  <TH>Error</TH>
                </TR>
              </THead>
              <TBody>
                {logs.map((row) => {
                  const detail = detailText(row.error_message, row.payload_preview);
                  return (
                    <TR key={row.id}>
                      <TD className="whitespace-nowrap text-ink/80">
                        {formatWhen(row.received_at)}
                      </TD>
                      <TD>
                        <Badge variant={outcomeVariant(row.outcome)}>
                          {OUTCOME_LABEL[row.outcome] ?? row.outcome}
                        </Badge>
                      </TD>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>
                        {row.event || "—"}
                      </TD>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>
                        {row.reference || "—"}
                      </TD>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>
                        {row.subaccount_code || "—"}
                      </TD>
                      <TD>{row.school_name ?? "—"}</TD>
                      <TD>
                        <Badge variant={row.signature_valid ? "success" : "danger"}>
                          {row.signature_valid ? "Valid" : "Invalid"}
                        </Badge>
                      </TD>
                      <TD className="max-w-xs truncate" title={detail === "—" ? undefined : detail}>
                        {detail}
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          </CardBody>
        </Card>
      ) : null}
      {data && data.count > 0 ? (
        <Pager
          className="mt-4"
          label="Webhook deliveries"
          page={list.page}
          pageSize={LIST_PAGE_SIZE}
          count={data.count}
          onPage={list.setPage}
          busy={webhooks.isFetching}
          noun={["delivery", "deliveries"]}
        />
      ) : null}
    </div>
  );
}
