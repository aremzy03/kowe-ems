"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Toast } from "@/components/ui/client";
import {
  academicsApi,
  type ClassTeacherAssignment,
  type Term,
} from "@/lib/api/academics";
import {
  attendanceApi,
  type AttendanceStatus,
  type BulkAttendanceUpsertBody,
  type ClassRegister,
  type RegisterStudent,
} from "@/lib/api/attendance";
import { formatApiError, partialBulkFailureMessage } from "@/lib/api/errors";
import { cn } from "@/lib/cn";
import { confirmDiscard, useUnsavedChanges } from "@/lib/unsaved-changes";
import { useMediaQuery } from "@/lib/use-media-query";

const STATUS_OPTIONS: { value: AttendanceStatus; label: string }[] = [
  { value: "present", label: "Present" },
  { value: "absent", label: "Absent" },
  { value: "late", label: "Late" },
  { value: "excused", label: "Excused" },
];

type RowMark = { status: AttendanceStatus | ""; remarks: string };

/** Fill for the chosen status; the same washes the month view uses. */
const STATUS_CHOSEN: Record<AttendanceStatus, string> = {
  present: "bg-wash-success",
  absent: "bg-wash-danger",
  late: "bg-wash-warning",
  excused: "bg-wash-info",
};

/**
 * One tap per student instead of a dropdown (audit P1). Native radios, so
 * arrow keys move between statuses and screen readers hear a radio group.
 */
