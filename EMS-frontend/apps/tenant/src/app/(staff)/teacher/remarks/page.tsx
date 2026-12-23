"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Select,
  Textarea,
} from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { academicsApi, currentTerm, type Term } from "@/lib/api/academics";
import { assessmentApi, downloadBlob, type RemarkRosterRow } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { matchesSearch } from "@/lib/matches-search";
import { confirmDiscard, useUnsavedChanges } from "@/lib/unsaved-changes";

const REMARK_MAX = 5000;

function termLabel(term: Term) {
  return [term.session_name, term.name].filter(Boolean).join(" · ") || term.name;
}

function ReportCardButton({ row, term }: { row: RemarkRosterRow; term: string }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (!row.has_summary) {
    return <span className="text-xs text-ink/70">No report card until results are calculated</span>;
  }
  return (
    <Button
      type="button"
      size="sm"
      variant="ghost"
      disabled={busy}
      title="Download this student's report card as it stands now"
      onClick={async () => {
        setBusy(true);
        setFailed(false);
        try {
          const blob = await assessmentApi.reportCardPdf(row.student, term);
          downloadBlob(blob, `report-card-${row.admission_number || row.student}.pdf`);
        } catch {
          setFailed(true);
        } finally {
          setBusy(false);
        }
      }}
    >
      {busy ? "Preparing…" : failed ? "Try again" : "Preview report card"}
    </Button>
  );
}

/**
 * The form class's report-card remarks on one screen (item 11g): a box per
 * student, a "still to write" filter and one save for every changed row.
 */
