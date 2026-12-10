import { apiFetch } from "@/lib/api/client";
import { fetchAllPages, fetchPage } from "@/lib/api/paginate";

/** Transcripts (item 13). */

export type IssuedTranscript = {
  id: string;
  /** KWE-ABCD-2345 */
  code: string;
  sessions_covered: string;
  issued_at: string;
  issued_by: string;
  revoked_at: string | null;
  revoke_reason: string;
};

export type IssuedTranscriptRow = IssuedTranscript & {
  student: string;
  student_name: string;
  admission_number: string;
  purpose: string;
};

export type TranscriptRequestStatus = "pending" | "issued" | "declined";

export type TranscriptRequest = {
  id: string;
  student: string;
  student_name: string;
  admission_number: string;
  purpose: string;
  recipient: string;
  status: TranscriptRequestStatus;
  status_label: string;
  created_at: string;
  decided_at: string | null;
  decline_reason: string;
  issued: IssuedTranscript | null;
  /** Admin only. */
  requested_by?: string;
  decided_by?: string;
  /** Admin only, waiting requests: the student's unpaid fees across all terms. */
  owed?: string | null;
  published_terms?: number;
};

export type TranscriptCheck = {
  valid: boolean;
  status: "valid" | "revoked" | "not_found";
  detail?: string;
  code?: string;
  school_name?: string;
  student_name?: string;
  admission_number?: string;
  sessions_covered?: string;
  issued_at?: string;
  revoked_at?: string | null;
};

const BASE = "/api/assessment/transcripts";

async function pdf(path: string): Promise<Blob> {
  // DRF only advertises JSON; a strict application/pdf Accept gets a 406.
  const data = await apiFetch<ArrayBuffer>(path, { auth: true, headers: { Accept: "*/*" } });
  return new Blob([data], { type: "application/pdf" });
}

export const transcriptsApi = {
  /** Every request the caller can see (all pages): a parent's short list. */
  requests: () => fetchAllPages<TranscriptRequest>(`${BASE}/requests/`),
  /** Admin table: one page, waiting requests first. */
  requestsPage: (params: { status?: TranscriptRequest["status"]; page?: number }) =>
    fetchPage<TranscriptRequest>(`${BASE}/requests/`, params),
  createRequest: (body: { student: string; purpose: string; recipient?: string }) =>
    apiFetch<TranscriptRequest>(`${BASE}/requests/`, { method: "POST", body, auth: true }),
  issueRequest: (id: string) =>
    apiFetch<IssuedTranscript>(`${BASE}/requests/${id}/issue/`, { method: "POST", auth: true }),
  declineRequest: (id: string, reason: string) =>
    apiFetch(`${BASE}/requests/${id}/decline/`, { method: "POST", body: { reason }, auth: true }),
  issueDirect: (student: string) =>
    apiFetch<IssuedTranscript>(`${BASE}/issue/`, { method: "POST", body: { student }, auth: true }),
  /** Every issued transcript, optionally for one student (all pages). */
  issued: (student?: string) =>
    fetchAllPages<IssuedTranscriptRow>(
      `${BASE}/issued/${student ? `?student=${encodeURIComponent(student)}` : ""}`,
    ),
  /** Admin table: one page, newest first. */
  issuedPage: (params: { student?: string; page?: number }) =>
    fetchPage<IssuedTranscriptRow>(`${BASE}/issued/`, params),
  revoke: (id: string, reason: string) =>
    apiFetch<IssuedTranscript>(`${BASE}/issued/${id}/revoke/`, { method: "POST", body: { reason }, auth: true }),
  previewPdf: (student: string) => pdf(`${BASE}/preview/${student}/`),
  issuedPdf: (id: string) => pdf(`${BASE}/issued/${id}/pdf/`),
  /** Public: no login. */
  verify: (code: string) =>
    apiFetch<TranscriptCheck>(`${BASE}/verify/${encodeURIComponent(code.trim())}/`),
};

export function transcriptFileName(admission: string, code?: string): string {
  const safe = admission.replace(/[^A-Za-z0-9._-]+/g, "-");
  return `transcript-${safe}-${code ?? "preview"}.pdf`;
}
