import { apiFetch } from "@/lib/api/client";
import type { Paginated } from "@/lib/api/academics";

function unwrapList<T>(data: Paginated<T> | T[]): T[] {
  return Array.isArray(data) ? data : (data.results ?? []);
}

export type AssessmentComponent = {
  id: string;
  name: string;
  weight_percentage: string | number;
  max_score?: string | number;
  subject?: string;
  subject_name?: string;
  subject_code?: string;
  class_level?: string;
  class_level_name?: string;
  term?: string;
  term_name?: string;
  created_at?: string;
};

export type SchemeComponentInput = {
  name: string;
  weight_percentage: string | number;
  max_score: string | number;
};

export type SetSchemePayload = {
  subject: string;
  class_level: string;
  term: string;
  components: SchemeComponentInput[];
};

export type SetSchemeResult = {
  count: number;
  results: AssessmentComponent[];
};

export type CloneSchemePayload = {
  source_subject: string;
  source_class_level: string;
  source_term: string;
  target_subject: string;
  target_class_level: string;
  target_term: string;
  overwrite?: boolean;
};

export type CloneSchemeResult = {
  detail: string;
  count: number;
  results: AssessmentComponent[];
};

export type ComponentWrite = {
  subject?: string;
  class_level?: string;
  term?: string;
  name?: string;
  weight_percentage?: string | number;
  max_score?: string | number;
};

export type ComponentListParams = {
  subject?: string;
  class_level?: string;
  term?: string;
};

export type RemarkRosterRow = {
  student: string;
  student_name: string;
  admission_number: string;
  class_level: string;
  arm: string;
  class_name: string;
  /** False until an admin recomputes the class results. */
  has_summary: boolean;
  is_published: boolean;
  teacher_remark: string;
  admin_remark: string;
  can_edit: boolean;
};

export type AssignmentProgress = {
  assignment: string;
  subject: string;
  subject_name: string;
  class_level: string;
  arm: string;
  class_name: string;
  student_count: number;
  components: { id: string; name: string; scored: number }[];
  students_complete: number;
  is_complete: boolean;
  is_published: boolean;
  ready_at: string | null;
  ready_by_name: string | null;
};

export type FormClassProgress = {
  class_level: string;
  arm: string;
  class_name: string;
  student_count: number;
  register_today: "taken" | "partial" | "not_taken" | "no_school";
  register_marked_today: number;
  results_calculated: number;
  remarks_written: number;
  remarks_to_write: number;
  is_published: boolean;
};

export type TeacherProgress = {
  term: string | null;
  term_name: string | null;
  today?: string;
  assignments: AssignmentProgress[];
  form_classes: FormClassProgress[];
};

export type BulkRemarksResult = {
  count: number;
  succeeded: number;
  failed: number;
  results: { student: string; success: boolean; error?: string; teacher_remark?: string }[];
};

export type MarksReadyScope = {
  subject: string;
  class_level: string;
  arm: string;
  term: string;
};

export type GradeBandRow = { grade: string; min_score: string; range: string; remark: string };