export default function TeacherRemarksPage() {
  const queryClient = useQueryClient();
  const [pickedTerm, setPickedTerm] = useState("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [search, setSearch] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const ordered = useMemo(
    () => [...(terms.data ?? [])].sort((a, b) => (b.start_date ?? "").localeCompare(a.start_date ?? "")),
    [terms.data],
  );
  const term = pickedTerm || currentTerm(terms.data)?.id || "";

  const roster = useQuery({
    queryKey: ["assessment", "remark-roster", term],
    queryFn: () => assessmentApi.remarkRoster(term),
    enabled: Boolean(term),
  });
  const rows = useMemo(() => roster.data?.results ?? [], [roster.data]);

  useEffect(() => {
    setDrafts({});
    setRowErrors({});
  }, [term]);

  const valueOf = (row: RemarkRosterRow) => drafts[row.student] ?? row.teacher_remark;
  const changed = rows.filter(
    (row) => row.can_edit && drafts[row.student] !== undefined && drafts[row.student].trim() !== row.teacher_remark.trim(),
  );
  useUnsavedChanges(changed.length > 0, "remarks");
  const tooLong = changed.some((row) => valueOf(row).length > REMARK_MAX);
  const written = rows.filter((r) => r.teacher_remark.trim()).length;
  const classNames = [...new Set(rows.map((r) => r.class_name))];

  const q = search.trim().toLowerCase();
  const visible = rows.filter((row) => {
    if (onlyMissing && row.teacher_remark.trim()) return false;
    return matchesSearch(`${row.student_name} ${row.admission_number}`, search);
  });

  const save = useMutation({
    mutationFn: () =>
      assessmentApi.bulkRemarks({
        term,
        rows: changed.map((row) => ({ student: row.student, teacher_remark: valueOf(row).trim() })),
      }),
    onSuccess: (data) => {
      const failed: Record<string, string> = {};
      for (const r of data.results) if (!r.success) failed[r.student] = r.error ?? "Not saved";
      setRowErrors(failed);
      setDrafts((current) => {
        const next = { ...current };
        for (const r of data.results) if (r.success) delete next[r.student];
        return next;
      });
      setError(data.failed ? `${data.failed} not saved. See the rows marked in red.` : null);
      setToast(`${data.succeeded} ${data.succeeded === 1 ? "remark" : "remarks"} saved.`);
      void queryClient.invalidateQueries({ queryKey: ["assessment", "remark-roster", term] });
      void queryClient.invalidateQueries({ queryKey: ["assessment", "my-progress"] });
    },
    onError: (err) => setError(formatApiError(err, "Could not save the remarks")),
  });

  const noFormClass = Boolean(term) && roster.isSuccess && rows.length === 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Remarks"
        description="The class teacher's remark on each report card in your form class."
      />
      <Card>
        <CardBody className="grid gap-3 sm:grid-cols-3">
          <div>
            <Label htmlFor="remark-term">Term</Label>
            <Select id="remark-term" value={term} onChange={(e) => {
                const next = e.target.value;
                confirmDiscard(() => setPickedTerm(next));
              }}>
              {ordered.map((t) => (
                <option key={t.id} value={t.id}>
                  {termLabel(t)}
                  {t.is_active ? " (current)" : ""}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="remark-search">Find a student</Label>
            <Input
              id="remark-search"
              type="search"
              value={search}
              placeholder="Name or admission no."
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <label className="flex min-h-11 cursor-pointer items-center gap-2.5 self-end text-sm">
            <input
              type="checkbox"
              className="size-5 shrink-0 cursor-pointer accent-accent-1 dark:accent-accent-1-ink"
              checked={onlyMissing}
              onChange={(e) => setOnlyMissing(e.target.checked)}
            />
            Only show remarks still to write
          </label>
        </CardBody>
      </Card>

      {roster.isLoading ? <p className="text-sm text-ink/70">Loading your form class…</p> : null}
      {roster.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(roster.error, "Could not load your form class")}
        </p>
      ) : null}

      {noFormClass ? (
        <EmptyState
          headline="No form class this term"
          body="Only a class's form teacher writes the report-card remark. Ask a school admin to make you form teacher of a class if this is yours."
        />
      ) : rows.length > 0 ? (
        <>
          <p className="text-sm text-ink/75">
            {classNames.join(", ")} · <strong>{written}</strong> of {rows.length} remarks written
          </p>

          {classNames.map((className) => {
            const classRows = rows.filter((r) => r.class_name === className);
            const classVisible = visible.filter((r) => r.class_name === className);
            const classPublished = classRows.some((r) => r.is_published);
            const classNotCalculated = classRows.filter((r) => !r.has_summary).length;
            const classWritten = classRows.filter((r) => r.teacher_remark.trim()).length;
            if (classVisible.length === 0 && (q || onlyMissing)) return null;
            return (
              <section key={className} className="space-y-3" aria-label={`Remarks for ${className}`}>
                <h2 className="flex flex-wrap items-baseline gap-x-3 text-lg font-semibold">
                  {className}
                  <span className="text-sm font-normal text-ink/70">
                    {classWritten} of {classRows.length} written
                  </span>
                </h2>
                {classPublished ? (
                  <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-info px-4 py-3 text-sm">
                    Results for {className} are published, so its remarks are locked.
                    {classNotCalculated > 0
                      ? ` ${classNotCalculated} of ${classRows.length} students ${classNotCalculated === 1 ? "has" : "have"} no results yet.`
                      : ""}{" "}
                    A school admin must unpublish the class to change{" "}
                    {classNotCalculated > 0 ? "remarks or add the missing results" : "them"}.
                  </p>
                ) : classNotCalculated > 0 ? (
                  <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-4 py-3 text-sm">
                    Results for {classNotCalculated === classRows.length ? className : `${classNotCalculated} ${classNotCalculated === 1 ? "student" : "students"} in ${className}`}{" "}
                    haven&apos;t been calculated yet, so their remarks can&apos;t be saved. Click Recompute on the{" "}
                    <Link href="/teacher/broadsheet" className="font-medium underline">
                      Broadsheet
                    </Link>{" "}
                    first.
                  </p>
                ) : null}
                <ul className="space-y-3">
                  {classVisible.map((row) => {
                    const value = valueOf(row);
                    const dirty = drafts[row.student] !== undefined && value.trim() !== row.teacher_remark.trim();
                    const rowError = rowErrors[row.student];
                    return (
                      <li key={row.student}>
                        <Card>
                          <CardBody className="space-y-2">
                            <div className="flex flex-wrap items-baseline justify-between gap-2">
                              <p className="font-semibold">
                                {row.student_name}
                                <span className="ml-2 text-xs font-normal text-ink/70 font-mono">
                                  {row.admission_number}
                                </span>
                              </p>
                              <span className="flex items-center gap-2">
                                {dirty ? <Badge variant="warning">Not saved</Badge> : row.teacher_remark ? <Badge variant="success">Written</Badge> : <Badge>To write</Badge>}
                                <ReportCardButton row={row} term={term} />
                              </span>
                            </div>
                            <Label htmlFor={`remark-${row.student}`} className="sr-only">
                              Remark for {row.student_name}
                            </Label>
                            <Textarea
                              id={`remark-${row.student}`}
                              rows={2}
                              value={value}
                              disabled={!row.can_edit}
                              aria-invalid={Boolean(rowError) || value.length > REMARK_MAX || undefined}
                              aria-describedby={
                                rowError || value.length > REMARK_MAX ? `remark-error-${row.student}` : undefined
                              }
                              placeholder={
                                !row.has_summary
                                  ? "Results not calculated yet"
                                  : row.is_published
                                    ? "Locked: results are published"
                                    : "Write a short class teacher's remark…"
                              }
                              onChange={(e) => setDrafts((current) => ({ ...current, [row.student]: e.target.value }))}
                            />
                            {rowError || value.length > REMARK_MAX ? (
                              <p id={`remark-error-${row.student}`} className="text-xs text-danger-ink">
                                {rowError ? `${rowError} ` : ""}
                                {value.length > REMARK_MAX ? `Keep it under ${REMARK_MAX.toLocaleString()} characters.` : ""}
                              </p>
                            ) : null}
                          </CardBody>
                        </Card>
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
          {visible.length === 0 ? (
            <p className="text-sm text-ink/70">{onlyMissing ? "Every remark is written." : "No student matches."}</p>
          ) : null}

          <div className="sticky bottom-0 z-20 flex flex-wrap items-center gap-3 border-t border-ink/15 bg-paper py-3">
            <Button disabled={save.isPending || changed.length === 0 || tooLong} onClick={() => save.mutate()}>
              {save.isPending
                ? "Saving…"
                : changed.length
                  ? `Save ${changed.length} ${changed.length === 1 ? "remark" : "remarks"}`
                  : "Save remarks"}
            </Button>
            {error ? (
              <p role="alert" className="text-sm text-danger-ink">
                {error}
              </p>
            ) : (
              <p className="text-sm text-ink/70">Only changed remarks are sent.</p>
            )}
          </div>
        </>
      ) : null}
      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
