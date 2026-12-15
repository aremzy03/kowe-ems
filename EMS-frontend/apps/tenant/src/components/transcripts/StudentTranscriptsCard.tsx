"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle } from "@/components/ui";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { transcriptFileName, transcriptsApi } from "@/lib/api/transcripts";
import { formatDay } from "@/lib/format-date";

/**
 * Transcripts on the admin student profile (item 13): preview, issue
 * without a parent request (walk-ins, former students), and download.
 */
export function StudentTranscriptsCard({
  studentId,
  admissionNumber,
  hasPublished,
  onDone,
}: {
  studentId: string;
  admissionNumber: string;
  hasPublished: boolean;
  onDone: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const issued = useQuery({
    queryKey: ["transcripts", "issued", studentId],
    queryFn: () => transcriptsApi.issued(studentId),
  });

  const issue = useMutation({
    mutationFn: () => transcriptsApi.issueDirect(studentId),
    onSuccess: async (t) => {
      setError(null);
      void qc.invalidateQueries({ queryKey: ["transcripts"] });
      onDone(`Transcript ${t.code} issued.`);
      await download(t.id, () => transcriptsApi.issuedPdf(t.id), transcriptFileName(admissionNumber, t.code));
    },
    onError: (err) => setError(formatApiError(err, "Could not issue the transcript")),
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

  const rows = issued.data ?? [];

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle>Transcripts</CardTitle>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="ghost"
            disabled={!hasPublished || busy === "preview"}
            onClick={() => download("preview", () => transcriptsApi.previewPdf(studentId), transcriptFileName(admissionNumber))}
          >
            {busy === "preview" ? "Preparing…" : "Preview"}
          </Button>
          <Button size="sm" disabled={!hasPublished || issue.isPending} onClick={() => issue.mutate()}>
            {issue.isPending ? "Issuing…" : "Issue transcript"}
          </Button>
        </div>
      </CardHeader>
      <CardBody className="space-y-2 text-sm">
        {!hasPublished ? (
          <p className="text-ink/70">A transcript needs at least one term of published results.</p>
        ) : rows.length === 0 ? (
          <p className="text-ink/70">None issued yet. A transcript covers every published term, and gets a code anyone can check.</p>
        ) : (
          <ul className="divide-y divide-ink/15">
            {rows.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <span className="font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
                    {t.code}
                  </span>{" "}
                  · {t.sessions_covered} · {formatDay(t.issued_at)}{" "}
                  {t.revoked_at ? <Badge variant="danger">Revoked</Badge> : null}
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy === t.id}
                  onClick={() => download(t.id, () => transcriptsApi.issuedPdf(t.id), transcriptFileName(admissionNumber, t.code))}
                >
                  {busy === t.id ? "Preparing…" : "Download"}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {error ? (
          <p role="alert" className="text-danger-ink">
            {error}
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}
