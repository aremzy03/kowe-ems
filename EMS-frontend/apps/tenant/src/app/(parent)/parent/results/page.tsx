"use client";

import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  EmptyState,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { ParentTranscripts } from "@/components/transcripts/ParentTranscripts";
import { Toast } from "@/components/ui/client";
import { assessmentApi, downloadBlob } from "@/lib/api/assessment";
import { ApiRequestError } from "@/lib/api/client";
import { useParentChildren } from "@/lib/parent/children";
import { ChildTermPicker, useChildTerm } from "@/lib/parent/use-child-term";

type SubjectResult = {
  id?: string;
  subject?: string;
  subject_name?: string;
  subject_code?: string;
  computed_score?: string | number;
  /** False when no marks were entered; left out of the average. */
  is_assessed?: boolean;
  grade?: string | null;
  grade_remark?: string | null;
  components?: { name: string; max_score: string; score: string | null }[];
};

type ResultsSummary = {
  overall_average?: string | number;
  class_position?: number | null;
  position_display?: string | null;
  class_size?: number | null;
  teacher_remark?: string | null;
  admin_remark?: string | null;
  is_published?: boolean;
};

type StudentResultsPayload = {
  student_name?: string;
  admission_number?: string;
  term_name?: string;
  session_name?: string;
  class_name?: string | null;
  summary?: ResultsSummary | null;
  subject_results?: SubjectResult[];
  grading_scale?: { grade: string; range: string; remark: string }[];
  is_published?: boolean;
  detail?: string;
};

function mono(value: string | number | null | undefined): string {
  if (value == null || value === "") return "—";
  return String(value);
}

function scoreText(value: string | null): string {
  if (value == null) return "—";
  const n = Number(value);
  return Number.isFinite(n) ? String(n) : value;
}

/** report-card-BUILD2-PROBE-2026-2027-2nd.pdf (item 12c) */
function fileName(admission: string, session: string, term: string): string {
  const safe = (v: string) => v.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "");
  return `report-card-${[admission, session, term].map(safe).filter(Boolean).join("-")}.pdf`;
}