export const assessmentApi = {
  /** School grading scale (item 12b); default A1–F9 when none saved. */
  gradingScale: () =>
    apiFetch<{ is_default: boolean; bands: GradeBandRow[] }>("/api/assessment/grading-scale/", { auth: true }),
  saveGradingScale: (bands: { grade: string; min_score: string; remark: string }[]) =>
    apiFetch<{ is_default: boolean; bands: GradeBandRow[] }>("/api/assessment/grading-scale/", {
      method: "PUT",
      body: { bands },
      auth: true,
    }),
  /** Teacher Home: scores entered, register today, remarks left (item 11f). */
  myProgress: (term?: string) =>
    apiFetch<TeacherProgress>(
      term ? `/api/assessment/my-progress/?term=${encodeURIComponent(term)}` : "/api/assessment/my-progress/",
      { auth: true },
    ),
  /** Save many class-teacher remarks; rows fail on their own (item 11g). */
  bulkRemarks: (body: { term: string; rows: { student: string; teacher_remark: string }[] }) =>
    apiFetch<BulkRemarksResult>("/api/assessment/results/remarks/bulk/", {
      method: "PATCH",
      body,
      auth: true,
    }),
  markReady: (scope: MarksReadyScope) =>
    apiFetch<{ detail: string; ready_at: string; ready_by_name: string | null }>(
      "/api/assessment/marks-ready/",
      { method: "POST", body: scope, auth: true },
    ),
  unmarkReady: (scope: MarksReadyScope) =>
    apiFetch(`/api/assessment/marks-ready/?${new URLSearchParams(scope).toString()}`, {
      method: "DELETE",
      auth: true,
    }),
  components: {
    list: async (params?: ComponentListParams) => {
      const search = new URLSearchParams();
      if (params?.subject) search.set("subject", params.subject);
      if (params?.class_level) search.set("class_level", params.class_level);
      if (params?.term) search.set("term", params.term);
      const qs = search.toString();
      const data = await apiFetch<
        Paginated<AssessmentComponent> | AssessmentComponent[]
      >(
        qs
          ? `/api/assessment/components/?${qs}`
          : "/api/assessment/components/",
        { auth: true },
      );
      return unwrapList(data);
    },
    create: (body: ComponentWrite) =>
      apiFetch<AssessmentComponent>("/api/assessment/components/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: ComponentWrite) =>
      apiFetch<AssessmentComponent>(`/api/assessment/components/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/assessment/components/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  setScheme: (body: SetSchemePayload) =>
    apiFetch<SetSchemeResult>("/api/assessment/components/set-scheme/", {
      method: "POST",
      body,
      auth: true,
    }),
  cloneScheme: (body: CloneSchemePayload) =>
    apiFetch<CloneSchemeResult>("/api/assessment/components/clone-scheme/", {
      method: "POST",
      body,
      auth: true,
    }),
  myComponents: (params: {
    subject: string;
    class_level: string;
    term: string;
  }) => {
    const q = new URLSearchParams(params).toString();
    return apiFetch<AssessmentComponent[] | Paginated<AssessmentComponent>>(
      `/api/assessment/my-components/?${q}`,
      { auth: true },
    ).then(unwrapList);
  },
  bulkUpsertScores: (body: unknown) =>
    apiFetch("/api/assessment/scores/bulk-upsert/", {
      method: "POST",
      body,
      auth: true,
    }),
  recompute: (body: unknown) =>
    apiFetch("/api/assessment/results/recompute/", {
      method: "POST",
      body,
      auth: true,
    }),
  /** 400 with `code: "missing_marks"` unless `allow_missing_marks` is true. */
  publish: (body: {
    class_level: string;
    arm: string;
    term: string;
    allow_missing_marks?: boolean;
  }) =>
    apiFetch<{
      detail: string;
      class_level: string;
      arm: string;
      term: string;
      published_count: number;
      newly_published_count: number;
      students_without_summary: number;
      published_at: string;
    }>("/api/assessment/results/publish/", {
      method: "POST",
      body,
      auth: true,
    }),
  studentResults: (student: string, term: string) =>
    apiFetch(
      `/api/assessment/results/student/?student=${encodeURIComponent(student)}&term=${encodeURIComponent(term)}`,
      { auth: true },
    ),
  /** Students whose class-teacher remark the caller may write this term. */
  remarkRoster: (term: string) =>
    apiFetch<{ results: RemarkRosterRow[] }>(
      `/api/assessment/results/remarks/?term=${encodeURIComponent(term)}`,
      { auth: true },
    ),
  remarks: (body: {
    student: string;
    term: string;
    teacher_remark?: string;
    admin_remark?: string;
  }) =>
    apiFetch("/api/assessment/results/remarks/", {
      method: "PATCH",
      body,
      auth: true,
    }),
  broadsheet: (params: {
    class_level: string;
    arm: string;
    term: string;
    subject?: string;
  }) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v) as [string, string][],
    ).toString();
    return apiFetch(`/api/assessment/broadsheet/?${q}`, { auth: true });
  },
  unpublish: (body: { class_level: string; arm: string; term: string }) =>
    apiFetch<{ unpublished_count: number }>("/api/assessment/results/unpublish/", {
      method: "POST",
      body,
      auth: true,
    }),
  /** Admin: rebuild a published class's stored report cards in the background. */
  regenerateReportCards: (body: { class_level: string; arm: string; term: string }) =>
    apiFetch<{ queued: number }>("/api/assessment/report-cards/regenerate/", {
      method: "POST",
      body,
      auth: true,
    }),
  /** Admin: per-student summary / publish state for one class arm + term. */
  classResults: (params: { class_level: string; arm: string; term: string }) =>
    apiFetch<ClassResultsStatus>(
      `/api/assessment/results/class/?${new URLSearchParams(params).toString()}`,
      { auth: true },
    ),
  reportCardPdf: async (student: string, term: string) => {
    const { TENANT_API_URL } = await import("@/lib/api/config");
    const { getAccessToken } = await import("@/lib/auth/token-store");
    const { getTenantSlug } = await import("@/lib/api/tenant");
    const slug = getTenantSlug();
    if (!slug) throw new Error("Tenant identification required");
    const token = getAccessToken();
    const res = await fetch(
      `${TENANT_API_URL}/api/assessment/report-cards/?student=${encodeURIComponent(student)}&term=${encodeURIComponent(term)}`,
      {
        credentials: "include",
        headers: {
          // DRF content negotiation only advertises JSON. A strict
          // application/pdf Accept is rejected with 406 before the PDF
          // response is built.
          Accept: "*/*",
          "X-Tenant-Slug": slug,
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      },
    );
    if (!res.ok) throw new Error(`Report card failed (${res.status})`);
    return res.blob();
  },
};


export type ClassResultsStatus = {
  class_level_name: string;
  arm_name: string;
  term_name: string;
  session_name: string;
  student_count: number;
  with_summary: number;
  published_count: number;
  /** Scores not yet entered in this class's scheme. */
  missing_marks: {
    missing_scores: number;
    students_affected: number;
    subjects: {
      subject: string;
      subject_name: string;
      missing_scores: number;
      students_missing: number;
      /** No student in the class has any score in this subject. */
      unmarked: boolean;
    }[];
    message: string;
  };
  /** Per subject: has a teacher said "marks are all in"? (item 11i) */
  subjects_ready?: {
    subject: string;
    subject_name: string;
    teachers: string[];
    is_ready: boolean;
    ready_at: string | null;
    ready_by_name: string | null;
  }[];
  rows: {
    student: string;
    student_name: string;
    admission_number: string;
    has_summary: boolean;
    overall_average: string | null;
    class_position: number | null;
    is_published: boolean;
    has_teacher_remark: boolean;
    has_admin_remark: boolean;
    computed_at: string | null;
    missing_marks: number;
  }[];
};

/** Save a Blob as a file in the browser. */
export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
