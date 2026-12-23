"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, Input, Label, SectionError } from "@/components/ui";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { transcriptFileName, transcriptsApi, type TranscriptRequest } from "@/lib/api/transcripts";
import { formatDay } from "@/lib/format-date";

const STATUS_VARIANT = { pending: "warning", issued: "success", declined: "default" } as const;

function statusLabel(row: TranscriptRequest): string {
  if (row.issued?.revoked_at) return "Withdrawn by school";
  if (row.status === "pending") return "Waiting for the school";
  return row.status_label;
}

/** Ask for a transcript and download it once issued (item 13, parent side). */
export function ParentTranscripts({
  childId,
  childName,
  admissionNumber,
}: {
  childId: string;
  childName: string;
  admissionNumber: string;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [purpose, setPurpose] = useState("");
  const [recipient, setRecipient] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const requests = useQuery({ queryKey: ["transcripts", "requests"], queryFn: () => transcriptsApi.requests() });
  const rows = (requests.data ?? []).filter((r) => r.student === childId);
  // Couldn't load past requests: don't let a parent ask twice without knowing.
  const listFailed = requests.isError && requests.data === undefined;
  const waiting = rows.some((r) => r.status === "pending");

  const create = useMutation({
    mutationFn: () =>
      transcriptsApi.createRequest({ student: childId, purpose: purpose.trim(), recipient: recipient.trim() }),
    onSuccess: () => {
      setError(null);
      setOpen(false);
      setPurpose("");
      setRecipient("");
      setNotice("Request sent. We'll email you when the school has issued the transcript.");
      void qc.invalidateQueries({ queryKey: ["transcripts", "requests"] });
    },
    onError: (err) => setError(formatApiError(err, "Could not send the request")),
  });

  async function download(row: TranscriptRequest) {
    if (!row.issued) return;
    setBusy(row.id);
    setError(null);
    try {
      downloadBlob(await transcriptsApi.issuedPdf(row.issued.id), transcriptFileName(admissionNumber, row.issued.code));
    } catch (err) {
      setError(formatApiError(err, "Download failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card id="transcripts">
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle as="h2">Transcript</CardTitle>
        {!open ? (
          <Button size="sm" variant="secondary" disabled={waiting || listFailed} onClick={() => setOpen(true)}>
            Request a transcript
          </Button>
        ) : null}
      </CardHeader>
      <CardBody className="space-y-3 text-sm">
        <p className="text-ink/75">
          A transcript lists {childName}&apos;s published results for every session at this school, signed by the
          school, with a code a university or employer can check.
        </p>

        {open ? (
          <form
            className="space-y-3 rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-paper p-3"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate();
            }}
          >
            <div>
              <Label htmlFor="transcript-purpose">What is it for?</Label>
              <Input
                id="transcript-purpose"
                value={purpose}
                maxLength={200}
                placeholder="Admission to a new school"
                onChange={(e) => setPurpose(e.target.value)}
              />
            </div>
            <div>
              <Label htmlFor="transcript-recipient">Who will receive it? (optional)</Label>
              <Input
                id="transcript-recipient"
                value={recipient}
                maxLength={200}
                placeholder="Admissions office, Kings College Lagos"
                onChange={(e) => setRecipient(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" size="sm" disabled={!purpose.trim() || create.isPending}>
                {create.isPending ? "Sending…" : "Send request"}
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : null}

        {notice ? <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-success px-3 py-2">{notice}</p> : null}
        {error ? (
          <p role="alert" className="text-danger-ink">
            {error}
          </p>
        ) : null}

        {listFailed ? (
          <SectionError
            compact
            what="your transcript requests"
            error={requests.error}
            onRetry={() => void requests.refetch()}
          />
        ) : null}

        {rows.length ? (
          <ul className="divide-y divide-ink/15">
            {rows.map((row) => (
              <li key={row.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                <div className="min-w-0 space-y-1">
                  <p className="font-medium">{row.purpose}</p>
                  <p className="text-xs text-ink/70">
                    Asked {formatDay(row.created_at)}
                    {row.issued ? ` · issued ${formatDay(row.issued.issued_at)} · ` : ""}
                    {row.issued ? <span className="font-mono">{row.issued.code}</span> : null}
                  </p>
                  {row.status === "declined" && row.decline_reason ? (
                    <p className="text-xs">Reason: {row.decline_reason}</p>
                  ) : null}
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={row.issued?.revoked_at ? "danger" : STATUS_VARIANT[row.status]}>{statusLabel(row)}</Badge>
                  {row.issued && !row.issued.revoked_at ? (
                    <Button size="sm" disabled={busy === row.id} onClick={() => void download(row)}>
                      {busy === row.id ? "Preparing…" : "Download"}
                    </Button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </CardBody>
    </Card>
  );
}