function StatusChoice({
  student,
  value,
  onChange,
}: {
  student: RegisterStudent;
  value: AttendanceStatus | "";
  onChange: (status: AttendanceStatus) => void;
}) {
  return (
    <fieldset className="min-w-0">
      <legend className="sr-only">{student.name}</legend>
      <div className="grid grid-cols-4 gap-1.5">
        {STATUS_OPTIONS.map((option) => {
          const chosen = value === option.value;
          return (
            <label
              key={option.value}
              className={cn(
                "flex min-h-11 cursor-pointer select-none items-center justify-center rounded-[var(--radius-nb-sm)] px-1.5 text-sm sm:min-h-9",
                "has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent-1-ink",
                chosen
                  ? cn("border-2 border-ink font-semibold", STATUS_CHOSEN[option.value])
                  : "border-[1.5px] border-rule bg-paper-field text-ink/80 hover:border-ink",
              )}
            >
              <input
                type="radio"
                className="sr-only"
                name={`status-${student.id}`}
                value={option.value}
                checked={chosen}
                onChange={() => onChange(option.value)}
              />
              {option.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

function sameMark(a: RowMark | undefined, b: RowMark | undefined): boolean {
  return (a?.status ?? "") === (b?.status ?? "") && (a?.remarks ?? "").trim() === (b?.remarks ?? "").trim();
}

/** Sticky first column so names stay put while the row scrolls (item 11h). */
const STICKY = "sticky left-0 z-10 bg-paper-card";

const STATUS_LETTER: Record<string, { letter: string; className: string }> = {
  present: { letter: "P", className: "text-ink/70" },
  absent: { letter: "A", className: "bg-wash-danger font-semibold text-danger-ink" },
  late: { letter: "L", className: "bg-wash-warning font-semibold" },
  excused: { letter: "E", className: "bg-wash-info" },
};

function prettyDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** Months (YYYY-MM) from the term start up to the last open day. */
function termMonths(start: string, end: string): string[] {
  const out: string[] = [];
  let [y, m] = start.slice(0, 7).split("-").map(Number);
  const last = end.slice(0, 7);
  for (let i = 0; i < 24; i += 1) {
    const key = `${y}-${String(m).padStart(2, "0")}`;
    out.push(key);
    if (key >= last) break;
    m += 1;
    if (m > 12) {
      m = 1;
      y += 1;
    }
  }
  return out;
}

function monthLabel(key: string): string {
  return new Date(`${key}-01T12:00:00`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}

/**
 * One month of the register at a glance: who is often absent or late
 * (item 11i). Read-only; the daily register is where marks are saved.
 */
function MonthHistory({ assignment, term, lastDay }: { assignment: ClassTeacherAssignment; term: Term; lastDay: string }) {
  const months = useMemo(
    () => (term.start_date ? termMonths(term.start_date, lastDay) : []),
    [term.start_date, lastDay],
  );
  const [month, setMonth] = useState(months[months.length - 1] ?? "");
  const register = useQuery({
    queryKey: ["attendance", "register", assignment.class_level, assignment.arm, assignment.term, "month", month],
    queryFn: () =>
      attendanceApi.register({
        class_level: assignment.class_level,
        arm: assignment.arm,
        term: assignment.term,
        month,
      }),
    enabled: Boolean(month),
  });
  const dates = (register.data?.dates ?? []).filter((d) => d <= lastDay);
  const grid = register.data?.grid ?? [];
  const rows = grid.map((row) => {
    const byDate = new Map(row.cells.map((c) => [c.date, c]));
    let absent = 0;
    let late = 0;
    let marked = 0;
    for (const d of dates) {
      const status = byDate.get(d)?.status;
      if (status) marked += 1;
      if (status === "absent") absent += 1;
      if (status === "late") late += 1;
    }
    return { row, byDate, absent, late, marked };
  });
  const flagged = rows.filter((r) => r.absent >= 3 || r.late >= 3).length;
  const remarks = rows.flatMap(({ row, byDate }) =>
    dates.flatMap((d) => {
      const cell = byDate.get(d);
      return cell?.remarks ? [{ student: row.student.name, date: d, status: cell.status ?? "not marked", remarks: cell.remarks }] : [];
    }),
  );

  return (
    <Card>
      <CardBody className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="max-w-xs">
            <Label htmlFor="attendance-month">Month</Label>
            <Select id="attendance-month" value={month} onChange={(e) => setMonth(e.target.value)}>
              {months.map((m) => (
                <option key={m} value={m}>
                  {monthLabel(m)}
                </option>
              ))}
            </Select>
          </div>
          <p className="text-sm text-ink/70">
            {flagged > 0
              ? `${flagged} ${flagged === 1 ? "student was" : "students were"} absent or late 3+ times this month.`
              : "No student was absent or late 3 or more times this month."}
          </p>
        </div>
      </CardBody>
      {register.isLoading ? (
        <CardBody>
          <p className="text-sm text-ink/70">Loading…</p>
        </CardBody>
      ) : register.isError ? (
        <CardBody>
          <p role="alert" className="text-sm text-danger-ink">
            {formatApiError(register.error, "Could not load this month.")}
          </p>
        </CardBody>
      ) : dates.length === 0 ? (
        <CardBody>
          <p className="text-sm text-ink/70">No school days in this month yet.</p>
        </CardBody>
      ) : (
        <CardBody className="p-0">
          <Table bare>
            <THead>
              <TR>
                <TH className={`${STICKY} bg-kraft`}>Student</TH>
                <TH className="text-right">Absent</TH>
                <TH className="text-right">Late</TH>
                {dates.map((d) => (
                  <TH key={d} className="px-1 text-center text-xs font-normal" title={prettyDate(d)}>
                    {Number(d.slice(8))}
                  </TH>
                ))}
              </TR>
            </THead>
            <TBody>
              {rows.map(({ row, byDate, absent, late }) => (
                <TR key={row.student.id}>
                  <TD className={`${STICKY} min-w-40 whitespace-nowrap`}>
                    {row.student.name}
                    {absent >= 3 || late >= 3 ? (
                      <span className="ml-2 text-xs font-semibold text-accent-2-ink">Check in</span>
                    ) : null}
                  </TD>
                  <TD className={`text-right ${absent >= 3 ? "font-semibold text-danger-ink" : ""}`}>{absent}</TD>
                  <TD className={`text-right ${late >= 3 ? "font-semibold" : ""}`}>{late}</TD>
                  {dates.map((d) => {
                    const cell = byDate.get(d);
                    const look = cell?.status ? STATUS_LETTER[cell.status] : undefined;
                    return (
                      <TD
                        key={d}
                        className={cn(
                          "px-1 text-center font-mono text-xs",
                          look?.className ?? "text-ink/30",
                          cell?.remarks && "underline decoration-dotted underline-offset-2",
                        )}
                        title={`${prettyDate(d)}: ${cell?.status ?? "not marked"}${cell?.remarks ? ` (${cell.remarks})` : ""}`}
                      >
                        {look?.letter ?? "·"}
                      </TD>
                    );
                  })}
                </TR>
              ))}
            </TBody>
          </Table>
          <p className="px-4 py-3 text-xs text-ink/70">
            P present · A absent · L late · E excused · dot not marked. Weekends and closed days are left out.
            {remarks.length > 0 ? " A dotted underline marks a day with a remark; they are listed below." : ""}
          </p>
          {remarks.length > 0 ? (
            <div className="border-t border-rule px-4 py-3">
              <h3 className="mb-1.5 text-sm font-semibold">Remarks this month</h3>
              <ul className="space-y-1 text-sm">
                {remarks.map((r) => (
                  <li key={`${r.student}:${r.date}`}>
                    <span className="font-medium">{r.student}</span>
                    <span className="text-ink/70">
                      {" "}
                      · {prettyDate(r.date)} · {r.status}
                    </span>
                    : {r.remarks}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardBody>
      )}
    </Card>
  );
}

function todayIso(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function classLabel(assignment: ClassTeacherAssignment): string {
  const level = assignment.class_level_name || assignment.class_level;
  const arm = assignment.arm_name || "";
  const term = assignment.term_name || assignment.term;
  return [[level, arm].filter(Boolean).join(" "), term].join(" · ");
}

function isStatus(value: string | null | undefined): value is AttendanceStatus {
  return STATUS_OPTIONS.some((option) => option.value === value);
}

function isWeekend(isoDate: string): boolean {
  const day = new Date(`${isoDate}T00:00:00`).getDay();
  return day === 0 || day === 6;
}

function studentsFromRegister(register: ClassRegister | undefined): RegisterStudent[] {
  if (!register) return [];
  if (register.students && register.students.length > 0) return register.students;
  return (register.grid ?? []).map((row) => row.student);
}

function existingMark(
  register: ClassRegister | undefined,
  studentId: string,
  date: string,
): RowMark {
  const row = register?.grid?.find((item) => item.student.id === studentId);
  const cell = row?.cells.find((item) => item.date === date);
  return {
    status: isStatus(cell?.status) ? cell.status : "",
    remarks: cell?.remarks ?? "",
  };
}

function RegisterGrid({
  assignment,
  date,
}: {
  assignment: ClassTeacherAssignment;
  date: string;
}) {
  const qc = useQueryClient();
  const phone = useMediaQuery("(max-width: 639px)");
  const register = useQuery({
    queryKey: [
      "attendance",
      "register",
      assignment.class_level,
      assignment.arm,
      assignment.term,
      date,
    ],
    queryFn: () =>
      attendanceApi.register({
        class_level: assignment.class_level,
        arm: assignment.arm,
        term: assignment.term,
        date_from: date,
        date_to: date,
      }),
    enabled: Boolean(date),
  });

  const students = studentsFromRegister(register.data);
  const [marks, setMarks] = useState<Record<string, RowMark>>({});
  // What the server holds, to tell unsaved marks apart.
  const [saved, setSaved] = useState<Record<string, RowMark>>({});
  const [error, setError] = useState<string | null>(null);
  const [toastOpen, setToastOpen] = useState(false);
  const seeded = useRef(false);

  useEffect(() => {
    if (seeded.current || !register.isSuccess) return;
    const next: Record<string, RowMark> = {};
    for (const student of studentsFromRegister(register.data)) {
      next[student.id] = existingMark(register.data, student.id, date);
    }
    setMarks(next);
    setSaved(next);
    seeded.current = true;
  }, [register.isSuccess, register.data, date]);

  const markedCount = useMemo(
    () => students.filter((student) => marks[student.id]?.status).length,
    [students, marks],
  );

  // Only marked rows are sent, so a row with no status loses nothing.
  const dirty = students.some((student) => {
    const mark = marks[student.id];
    return Boolean(mark?.status) && !sameMark(mark, saved[student.id]);
  });
  useUnsavedChanges(dirty, "register marks");

  const save = useMutation({
    mutationFn: (body: BulkAttendanceUpsertBody) => attendanceApi.bulkUpsert(body),
    onSuccess: (data, body) => {
      void qc.invalidateQueries({ queryKey: ["attendance", "register"] });
      const partial = partialBulkFailureMessage(data);
      if (partial) {
        setError(partial);
        return;
      }
      setSaved((current) => {
        const next = { ...current };
        for (const e of body.entries) next[e.student_id] = { status: e.status, remarks: e.remarks ?? "" };
        return next;
      });
      setError(null);
      setToastOpen(true);
    },
    onError: (err) => {
      setError(formatApiError(err, "Save failed"));
    },
  });

  function markUnmarkedPresent() {
    setMarks((current) => {
      const next = { ...current };
      for (const student of students) {
        if (next[student.id]?.status) continue;
        next[student.id] = {
          status: "present",
          remarks: next[student.id]?.remarks ?? "",
        };
      }
      return next;
    });
  }

  function setStatus(studentId: string, status: AttendanceStatus) {
    setMarks((current) => ({
      ...current,
      [studentId]: { status, remarks: current[studentId]?.remarks ?? "" },
    }));
  }

  function setRemarks(studentId: string, remarks: string) {
    setMarks((current) => ({
      ...current,
      [studentId]: { status: current[studentId]?.status ?? "", remarks },
    }));
  }

  function submit() {
    const entries = students.flatMap((student) => {
      const mark = marks[student.id];
      if (!mark?.status) return [];
      return [
        {
          student_id: student.id,
          status: mark.status,
          remarks: mark.remarks.trim(),
        },
      ];
    });
    if (!entries.length) {
      setError("Choose a status for at least one student.");
      return;
    }
    setError(null);
    save.mutate({
      class_level_id: assignment.class_level,
      arm_id: assignment.arm,
      term_id: assignment.term,
      date,
      entries,
    });
  }

  const closedDay = register.data?.closed_days?.find((d) => d.date === date);
  const ready = register.isSuccess && students.length > 0 && !closedDay;

  return (
    <>
      <Card>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (save.isPending || !ready) return;
            submit();
          }}
        >
          {register.isLoading ? (
            <CardBody>
              <p className="text-sm text-ink/70">Loading register…</p>
            </CardBody>
          ) : register.isError ? (
            <CardBody>
              <p className="text-sm text-danger-ink" role="alert">
                {formatApiError(register.error, "Could not load the register.")}
              </p>
            </CardBody>
          ) : closedDay ? (
            <CardBody>
              <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 text-sm font-medium">
                School is closed on this day ({closedDay.title}). Attendance
                isn&apos;t taken on closed days. Choose another date.
              </p>
            </CardBody>
          ) : students.length === 0 ? (
            <CardBody>
              <p className="text-sm text-ink/80">
                No students are enrolled in this class for the term.
              </p>
            </CardBody>
          ) : (
            <CardBody className="space-y-3 p-0">
              {isWeekend(date) ? (
                <p className="px-5 pt-4 text-sm text-ink/70">
                  Weekend dates are not on the weekday grid. Marks you save
                  here are still stored.
                </p>
              ) : null}
              {phone ? (
                <ul className="divide-y divide-rule">
                  {students.map((student) => {
                    const mark = marks[student.id] ?? { status: "", remarks: "" };
                    return (
                      <li key={student.id} className="space-y-2 px-4 py-3">
                        <p className="flex flex-wrap items-baseline justify-between gap-x-3">
                          <span className="font-medium">{student.name}</span>
                          {student.admission_number ? (
                            <span className="font-mono text-xs text-ink/70">{student.admission_number}</span>
                          ) : null}
                        </p>
                        <StatusChoice student={student} value={mark.status} onChange={(status) => setStatus(student.id, status)} />
                        <Input
                          aria-label={`${student.name} remarks`}
                          value={mark.remarks}
                          placeholder="Remark (optional)"
                          onChange={(event) => setRemarks(student.id, event.target.value)}
                          className="py-1.5 text-sm"
                        />
                      </li>
                    );
                  })}
                </ul>
              ) : (
              <Table bare>
                <THead>
                  <TR>
                    <TH className={`${STICKY} bg-kraft`}>Student</TH>
                    <TH>Status</TH>
                    <TH>Remarks</TH>
                  </TR>
                </THead>
                <TBody>
                  {students.map((student) => {
                    const mark = marks[student.id] ?? { status: "", remarks: "" };
                    return (
                      <TR key={student.id}>
                        <TD className={`${STICKY} min-w-40`}>
                          <span className="block">{student.name}</span>
                          {student.admission_number ? (
                            <span className="block font-mono text-xs text-ink/70">{student.admission_number}</span>
                          ) : null}
                        </TD>
                        <TD className="min-w-80">
                          <StatusChoice student={student} value={mark.status} onChange={(status) => setStatus(student.id, status)} />
                        </TD>
                        <TD className="min-w-40">
                          <Input
                            aria-label={`${student.name} remarks`}
                            value={mark.remarks}
                            placeholder="Optional"
                            onChange={(event) => setRemarks(student.id, event.target.value)}
                            className="py-1.5 text-sm"
                          />
                        </TD>
                      </TR>
                    );
                  })}
                </TBody>
              </Table>
              )}
            </CardBody>
          )}
          <div className="sticky bottom-0 z-20 flex flex-wrap items-center gap-3 border-t border-ink/15 bg-paper-card px-5 py-4">
            <Button type="submit" disabled={save.isPending || !ready || markedCount === 0}>
              {save.isPending ? "Saving…" : "Save register"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={save.isPending || !ready}
              onClick={markUnmarkedPresent}
            >
              Mark unmarked present
            </Button>
            <p className="text-sm text-ink/70">
              {markedCount} of {students.length} marked. Unmarked students are left as they are.
            </p>
          </div>
          {error ? (
            <p className="px-5 pb-4 text-sm text-danger-ink" role="alert">
              {error}
            </p>
          ) : null}
        </form>
      </Card>
      <Toast
        open={toastOpen}
        onClose={() => setToastOpen(false)}
        message="Attendance saved."
      />
    </>
  );
}

export default function TeacherAttendancePage() {
  const classes = useQuery({
    queryKey: ["academics", "my-classes"],
    queryFn: () => academicsApi.myClasses(),
  });
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  // Newest term first, so the current form class is the default.
  const list = useMemo(() => [...(classes.data ?? [])].reverse(), [classes.data]);
  const [classId, setClassId] = useState("");
  const [picked, setPicked] = useState("");
  const [view, setView] = useState<"day" | "month">("day");
  const selected = list.find((item) => item.id === classId) ?? list[0];
  const term = terms.data?.find((t) => t.id === selected?.term);

  // The register can be taken from the first day of term up to today, and
  // not after the term ends (item 11d; the API refuses future dates too).
  const today = todayIso();
  const minDate = term?.start_date ?? "";
  const maxDate = term?.end_date && term.end_date < today ? term.end_date : today;
  const notStarted = Boolean(minDate && minDate > today);
  const clamp = (value: string) => {
    if (!value) return value;
    if (minDate && value < minDate) return minDate;
    if (maxDate && value > maxDate) return maxDate;
    return value;
  };
  const date = clamp(picked || today);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Attendance register"
        description="Daily register for a class you are form teacher of."
      />
      {classes.isLoading ? (
        <p className="text-sm text-ink/70">Loading your classes…</p>
      ) : null}
      {classes.isError ? (
        <p className="text-sm text-danger-ink" role="alert">
          {formatApiError(classes.error, "Could not load classes.")}
        </p>
      ) : null}
      {!classes.isLoading && !classes.isError && list.length === 0 ? (
        <EmptyState
          headline="No form class assigned"
          body="When an admin assigns you as form teacher, the daily register shows up here."
        />
      ) : null}
      {selected ? (
        <>
          <Card>
            <CardBody className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="attendance-class">Class</Label>
                <Select
                  id="attendance-class"
                  value={selected.id}
                  onChange={(event) => {
                    const next = event.target.value;
                    confirmDiscard(() => {
                      setClassId(next);
                      setPicked("");
                    });
                  }}
                >
                  {list.map((item) => (
                    <option key={item.id} value={item.id}>
                      {classLabel(item)}
                    </option>
                  ))}
                </Select>
              </div>
              {view === "day" && !notStarted ? (
                <div>
                  <Label htmlFor="attendance-date">Date</Label>
                  <Input
                    id="attendance-date"
                    type="date"
                    value={date}
                    min={minDate || undefined}
                    max={maxDate}
                    onChange={(event) => {
                      const next = clamp(event.target.value);
                      confirmDiscard(() => setPicked(next));
                    }}
                  />
                </div>
              ) : null}
            </CardBody>
          </Card>

          <div className="flex gap-2" role="group" aria-label="Register view">
            <Button
              size="sm"
              variant={view === "day" ? "primary" : "secondary"}
              aria-pressed={view === "day"}
              onClick={() => confirmDiscard(() => setView("day"))}
            >
              Daily register
            </Button>
            <Button
              size="sm"
              variant={view === "month" ? "primary" : "secondary"}
              aria-pressed={view === "month"}
              onClick={() => confirmDiscard(() => setView("month"))}
              disabled={notStarted || !term}
            >
              Month view
            </Button>
          </div>

          {notStarted ? (
            <EmptyState
              headline="Term hasn't started"
              body={`${selected.term_name ?? "This term"} starts on ${prettyDate(minDate)}. The register opens then.`}
            />
          ) : view === "month" && term ? (
            <MonthHistory key={selected.id} assignment={selected} term={term} lastDay={maxDate} />
          ) : date ? (
            <RegisterGrid
              key={`${selected.id}:${date}`}
              assignment={selected}
              date={date}
            />
          ) : (
            <p className="text-sm text-ink/70">Choose a date.</p>
          )}
        </>
      ) : null}
    </div>
  );
}
