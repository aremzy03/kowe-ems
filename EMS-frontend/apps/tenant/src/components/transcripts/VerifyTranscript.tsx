"use client";

import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import { ApiRequestError } from "@/lib/api/client";
import { transcriptsApi, type TranscriptCheck } from "@/lib/api/transcripts";
import { formatDay } from "@/lib/format-date";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-3 py-1.5 text-sm">
      <dt className="text-ink/70">{label}</dt>
      <dd className="min-w-0 break-words font-medium">{children}</dd>
    </div>
  );
}

/**
 * Public transcript check (item 13c): a university or employer scans the
 * QR or types the code. Shows who it was issued to, never scores.
 */
export function VerifyTranscript({ code }: { code?: string }) {
  const router = useRouter();
  const [typed, setTyped] = useState(code ?? "");
  const check = useQuery<TranscriptCheck>({
    queryKey: ["transcript-verify", code],
    enabled: Boolean(code),
    retry: false,
    queryFn: async () => {
      try {
        return await transcriptsApi.verify(code!);
      } catch (err) {
        if (err instanceof ApiRequestError && err.status === 404) {
          return { valid: false, status: "not_found" } satisfies TranscriptCheck;
        }
        throw err;
      }
    },
  });
  const data = check.data;
  const tooMany = check.error instanceof ApiRequestError && check.error.status === 429;

  return (
    <AuthShell>
      <div className="mb-6 text-center">
        <h1 className="text-xl font-bold tracking-tight" style={{ fontFamily: "var(--font-heading)" }}>
          Check a transcript
        </h1>
        <p className="mt-2 text-ink/75">Type the code printed next to the QR at the bottom of the transcript.</p>
      </div>

      <div className="space-y-5 rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg">
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            // "kwe zce9 dnnn" → KWE-ZCE9-DNNN, so the address reads like the paper.
            let clean = typed.toUpperCase().replace(/[^A-Z0-9]/g, "");
            if (clean.length === 11 && clean.startsWith("KWE")) clean = clean.slice(3);
            const next = clean.length === 8 ? `KWE-${clean.slice(0, 4)}-${clean.slice(4)}` : clean;
            if (next) router.push(`/verify/${encodeURIComponent(next)}`);
          }}
        >
          <Label htmlFor="verify-code">Transcript code</Label>
          <div className="flex gap-2">
            <Input
              id="verify-code"
              value={typed}
              autoComplete="off"
              spellCheck={false}
              placeholder="KWE-ABCD-2345"
              onChange={(e) => setTyped(e.target.value)}
              style={{ fontFamily: "var(--font-mono)" }}
            />
            <Button type="submit" disabled={!typed.trim()}>
              Check
            </Button>
          </div>
        </form>

        {code && check.isLoading ? <p className="text-sm text-ink/70">Checking…</p> : null}

        {tooMany ? (
          <p role="alert" className="rounded-[var(--radius-nb-sm)] border-2 border-ink bg-wash-warning px-4 py-3 text-sm">
            Too many checks from this connection. Wait a minute and try again.
          </p>
        ) : check.isError ? (
          <p role="alert" className="text-sm text-danger-ink">
            Couldn&apos;t check the code right now. Try again in a moment.
          </p>
        ) : null}

        {data?.status === "not_found" ? (
          <div role="status" className="rounded-[var(--radius-nb-sm)] border-2 border-ink bg-wash-danger px-4 py-3">
            <p className="font-bold" style={{ fontFamily: "var(--font-heading)" }}>
              No transcript with that code
            </p>
            <p className="mt-1 text-sm">
              Check the code against the paper copy. If it still doesn&apos;t match, contact the school before relying on
              the transcript.
            </p>
          </div>
        ) : null}

        {data && data.status !== "not_found" ? (
          <div
            role="status"
            className={`rounded-[var(--radius-nb-sm)] border-2 border-ink px-4 py-3 ${data.valid ? "bg-wash-success" : "bg-wash-danger"}`}
          >
            <p className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
              {data.valid ? "Valid transcript" : "Not valid: withdrawn by the school"}
            </p>
            <p className="text-sm">
              {data.valid
                ? `${data.school_name} issued this transcript. Check that the name and sessions match the paper copy.`
                : `${data.school_name} withdrew this transcript on ${formatDay(data.revoked_at)}. Ask the holder for a new one.`}
            </p>
            <dl className="mt-3 divide-y divide-ink/15 border-t border-ink/20">
              <Row label="School">{data.school_name}</Row>
              <Row label="Student">{data.student_name}</Row>
              <Row label="Admission no.">
                <span style={{ fontFamily: "var(--font-mono)" }}>{data.admission_number}</span>
              </Row>
              <Row label="Sessions">{data.sessions_covered}</Row>
              <Row label="Issued">{formatDay(data.issued_at)}</Row>
              <Row label="Code">
                <span style={{ fontFamily: "var(--font-mono)" }}>{data.code}</span>
              </Row>
            </dl>
          </div>
        ) : null}
      </div>
      <p className="mt-6 text-center text-xs text-ink/70">
        This page confirms who a transcript was issued to. Scores are only on the transcript itself.
      </p>
    </AuthShell>
  );
}
