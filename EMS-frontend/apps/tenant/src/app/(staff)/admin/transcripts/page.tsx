"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  Money,
  PageHeader,
  Pager,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import {
  transcriptFileName,
  transcriptsApi,
  type IssuedTranscriptRow,
  type TranscriptRequest,
} from "@/lib/api/transcripts";
import { formatDateTime, formatDay } from "@/lib/format-date";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

const TAB_PARAMS = { tab: "requests" };
const NO_FILTERS = {};

type Tab = "requests" | "issued";
type ReasonFor = { kind: "decline"; row: TranscriptRequest } | { kind: "revoke"; row: IssuedTranscriptRow };

const STATUS_VARIANT = { pending: "warning", issued: "success", declined: "default" } as const;

/** Transcript requests from parents and every transcript issued (item 13). */
export default function AdminTranscriptsPage() {
  return (
    <Suspense fallback={null}>
      <AdminTranscriptsInner />
    </Suspense>
  );
}

function AdminTranscriptsInner() {
  const qc = useQueryClient();
  // Requests and issued page separately: ?rpage= and ?ipage=.
  const view = useListParams({ defaults: TAB_PARAMS });
  const tab: Tab = view.filters.tab === "issued" ? "issued" : "requests";
  const setTab = (next: Tab) => view.setFilter("tab", next);
  const requestList = useListParams({ prefix: "r", defaults: NO_FILTERS });
  const issuedList = useListParams({ prefix: "i", defaults: NO_FILTERS });
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [reasonFor, setReasonFor] = useState<ReasonFor | null>(null);
  const [reason, setReason] = useState("");

  const requests = useQuery({
    queryKey: ["transcripts", "requests", "page", requestList.page],
    queryFn: () => transcriptsApi.requestsPage({ page: requestList.page }),
    placeholderData: keepPreviousData,
  });
  const issued = useQuery({
    queryKey: ["transcripts", "issued", "page", issuedList.page],
    queryFn: () => transcriptsApi.issuedPage({ page: issuedList.page }),
    placeholderData: keepPreviousData,
  });
  useClampPage(requestList, requests);
  useClampPage(issuedList, issued);
  // The count comes from the server so it stays right past one page.
  const pending = useQuery({
    queryKey: ["transcripts", "requests", "pending-count"],
    queryFn: () => transcriptsApi.requestsPage({ status: "pending" }),
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["transcripts"] });
  };
  const waiting = pending.data?.count ?? 0;

  const issue = useMutation({
    mutationFn: (row: TranscriptRequest) => transcriptsApi.issueRequest(row.id),
    onSuccess: (t, row) => {
      setError(null);
      setToast(`Transcript ${t.code} issued for ${row.student_name}. The parent has been told.`);
      refresh();
    },
    onError: (err) => setError(formatApiError(err, "Could not issue the transcript")),
  });

  const withReason = useMutation({
    mutationFn: async ({ target, text }: { target: ReasonFor; text: string }) =>
      target.kind === "decline"
        ? transcriptsApi.declineRequest(target.row.id, text)
        : transcriptsApi.revoke(target.row.id, text),
    onSuccess: (_data, { target }) => {
      setError(null);
      setReasonFor(null);
      setReason("");
      setToast(
        target.kind === "decline"
          ? `Request declined. ${target.row.student_name}'s parent has been told why.`
          : `Transcript ${target.row.code} revoked. The check page now shows it as not valid.`,
      );
      refresh();
    },
    onError: (err) => setError(formatApiError(err, "Could not save")),
  });

  async function download(key: string, load: () => Promise<Blob>, name: string) {
    setBusy(key);
    setError(null);
    try {
      downloadBlob(await load(), name);
    } catch (err) {
      setError(formatApiError(err, "Download failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Transcripts"
        description="Parents ask for a transcript from their Results page. To issue one without a request, open the student's profile."
      />

      <div className="flex gap-2" role="tablist">
        {(
          [
            ["requests", waiting ? `Requests (${waiting} waiting)` : "Requests"],
            ["issued", "Issued"],
          ] as const
        ).map(([key, label]) => (
          <Button
            key={key}
            role="tab"
            aria-selected={tab === key}
            size="sm"
            variant={tab === key ? "primary" : "ghost"}
            onClick={() => setTab(key)}
          >
            {label}
          </Button>
        ))}
      </div>

      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}

      {tab === "requests" ? (
        requests.isLoading ? (
          <p className="text-sm text-ink/70">Loading…</p>
        ) : !requests.data?.count ? (
          <EmptyState headline="No requests yet" body="Requests from parents show here, waiting ones first." />
        ) : (
          <Card>
            <CardBody className="p-0">
              <Table bare stack>
                <THead>
                  <TR>
                    <TH>Student</TH>
                    <TH>For</TH>
                    <TH>Asked</TH>
                    <TH>Status</TH>
                    <TH className="text-right">
                      <span className="sr-only">Actions</span>
                    </TH>
                  </TR>
                </THead>
                <TBody>
                  {requests.data.results.map((row) => {
                    const owed = Number(row.owed ?? 0);
                    return (
                      <TR key={row.id}>
                        <TD>
                          <Link href={`/admin/students/${row.student}`} className="font-medium underline-offset-2 hover:underline">
                            {row.student_name}
                          </Link>
                          <div className="text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                            {row.admission_number}
                          </div>
                        </TD>
                        <TD className="max-w-xs text-sm">
                          {row.purpose}
                          {row.recipient ? <div className="text-xs text-ink/70">To: {row.recipient}</div> : null}
                        </TD>
                        <TD className="text-sm">
                          {formatDay(row.created_at)}
                          <div className="text-xs text-ink/70">by {row.requested_by || "—"}</div>
                        </TD>
                        <TD className="text-sm">
                          <Badge variant={STATUS_VARIANT[row.status]}>{row.status_label}</Badge>
                          {row.status === "pending" ? (
                            <div className="mt-1 space-y-1">
                              <p className="text-xs text-ink/70">
                                {row.published_terms
                                  ? `${row.published_terms} published ${row.published_terms === 1 ? "term" : "terms"}`
                                  : "No published terms"}
                              </p>
                              {owed > 0 ? (
                                <p className="w-fit rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-2 py-0.5 text-xs">
                                  Owes <Money amount={owed} /> in fees
                                </p>
                              ) : null}
                            </div>
                          ) : null}
                          {row.status === "issued" && row.issued ? (
                            <div className="mt-1 text-xs" style={{ fontFamily: "var(--font-mono)" }}>
                              {row.issued.code}
                            </div>
                          ) : null}
                          {row.status === "declined" ? (
                            <div className="mt-1 max-w-xs text-xs text-ink/70">{row.decline_reason}</div>
                          ) : null}
                        </TD>
                        <TD className="text-right">
                          {row.status === "pending" ? (
                            <div className="flex flex-wrap justify-end gap-2">
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={busy === `p-${row.id}` || !row.published_terms}
                                onClick={() =>
                                  download(
                                    `p-${row.id}`,
                                    () => transcriptsApi.previewPdf(row.student),
                                    transcriptFileName(row.admission_number),
                                  )
                                }
                              >
                                {busy === `p-${row.id}` ? "Preparing…" : "Preview"}
                              </Button>
                              <Button
                                size="sm"
                                disabled={issue.isPending || !row.published_terms}
                                onClick={() => issue.mutate(row)}
                              >
                                Issue
                              </Button>
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                  setReason("");
                                  setReasonFor({ kind: "decline", row });
                                }}
                              >
                                Decline
                              </Button>
                            </div>
                          ) : row.issued ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={busy === row.issued.id}
                              onClick={() =>
                                download(
                                  row.issued!.id,
                                  () => transcriptsApi.issuedPdf(row.issued!.id),
                                  transcriptFileName(row.admission_number, row.issued!.code),
                                )
                              }
                            >
                              Download
                            </Button>
                          ) : null}
                        </TD>
                      </TR>
                    );
                  })}
                </TBody>
              </Table>
            </CardBody>
            <div className="border-t border-ink/15 px-4 py-3">
              <Pager
                label="Transcript requests"
                page={requestList.page}
                pageSize={LIST_PAGE_SIZE}
                count={requests.data.count}
                onPage={requestList.setPage}
                busy={requests.isFetching}
                noun={["request", "requests"]}
              />
            </div>
          </Card>
        )
      ) : issued.isLoading ? (
        <p className="text-sm text-ink/70">Loading…</p>
      ) : !issued.data?.count ? (
        <EmptyState headline="Nothing issued yet" body="Every transcript the school issues is listed here with its check code." />
      ) : (
        <Card>
          <CardBody className="p-0">
            <Table bare stack>
              <THead>
                <TR>
                  <TH>Code</TH>
                  <TH>Student</TH>
                  <TH>Sessions</TH>
                  <TH>Issued</TH>
                  <TH>Status</TH>
                  <TH className="text-right">
                    <span className="sr-only">Actions</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {issued.data.results.map((t) => (
                  <TR key={t.id}>
                    <TD className="whitespace-nowrap" style={{ fontFamily: "var(--font-mono)" }}>
                      {t.code}
                    </TD>
                    <TD>
                      <Link href={`/admin/students/${t.student}`} className="font-medium underline-offset-2 hover:underline">
                        {t.student_name}
                      </Link>
                      {t.purpose ? <div className="text-xs text-ink/70">{t.purpose}</div> : null}
                    </TD>
                    <TD className="text-sm">{t.sessions_covered}</TD>
                    <TD className="text-sm">
                      {formatDateTime(t.issued_at)}
                      <div className="text-xs text-ink/70">by {t.issued_by || "—"}</div>
                    </TD>
                    <TD className="text-sm">
                      {t.revoked_at ? (
                        <>
                          <Badge variant="danger">Revoked</Badge>
                          <div className="mt-1 max-w-xs text-xs text-ink/70">{t.revoke_reason}</div>
                        </>
                      ) : (
                        <Badge variant="success">Valid</Badge>
                      )}
                    </TD>
                    <TD className="text-right">
                      <div className="flex flex-wrap justify-end gap-2">
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busy === t.id}
                          onClick={() =>
                            download(t.id, () => transcriptsApi.issuedPdf(t.id), transcriptFileName(t.admission_number, t.code))
                          }
                        >
                          {busy === t.id ? "Preparing…" : "Download"}
                        </Button>
                        {!t.revoked_at ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => {
                              setReason("");
                              setReasonFor({ kind: "revoke", row: t });
                            }}
                          >
                            Revoke
                          </Button>
                        ) : null}
                      </div>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardBody>
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Issued transcripts"
              page={issuedList.page}
              pageSize={LIST_PAGE_SIZE}
              count={issued.data.count}
              onPage={issuedList.setPage}
              busy={issued.isFetching}
              noun={["transcript", "transcripts"]}
            />
          </div>
        </Card>
      )}

      <Modal
        open={reasonFor !== null}
        onClose={() => setReasonFor(null)}
        title={
          reasonFor?.kind === "revoke"
            ? `Revoke transcript ${reasonFor.row.code}`
            : `Decline ${reasonFor?.row.student_name ?? ""}'s request`
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setReasonFor(null)}>
              Cancel
            </Button>
            <Button
              variant={reasonFor?.kind === "revoke" ? "destructive" : "primary"}
              disabled={!reason.trim() || withReason.isPending}
              onClick={() => reasonFor && withReason.mutate({ target: reasonFor, text: reason.trim() })}
            >
              {reasonFor?.kind === "revoke" ? "Revoke" : "Decline request"}
            </Button>
          </>
        }
      >
        <div className="space-y-2">
          <Label htmlFor="transcript-reason">Reason</Label>
          <Input
            id="transcript-reason"
            value={reason}
            maxLength={300}
            onChange={(e) => setReason(e.target.value)}
            placeholder={reasonFor?.kind === "revoke" ? "Issued with the wrong date of birth" : "Please collect it from the school office"}
          />
          <p className="text-xs text-ink/70">
            {reasonFor?.kind === "revoke"
              ? "Anyone checking the code will see the transcript is no longer valid. The reason stays private to the school."
              : "The parent sees this reason in the app and by email."}
          </p>
        </div>
      </Modal>

      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