export default function ParentResultsPage() {
  const { selected } = useParentChildren();
  const { termId, term, terms, setTermId } = useChildTerm();
  const results = useQuery({
    queryKey: ["assessment", "student-results", selected?.id, termId],
    queryFn: () => assessmentApi.studentResults(selected!.id, termId) as Promise<StudentResultsPayload>,
    enabled: Boolean(selected?.id && termId),
  });
  const [toastOpen, setToastOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  async function downloadPdf() {
    if (!selected || !termId) return;
    try {
      const blob = await assessmentApi.reportCardPdf(selected.id, termId);
      downloadBlob(
        blob,
        fileName(selected.admissionNumber || selected.name, term?.session_name ?? "", term?.name ?? ""),
      );
      setToastOpen(true);
      setError(null);
    } catch (err) {
      if (err instanceof ApiRequestError && (err.status === 404 || err.status === 403)) {
        setError(err.detail || "Results are not published for this term yet. The report card is unavailable.");
        return;
      }
      const message = err instanceof Error ? err.message : "PDF download failed";
      setError(
        /404|not published|unpublished/i.test(message)
          ? "Results are not published for this term yet. The report card is unavailable."
          : message,
      );
    }
  }

  if (!selected) {
    return <EmptyState headline="Select a child" body="Link a student to view results." />;
  }

  if (!termId) {
    return (
      <div className="mx-auto w-full max-w-5xl space-y-4">
        <PageHeader title="Results" description={`${selected.name} · term results`} />
        <EmptyState
          headline="Not in a class yet"
          body="Results show once the school places your child in a class for a term."
        />
      </div>
    );
  }

  const payload = results.data;
  const unpublished =
    payload?.is_published === false ||
    (payload != null && !payload.summary && (payload.subject_results?.length ?? 0) === 0);
  const subjects = payload?.subject_results ?? [];
  const summary = payload?.summary;
  const termTitle = [payload?.session_name ?? term?.session_name, payload?.term_name ?? term?.name]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="mx-auto w-full max-w-5xl space-y-4">
      <PageHeader
        title="Results"
        description={`${selected.name} · ${[payload?.class_name ?? term?.class_name, termTitle].filter(Boolean).join(" · ")}`}
        actions={
          <Button size="sm" onClick={() => void downloadPdf()} disabled={!payload || unpublished}>
            Download report card
          </Button>
        }
      />
      <ChildTermPicker terms={terms} value={termId} onChange={setTermId} />
      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}

      {results.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}

      {results.error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {results.error instanceof Error ? results.error.message : "Failed to load results"}
        </p>
      ) : null}

      {!results.isLoading && !results.error && unpublished ? (
        <EmptyState
          headline="Results not published"
          body={
            payload?.detail ||
            "Results are not published for this term yet. Check back after the school publishes report cards."
          }
        />
      ) : null}

      {!results.isLoading && !results.error && !unpublished && payload ? (
        <>
          {summary ? (
            <div className="grid gap-3 sm:grid-cols-3">
              <Card>
                <CardBody className="space-y-1 py-4">
                  <p className="text-sm font-medium text-ink/70">Average</p>
                  <p className="text-2xl font-bold" style={{ fontFamily: "var(--font-mono)" }}>
                    {mono(summary.overall_average)}
                  </p>
                </CardBody>
              </Card>
              <Card>
                <CardBody className="space-y-1 py-4">
                  <p className="text-sm font-medium text-ink/70">Position in class</p>
                  <p className="text-2xl font-bold" style={{ fontFamily: "var(--font-mono)" }}>
                    {mono(summary.position_display ?? summary.class_position)}
                  </p>
                </CardBody>
              </Card>
              <Card>
                <CardBody className="space-y-1 py-4">
                  <p className="text-sm font-medium text-ink/70">Term</p>
                  <p className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                    {termTitle || "—"}
                  </p>
                </CardBody>
              </Card>
            </div>
          ) : null}

          <Card>
            <CardBody className="p-0">
              <Table bare className="max-sm:[&_td]:px-2 max-sm:[&_th]:px-2">
                <THead>
                  <TR>
                    <TH>Subject</TH>
                    <TH className="text-right">Score</TH>
                    <TH>Grade</TH>
                    <TH className="text-right max-sm:hidden">
                      <span className="sr-only">Details</span>
                    </TH>
                  </TR>
                </THead>
                <TBody>
                  {subjects.length === 0 ? (
                    <TR>
                      <TD colSpan={4} className="text-sm text-ink/70">
                        No subject scores for this term.
                      </TD>
                    </TR>
                  ) : (
                    subjects.map((row, i) => {
                      const key = row.id ?? row.subject_code ?? String(i);
                      const expanded = open === key;
                      const hasBreakdown = (row.components?.length ?? 0) > 0 && row.is_assessed !== false;
                      // On phones the toggle sits under the subject name so the
                      // table fits in three columns without scrolling sideways.
                      const toggle = (className: string) =>
                        hasBreakdown ? (
                          <button
                            type="button"
                            className={`text-sm font-medium underline underline-offset-2 ${className}`}
                            aria-expanded={expanded}
                            onClick={() => setOpen(expanded ? null : key)}
                          >
                            {expanded ? "Hide" : "Breakdown"}
                          </button>
                        ) : null;
                      return (
                        <Fragment key={key}>
                          <TR>
                            <TD className="font-medium">
                              {row.subject_name ?? "—"}
                              {toggle("mt-1 block font-normal sm:hidden")}
                            </TD>
                            <TD className="text-right" style={{ fontFamily: "var(--font-mono)" }}>
                              {row.is_assessed === false ? (
                                <span className="text-sm text-ink/70" style={{ fontFamily: "var(--font-body)" }}>
                                  Not assessed
                                </span>
                              ) : (
                                mono(row.computed_score)
                              )}
                            </TD>
                            <TD>
                              {row.grade ? (
                                <span>
                                  <strong style={{ fontFamily: "var(--font-mono)" }}>{row.grade}</strong>
                                  {row.grade_remark ? (
                                    <span className="text-ink/70 max-sm:block max-sm:text-xs">
                                      <span className="max-sm:hidden"> · </span>
                                      {row.grade_remark}
                                    </span>
                                  ) : null}
                                </span>
                              ) : (
                                "—"
                              )}
                            </TD>
                            <TD className="text-right max-sm:hidden">{toggle("")}</TD>
                          </TR>
                          {expanded ? (
                            <TR>
                              <TD colSpan={4} className="bg-paper-tint/50">
                                <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
                                  {row.components!.map((c) => (
                                    <li key={c.name}>
                                      {c.name}:{" "}
                                      <span style={{ fontFamily: "var(--font-mono)" }}>
                                        {scoreText(c.score)} / {scoreText(c.max_score)}
                                      </span>
                                    </li>
                                  ))}
                                </ul>
                              </TD>
                            </TR>
                          ) : null}
                        </Fragment>
                      );
                    })
                  )}
                </TBody>
              </Table>
            </CardBody>
          </Card>

          {subjects.some((row) => row.is_assessed === false) ? (
            <p className="text-sm text-ink/70">
              &ldquo;Not assessed&rdquo; means no marks were entered for that subject this term. It is not
              counted in the average.
            </p>
          ) : null}

          {payload.grading_scale?.length ? (
            <p className="text-xs text-ink/70">
              Grades: {payload.grading_scale.map((b) => `${b.grade} ${b.range}`).join(" · ")}
            </p>
          ) : null}

          {summary?.teacher_remark || summary?.admin_remark ? (
            <Card>
              <CardBody className="space-y-2">
                {summary.teacher_remark ? (
                  <p className="text-sm">
                    <span className="font-medium">Class teacher: </span>
                    {summary.teacher_remark}
                  </p>
                ) : null}
                {summary.admin_remark ? (
                  <p className="text-sm">
                    <span className="font-medium">Principal: </span>
                    {summary.admin_remark}
                  </p>
                ) : null}
              </CardBody>
            </Card>
          ) : null}
        </>
      ) : null}

      <ParentTranscripts
        childId={selected.id}
        childName={selected.name.split(" ")[0] || selected.name}
        admissionNumber={selected.admissionNumber || selected.name}
      />

      <Toast open={toastOpen} onClose={() => setToastOpen(false)} message="Report card download started." />
    </div>
  );
}
