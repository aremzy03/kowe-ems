"use client";

import Link from "next/link";
import {
  Card,
  EmptyState,
  KpiCard,
  SectionError,
  SectionLoading,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { classHref } from "@/lib/api/classes";
import { formatShortDay } from "@/lib/format-date";
import { MarkEntryStatusBadge, TermMarkStatusBadge } from "./AttendanceStatusBadge";

export type AttendanceOverviewClass = {
  class_level_id?: string;
  class_level_name?: string;
  arm_id?: string;
  arm_name?: string;
  term_id?: string;
  term_name?: string;
  session_name?: string;
  enrolled_count?: number;
  marked_count?: number;
  status?: string;
  days_with_marks?: number;
  marks_total?: number;
  last_marked_date?: string | null;
  never_marked?: boolean;
  class_teacher?: { id?: string; email?: string; name?: string } | null;
};

export type AttendanceOverviewData = {
  mode?: "date" | "term" | string;
  date?: string;
  term_id?: string;
  term_name?: string;
  session_name?: string;
  total_school_days?: number | null;
  /** Term mode: open school days from the term start to today. */
  school_days_so_far?: number | null;
  classes?: AttendanceOverviewClass[];
  summary?: {
    total_classes?: number;
    complete?: number;
    partial?: number;
    pending?: number;
    empty?: number;
    never_marked?: number;
    with_any_marks?: number;
    up_to_date?: number;
    behind?: number;
  };
  note?: string;
};

export type AttendanceOverviewProps = {
  data?: AttendanceOverviewData | null;
  isLoading?: boolean;
  error?: Error | unknown | null;
  onRetry?: () => void;
};

function classLabel(row: AttendanceOverviewClass): string {
  return [row.class_level_name, row.arm_name].filter(Boolean).join(" ") || "—";
}

/** The class's name, linked to its page on this term and arm. */
function ClassLink({ row }: { row: AttendanceOverviewClass }) {
  if (!row.class_level_id) return <>{classLabel(row)}</>;
  return (
    <Link
      href={classHref(row.class_level_id, { term: row.term_id, arm: row.arm_id })}
      className="underline underline-offset-2"
    >
      {classLabel(row)}
    </Link>
  );
}

function teacherLabel(row: AttendanceOverviewClass): string {
  return row.class_teacher?.name || row.class_teacher?.email || "—";
}

const NUM = "text-right tabular-nums";

function countPhrase(count: number, singular: string, plural: string): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

/** Pending mark-entry fact, or null when the register is clear. */
export function attendancePencilNote(
  data?: AttendanceOverviewData | null,
): string | null {
  const summary = data?.summary;
  if (!summary) return null;
  if (data?.mode === "date" && (summary.pending ?? 0) > 0) {
    return `${countPhrase(summary.pending ?? 0, "class is", "classes are")} still unmarked today.`;
  }
  if ((summary.never_marked ?? 0) > 0) {
    return `${countPhrase(summary.never_marked ?? 0, "class has", "classes have")} no attendance marks this term.`;
  }
  if ((summary.behind ?? 0) > 0) {
    return `${countPhrase(summary.behind ?? 0, "class is", "classes are")} behind on registers this term.`;
  }
  return null;
}

export function AttendanceOverview({
  data,
  isLoading,
  error,
  onRetry,
}: AttendanceOverviewProps) {
  if (isLoading) {
    return <SectionLoading label="Loading attendance…" />;
  }

  if (error) {
    return <SectionError what="attendance" error={error} onRetry={onRetry} />;
  }

  if (!data) {
    return (
      <EmptyState
        headline="No attendance overview"
        body="Create a term and enroll students to see mark-entry status."
      />
    );
  }

  const classes = data.classes ?? [];
  const summary = data.summary ?? {};
  const isDateMode = data.mode === "date";
  const soFar = data.school_days_so_far;
  const daysMarked = (row: AttendanceOverviewClass) =>
    `${row.days_with_marks ?? 0}${soFar != null ? ` of ${soFar}` : ""}`;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard
          label="Classes"
          value={String(summary.total_classes ?? classes.length)}
        />
        {isDateMode ? (
          <>
            <KpiCard label="Complete" value={String(summary.complete ?? 0)} />
            <KpiCard label="Partial" value={String(summary.partial ?? 0)} />
            <KpiCard label="Pending" value={String(summary.pending ?? 0)} />
          </>
        ) : (
          <>
            <KpiCard label="Up to date" value={String(summary.up_to_date ?? 0)} />
            <KpiCard label="Behind" value={String(summary.behind ?? 0)} />
            <KpiCard label="No marks yet" value={String(summary.never_marked ?? 0)} />
          </>
        )}
      </div>

      {/* Phone: one card per class instead of a seven-column table. */}
      <ul className="space-y-2 sm:hidden" aria-label="Attendance by class">
        {classes.length === 0 ? (
          <li className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card p-4 text-sm text-ink/70">
            No classes in this overview.
          </li>
        ) : (
          classes.map((row) => (
            <li
              key={`${row.class_level_id}-${row.arm_id}-${row.term_id}`}
              className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card p-4"
            >
              <div className="flex items-center justify-between gap-3">
                <p className="font-heading font-semibold">
                  <ClassLink row={row} />
                </p>
                {isDateMode ? (
                  <MarkEntryStatusBadge status={row.status} />
                ) : (
                  <TermMarkStatusBadge status={row.status} />
                )}
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                <div>
                  <dt className="text-ink/70">Enrolled</dt>
                  <dd className="font-mono mt-0.5 text-sm tabular-nums">
                    {row.enrolled_count ?? 0}
                  </dd>
                </div>
                {isDateMode ? (
                  <div>
                    <dt className="text-ink/70">Marked</dt>
                    <dd className="font-mono mt-0.5 text-sm tabular-nums">
                      {row.marked_count ?? 0}
                    </dd>
                  </div>
                ) : (
                  <>
                    <div>
                      <dt className="text-ink/70">Days marked</dt>
                      <dd className="font-mono mt-0.5 text-sm tabular-nums">
                        {daysMarked(row)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-ink/70">Last marked</dt>
                      <dd className="font-mono mt-0.5 text-sm">
                        {formatShortDay(row.last_marked_date)}
                      </dd>
                    </div>
                  </>
                )}
                <div className="min-w-0">
                  <dt className="text-ink/70">Form teacher</dt>
                  <dd className="mt-0.5 text-sm [overflow-wrap:anywhere]">{teacherLabel(row)}</dd>
                </div>
              </dl>
            </li>
          ))
        )}
      </ul>

      <Card ledger className="hidden overflow-hidden sm:block">
        <Table bare>
          <THead>
            <TR>
              <TH>Class</TH>
              <TH className="text-right">Enrolled</TH>
              {isDateMode ? (
                <>
                  <TH className="text-right">Marked</TH>
                  <TH>Status</TH>
                </>
              ) : (
                <>
                  <TH className="text-right">Days marked</TH>
                  <TH className="text-right">Marks</TH>
                  <TH>Last marked</TH>
                  <TH>Status</TH>
                </>
              )}
              <TH>Form teacher</TH>
            </TR>
          </THead>
          <TBody>
            {classes.length === 0 ? (
              <TR>
                <TD colSpan={isDateMode ? 5 : 7} className="text-sm text-ink/70">
                  No classes in this overview.
                </TD>
              </TR>
            ) : (
              classes.map((row) => (
                <TR key={`${row.class_level_id}-${row.arm_id}-${row.term_id}`}>
                  <TD className="font-medium"><ClassLink row={row} /></TD>
                  <TD className={`${NUM} font-mono`}>
                    {row.enrolled_count ?? 0}
                  </TD>
                  {isDateMode ? (
                    <>
                      <TD className={`${NUM} font-mono`}>
                        {row.marked_count ?? 0}
                      </TD>
                      <TD>
                        <MarkEntryStatusBadge status={row.status} />
                      </TD>
                    </>
                  ) : (
                    <>
                      <TD className={`${NUM} font-mono`}>
                        {daysMarked(row)}
                      </TD>
                      <TD className={`${NUM} font-mono`}>
                        {row.marks_total ?? 0}
                      </TD>
                      <TD className="font-mono whitespace-nowrap">
                        {formatShortDay(row.last_marked_date)}
                      </TD>
                      <TD>
                        <TermMarkStatusBadge status={row.status} />
                      </TD>
                    </>
                  )}
                  <TD className="text-sm text-ink/80" title={row.class_teacher?.email || undefined}>
                    {teacherLabel(row)}
                  </TD>
                </TR>
              ))
            )}
          </TBody>
        </Table>
      </Card>
    </div>
  );
}
