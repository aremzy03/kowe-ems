import { apiFetch } from "@/lib/api/client";

/** Timetable (item 14). */

export type PeriodKind = "lesson" | "break";

export type BellPeriodRow = {
  id?: string;
  label: string;
  start: string;
  end: string;
  kind: PeriodKind;
  /** Lessons placed in this period across all terms. */
  lessons?: number;
};

export type BellScheduleRow = {
  id: string;
  name: string;
  periods: BellPeriodRow[];
  lessons: number;
  class_levels: { id: string; name: string }[];
};

export type BellSchedules = {
  schedules: BellScheduleRow[];
  levels: { id: string; name: string; schedule: string }[];
};

export type TimetableCell = {
  weekday: number;
  period: string;
  subject: string;
  subject_name: string;
  subject_code: string;
  teacher: string | null;
  teacher_name: string;
  clash: string | null;
};

export type TimetableGrid = {
  term: { id: string; name: string; session: string };
  class: { class_level: string; arm: string; name: string };
  schedule: { id: string; name: string } | null;
  days: { n: number; name: string }[];
  periods: (BellPeriodRow & { id: string })[];
  cells: TimetableCell[];
  subjects: {
    subject: string;
    name: string;
    code: string;
    teacher: string;
    teacher_name: string;
    placed: number;
    target: number | null;
  }[];
  warnings: string[];
  editable: boolean;
};

export type TeacherLesson = {
  weekday: number;
  start: string;
  end: string;
  period_label: string;
  class_name: string;
  arm: string;
  subject_name: string;
  subject_code: string;
  clash: boolean;
};

export type TeacherWeek = {
  term: { id: string; name: string; session: string };
  teacher: { id: string; name: string };
  days: { n: number; name: string }[];
  lessons: TeacherLesson[];
  per_day: number[];
  total: number;
};

export type CopyResult = {
  created: number;
  skipped: { class_name: string; day: string; period: string; subject: string; reason: string }[];
};

const A = "/api/academics";

function qs(params: Record<string, string | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const timetableApi = {
  schedules: () => apiFetch<BellSchedules>(`${A}/bell-schedules/`, { auth: true }),
  createSchedule: (body: { name: string; periods: BellPeriodRow[] }) =>
    apiFetch<BellSchedules>(`${A}/bell-schedules/`, { method: "POST", body, auth: true }),
  saveSchedule: (id: string, body: { name: string; periods: BellPeriodRow[] }) =>
    apiFetch<BellSchedules>(`${A}/bell-schedules/${id}/`, { method: "PUT", body, auth: true }),
  deleteSchedule: (id: string) =>
    apiFetch<BellSchedules>(`${A}/bell-schedules/${id}/`, { method: "DELETE", auth: true }),
  setLevelSchedule: (class_level: string, schedule: string) =>
    apiFetch<BellSchedules>(`${A}/bell-schedules/levels/`, {
      method: "PUT",
      body: { class_level, schedule },
      auth: true,
    }),

  grid: (params: { term?: string; arm?: string; student?: string }) =>
    apiFetch<TimetableGrid>(`${A}/timetable/${qs(params)}`, { auth: true }),
  setCell: (body: { term: string; arm: string; weekday: number; period: string; subject: string | null }) =>
    apiFetch<TimetableGrid>(`${A}/timetable/cell/`, { method: "PUT", body, auth: true }),
  teacherWeek: (params: { term?: string; teacher?: string } = {}) =>
    apiFetch<TeacherWeek>(`${A}/timetable/teacher/${qs(params)}`, { auth: true }),
  teachers: (term?: string) =>
    apiFetch<{
      days: string[];
      teachers: { teacher: string; name: string; per_day: number[]; total: number; overloaded: string[] }[];
    }>(`${A}/timetable/teachers/${qs({ term })}`, { auth: true }),
  copy: (body: { source_term: string; target_term: string; arm?: string }) =>
    apiFetch<CopyResult>(`${A}/timetable/copy/`, { method: "POST", body, auth: true }),
  setTarget: (body: { class_level: string; subject: string; periods_per_week: number | null }) =>
    apiFetch<{ periods_per_week: number | null }>(`${A}/timetable/targets/`, { method: "PUT", body, auth: true }),
  pdf: async (params: { term?: string; arm?: string; teacher?: string; student?: string; all?: string }) => {
    // DRF only advertises JSON; a strict application/pdf Accept gets a 406.
    const data = await apiFetch<ArrayBuffer>(`${A}/timetable/pdf/${qs(params)}`, {
      auth: true,
      headers: { Accept: "*/*" },
    });
    return new Blob([data], { type: "application/pdf" });
  },
};

/** 1 = Monday … 5 = Friday for today, or null at the weekend. */
export function todayWeekday(): number | null {
  const d = new Date().getDay();
  return d >= 1 && d <= 5 ? d : null;
}

export function pdfName(...parts: string[]): string {
  return `timetable-${parts.map((p) => p.replace(/[^A-Za-z0-9]+/g, "-")).filter(Boolean).join("-")}.pdf`;
}
