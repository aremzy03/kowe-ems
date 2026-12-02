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

export const assessmentApi = {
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
