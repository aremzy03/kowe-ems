import { apiFetch } from "@/lib/api/client";
import { fetchPage } from "@/lib/api/paginate";

type Person = { id: string; name: string };
type Named = { id: string; name: string };
type TermRef = { id: string; name: string; session_name: string };

/** Rates and averages are 2-decimal strings, or null when nothing is marked or computed. */
type Figures = {
  students: number;
  attendance_rate: string | null;
  average: string | null;
};

export type ResultsStatus = "not_computed" | "computed" | "part_published" | "published";

export type ClassListRow = Figures & {
  id: string;
  name: string;
  arms: Named[];
  /** Names of arms with students but no form teacher this term. */
  arms_without_form_teacher: string[];
  subject_count: number;
  subjects_without_teacher: number;
};

export type ClassArm = Figures & {
  id: string;
  name: string;
  form_teacher: Person | null;
  days_marked: number;
  last_marked_date: string | null;
  register_status: string;
  results_status: ResultsStatus;
  computed_count: number;
  published_count: number;
};

export type ClassSubject = {
  id: string;
  name: string;
  code: string;
  /** False for a subject taught or scored here without being on the class's list. */
  on_class_list: boolean;
  teachers: { arm: string; arm_name: string; teacher: Person | null; missing: boolean }[];
  average: string | null;
  lowest: string | null;
  highest: string | null;
  assessed_count: number;
};

export type ClassOverview = {
  id: string;
  name: string;
  term: TermRef;
  /** Every arm, whatever the filter. */
  arm_choices: Named[];
  school_days_so_far: number;
  totals: Figures & { subject_count: number; subjects_without_teacher: number };
  arms: ClassArm[];
  subjects: ClassSubject[];
};

export type ClassStudent = {
  id: string;
  name: string;
  admission_number: string;
  arm_name: string;
  attendance_rate: string | null;
  average: string | null;
  position: number | null;
};

const BASE = "/api/academics/class-levels";

export const classesApi = {
  list: (term: string) =>
    apiFetch<{ term: TermRef; classes: ClassListRow[] }>(
      `${BASE}/overview/?term=${encodeURIComponent(term)}`,
      { auth: true },
    ),
  overview: (id: string, scope: { term: string; arm?: string }) => {
    const qs = new URLSearchParams({ term: scope.term });
    if (scope.arm) qs.set("arm", scope.arm);
    return apiFetch<ClassOverview>(`${BASE}/${encodeURIComponent(id)}/overview/?${qs}`, { auth: true });
  },
  students: (id: string, params: { term: string; arm?: string; search?: string; page: number }) =>
    fetchPage<ClassStudent>(`${BASE}/${encodeURIComponent(id)}/students/`, params),
};

/** The class page, on the same term and arm when they're known. */
export function classHref(id: string, scope: { term?: string; arm?: string } = {}): string {
  const qs = new URLSearchParams();
  if (scope.term) qs.set("term", scope.term);
  if (scope.arm) qs.set("arm", scope.arm);
  const query = qs.toString();
  return `/admin/classes/${id}${query ? `?${query}` : ""}`;
}
