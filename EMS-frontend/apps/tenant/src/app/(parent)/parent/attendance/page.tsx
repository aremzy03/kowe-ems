"use client";

import { useQuery } from "@tanstack/react-query";
import { AttendanceStatusBadge } from "@/components/attendance/AttendanceStatusBadge";
import {
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  KpiCard,
  PageHeader,
  PencilAside,
  PencilBars,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  weekdayAttendanceRates,
} from "@/components/ui";
import { attendanceApi } from "@/lib/api/attendance";
import { formatDay } from "@/lib/format-date";
import { useParentChildren } from "@/lib/parent/children";
import { ChildTermPicker, useChildTerm } from "@/lib/parent/use-child-term";

type AttendanceSummary = {
  days_present?: number;
  days_absent?: number;
  days_late?: number;
  days_excused?: number;
  days_marked?: number;
  days_attended?: number;
  total_school_days?: number | null;
  attendance_percentage?: string | null;
  available?: boolean;
  message?: string;
};

type DailyRow = {
  id?: string;
  date?: string;
  status?: string;
  remarks?: string;
  class_level_name?: string;
  arm_name?: string;
};

type DailyPayload = {
  count?: number;
  results?: DailyRow[];
};

export default function ParentAttendancePage() {
  const { selected } = useParentChildren();
  const { termId, terms, setTermId } = useChildTerm();
  const summary = useQuery({
    queryKey: ["attendance", "summary", selected?.id, termId],
    queryFn: () => attendanceApi.studentSummary(selected!.id, termId!),
    enabled: Boolean(selected?.id && termId),
  });
  const daily = useQuery({
    queryKey: ["attendance", "parent-daily", selected?.id, termId],
    queryFn: () => attendanceApi.parentDaily(selected!.id, termId!),
    enabled: Boolean(selected?.id && termId),
  });

  if (!selected) {
    return (
      <EmptyState
        headline="Select a child"
        body="Link a student, then view attendance here."
      />
    );
  }

  if (!termId) {
    return (
      <div className="mx-auto w-full max-w-5xl space-y-4">
        <PageHeader
          title="Attendance"
          description={`${selected.name} · term summary and daily log`}
        />
        <EmptyState
          headline="Not in a class yet"
          body="Attendance shows once the school places your child in a class for a term."
        />
      </div>
    );
  }

  const summaryData = summary.data as AttendanceSummary | undefined;
  const dailyData = daily.data as DailyPayload | undefined;
  const days = dailyData?.results ?? [];
  const weekdayRates = weekdayAttendanceRates(days);
  const absentDays = summaryData?.days_absent ?? 0;
  const absentNote =
    summaryData && summaryData.available !== false && absentDays > 0
      ? absentDays === 1
        ? "1 day absent this term."
        : `${absentDays} days absent this term.`
      : null;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-4">
      <PageHeader
        title="Attendance"
        description={`${selected.name} · term summary and daily log`}
      />
      <ChildTermPicker terms={terms} value={termId} onChange={setTermId} />

      {absentNote ? <PencilAside>{absentNote}</PencilAside> : null}

      {summary.isLoading ? (
        <p className="text-sm text-ink/70">Loading summary…</p>
      ) : summary.error ? (
        <p className="text-sm text-danger-ink">
          {summary.error instanceof Error
            ? summary.error.message
            : "Failed to load summary"}
        </p>
      ) : summaryData && summaryData.available === false ? (
        <EmptyState
          headline="No attendance yet"
          body={
            summaryData.message ||
            "No attendance marks recorded for this student this term."
          }
        />
      ) : summaryData ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <KpiCard
            label="Present"
            value={String(summaryData.days_present ?? 0)}
            tone="green"
          />
          <KpiCard
            label="Absent"
            value={String(summaryData.days_absent ?? 0)}
          />
          <KpiCard label="Late" value={String(summaryData.days_late ?? 0)} />
          <KpiCard
            label="Excused"
            value={String(summaryData.days_excused ?? 0)}
          />
          <KpiCard
            className="col-span-2 lg:col-span-1"
            label="Rate"
            value={
              summaryData.attendance_percentage != null
                ? `${summaryData.attendance_percentage}%`
                : "—"
            }
            rate={
              summaryData.attendance_percentage != null
                ? Number(String(summaryData.attendance_percentage).replace("%", ""))
                : undefined
            }
            rateTone="green"
            delta={`In school ${
              summaryData.days_attended ??
              (summaryData.days_present ?? 0) + (summaryData.days_late ?? 0)
            } of ${summaryData.days_marked ?? 0} days recorded`}
          />
        </div>
      ) : null}

      {weekdayRates ? (
        <Card>
          <CardHeader>
            <CardTitle>Weekday roll</CardTitle>
          </CardHeader>
          <CardBody>
            <PencilBars points={weekdayRates} />
          </CardBody>
        </Card>
      ) : null}

      <section className="space-y-3">
        <h2
          className="text-lg font-bold tracking-tight"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Daily log
        </h2>
        {daily.isLoading ? (
          <p className="text-sm text-ink/70">Loading daily marks…</p>
        ) : daily.error ? (
          <p className="text-sm text-danger-ink">
            {daily.error instanceof Error
              ? daily.error.message
              : "Failed to load daily attendance"}
          </p>
        ) : (
          <Card ledger>
            <CardBody className="p-0">
              <Table className="border-0 shadow-none">
                <THead>
                  <TR>
                    <TH>Date</TH>
                    <TH>Status</TH>
                    <TH>Class</TH>
                    <TH>Remarks</TH>
                  </TR>
                </THead>
                <TBody>
                  {days.length === 0 ? (
                    <TR>
                      <TD colSpan={4} className="text-sm text-ink/70">
                        No daily attendance rows for this term.
                      </TD>
                    </TR>
                  ) : (
                    days.map((row, i) => (
                      <TR key={row.id ?? `${row.date}-${i}`}>
                        <TD className="whitespace-nowrap">
                          {formatDay(row.date)}
                        </TD>
                        <TD>
                          <AttendanceStatusBadge status={row.status} />
                        </TD>
                        <TD>
                          {[row.class_level_name, row.arm_name]
                            .filter(Boolean)
                            .join(" ") || "—"}
                        </TD>
                        <TD className="text-sm text-ink/70">
                          {row.remarks || "—"}
                        </TD>
                      </TR>
                    ))
                  )}
                </TBody>
              </Table>
            </CardBody>
          </Card>
        )}
      </section>
    </div>
  );
}
