import { apiFetch } from "@/lib/api/client";
import { fetchAllPages, fetchPage } from "@/lib/api/paginate";

export type Paginated<T> = {
  count?: number;
  next?: string | null;
  previous?: string | null;
  results: T[];
};

async function listResource<T>(path: string): Promise<T[]> {
  // Follow every page: a school can have more students than one page holds.
  return fetchAllPages<T>(path);
}

export type Session = {
  id: string;
  name: string;
  start_date?: string;
  end_date?: string;
  is_active?: boolean;
};

export type Term = {
  id: string;
  name: string;
  session: string;
  session_name?: string;
  start_date?: string;
  end_date?: string;
  total_school_days?: number | null;
  school_days?: number;
  calculated_school_days?: number;
  is_active?: boolean;
};

/**
 * The current term is the first term with `is_active`.
 * Fees, Attendance, bursar home, parent term views, and the staff top bar
 * read this. The API does not enforce a single active term; Academics
 * clears the flag on the others when one is made current.
 */
export function currentTerm(
  terms: readonly Term[] | null | undefined,
): Term | undefined {
  return terms?.find((term) => term.is_active);
}

/** ``order``: where the class sits, Nursery 1 first. Lists and rollover follow it. */
export type ClassLevel = {
  id: string;
  name: string;
  order: number;
  /** Subject ids every arm of this class takes. */
  subjects: string[];
};
export type SubjectBulkResult = { created: string[]; skipped: string[]; conflicts: string[] };

export type ClassPresetGroup = "nursery" | "primary" | "jss" | "ss";
export type ClassPresetResult = { created_levels: string[]; created_arms: string[]; skipped: number };
export type Arm = { id: string; name: string; class_level: string };
export type Subject = { id: string; name: string; code?: string };
export type GuardianRelationship = "mother" | "father" | "guardian";

export type Guardian = {
  id: string;
  full_name: string;
  phone_number: string;
  /** Contact email the school holds (used for the parent invite). */
  email: string;
  relationship_to_student: GuardianRelationship;
  user: string | null;
  user_email?: string | null;
};

export type StudentGuardianLink = {
  id: string;
  student: string;
  student_name?: string;
  guardian: string;
  guardian_full_name?: string;
  guardian_phone_number?: string;
  guardian_email?: string;
  relationship_to_student?: GuardianRelationship;
  user_email?: string | null;
  is_primary_contact: boolean;
};

export type StudentGuardianLinkNested = {
  id: string;
  guardian: string;
  guardian_full_name?: string;
  guardian_phone_number?: string;
  guardian_email?: string;
  relationship_to_student?: GuardianRelationship;
  user_email?: string | null;
  is_primary_contact: boolean;
};

export type GuardianWrite = {
  full_name?: string;
  phone_number?: string;
  email?: string;
  relationship_to_student?: GuardianRelationship;
  is_primary_contact?: boolean;
};

export type ChildTerm = {
  id: string;
  name: string;
  session_name: string;
  class_name: string;
  is_active: boolean;
};

export type MyContact = {
  phone_number: string;
  notify_email: boolean;
  notify_whatsapp: boolean;
};

export type Student = {
  id: string;
  first_name?: string;
  last_name?: string;
  date_of_birth?: string;
  gender?: string;
  admission_number?: string;
  admission_date?: string;
  full_name?: string;
  linking_code?: string | null;
  guardian_links?: StudentGuardianLinkNested[];
  /** Parent list (item 12a, 12f): current class, its term and every term enrolled. */
  current_class?: string | null;
  current_term?: string | null;
  form_teacher?: string | null;
  enrolled_terms?: ChildTerm[];
  /** Current-term class and arm (list only). */
  class_level_name?: string | null;
  arm_name?: string | null;
  /** linked: a parent account sees this child; pending: guardian on file, code not redeemed; none: no guardian. */
  parent_status?: ParentStatus;
};

export type ParentStatus = "linked" | "pending" | "none";

export type StudentListParams = {
  search?: string;
  class_level?: string;
  arm?: string;
  placement?: "unplaced";
  parent?: ParentStatus;
  page?: number;
  page_size?: number;
};
export type EnrollmentStatus = "active" | "withdrawn" | "graduated";

export type EnrollmentListParams = {
  term?: string;
  class_level?: string;
  arm?: string;
  status?: EnrollmentStatus;
  search?: string;
  page?: number;
};

export type Enrollment = {
  id: string;
  student: string;
  student_name?: string;
  student_admission_number?: string;
  term: string;
  term_name?: string;
  class_level: string;
  class_level_name?: string;
  arm: string;
  arm_name?: string;
  session?: string;
  session_name?: string;
  status?: EnrollmentStatus | string;
};
export type ClassSubjectAssignment = {
  id: string;
  teacher: string;
  teacher_email?: string;
  subject: string;
  subject_name?: string;
  subject_code?: string;
  class_level: string;
  class_level_name?: string;
  arm: string;
  arm_name?: string;
  term: string;
  term_name?: string;
};
export type FormClassList = {
  term: string | null;
  term_name: string | null;
  classes: {
    class_level: string;
    arm: string;
    class_name: string;
    students: {
      id: string;
      name: string;
      admission_number: string;
      gender: string;
      guardians: {
        name: string;
        relationship: string;
        phone_number: string;
        is_primary_contact: boolean;
      }[];
    }[];
  }[];
};

export type ClassTeacherAssignment = {
  id: string;
  teacher: string;
  teacher_email?: string;
  class_level: string;
  class_level_name?: string;
  arm: string;
  arm_name?: string;
  term: string;
  term_name?: string;
};

export const DELETE_STUDENT_WARNING =
  "Their results, attendance, report cards and parent contacts are deleted, and this cannot be undone. If they have invoices, payment records are kept for six years with their name.";

export const academicsApi = {
  sessions: {
    list: () => listResource<Session>("/api/academics/sessions/"),
    create: (body: Partial<Session>) =>
      apiFetch<Session>("/api/academics/sessions/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Session>) =>
      apiFetch<Session>(`/api/academics/sessions/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/sessions/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  terms: {
    list: () => listResource<Term>("/api/academics/terms/"),
    create: (body: Partial<Term>) =>
      apiFetch<Term>("/api/academics/terms/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Term>) =>
      apiFetch<Term>(`/api/academics/terms/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/terms/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  classLevels: {
    list: () => listResource<ClassLevel>("/api/academics/class-levels/"),
    /** Adds the standard classes that are missing (D11). Safe to run twice. */
    preset: (body: { groups: ClassPresetGroup[]; arms: ("A" | "B")[] }) =>
      apiFetch<ClassPresetResult>("/api/academics/class-levels/preset/", {
        method: "POST",
        body,
        auth: true,
      }),
    /** Give each class the same subject list, replacing what it had. */
    setSubjects: (classLevels: string[], subjects: string[]) =>
      apiFetch<ClassLevel[]>("/api/academics/class-levels/set-subjects/", {
        method: "POST",
        body: { class_levels: classLevels, subjects },
        auth: true,
      }),
    /** Every class level id, in the order they should run. Returns the new list. */
    reorder: (ids: string[]) =>
      apiFetch<ClassLevel[]>("/api/academics/class-levels/reorder/", {
        method: "POST",
        body: { ids },
        auth: true,
      }),
    create: (body: Partial<ClassLevel>) =>
      apiFetch<ClassLevel>("/api/academics/class-levels/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<ClassLevel>) =>
      apiFetch<ClassLevel>(`/api/academics/class-levels/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/class-levels/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  arms: {
    list: () => listResource<Arm>("/api/academics/arms/"),
    /** Give each class an arm called ``name``; classes that have it are skipped. */
    bulk: (body: { class_levels: string[]; name: string }) =>
      apiFetch<{ created: string[]; skipped: string[] }>("/api/academics/arms/bulk/", {
        method: "POST",
        body,
        auth: true,
      }),
    create: (body: Partial<Arm>) =>
      apiFetch<Arm>("/api/academics/arms/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Arm>) =>
      apiFetch<Arm>(`/api/academics/arms/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/arms/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  subjects: {
    list: () => listResource<Subject>("/api/academics/subjects/"),
    /** Adds the subjects that are missing. A code another subject uses comes back in ``conflicts``. */
    bulk: (subjects: { code: string; name: string }[]) =>
      apiFetch<SubjectBulkResult>("/api/academics/subjects/bulk/", {
        method: "POST",
        body: { subjects },
        auth: true,
      }),
    create: (body: Partial<Subject>) =>
      apiFetch<Subject>("/api/academics/subjects/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Subject>) =>
      apiFetch<Subject>(`/api/academics/subjects/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/subjects/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  students: {
    list: () => listResource<Student>("/api/academics/students/"),
    /** One page of the Students list, filtered on the server. */
    page: (params: StudentListParams) => {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== "") qs.set(k, String(v));
      }
      return apiFetch<Paginated<Student>>(`/api/academics/students/?${qs}`, { auth: true });
    },
    get: (id: string) =>
      apiFetch<Student>(`/api/academics/students/${id}/`, { auth: true }),
    create: (body: Partial<Student> & { guardian?: GuardianWrite }) =>
      apiFetch<Student>("/api/academics/students/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Student>) =>
      apiFetch<Student>(`/api/academics/students/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/students/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
    regenerateLinkingCode: (id: string) =>
      apiFetch<Student>(`/api/academics/students/${id}/regenerate-linking-code/`, {
        method: "POST",
        body: {},
        auth: true,
      }),
  },
  guardians: {
    list: () => listResource<Guardian>("/api/academics/guardians/"),
    get: (id: string) =>
      apiFetch<Guardian>(`/api/academics/guardians/${id}/`, { auth: true }),
    create: (body: GuardianWrite) =>
      apiFetch<Guardian>("/api/academics/guardians/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<GuardianWrite>) =>
      apiFetch<Guardian>(`/api/academics/guardians/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
  },
  guardianLinks: {
    list: (params?: { student?: string; guardian?: string }) => {
      const search = new URLSearchParams();
      if (params?.student) search.set("student", params.student);
      if (params?.guardian) search.set("guardian", params.guardian);
      const qs = search.toString();
      return listResource<StudentGuardianLink>(
        qs ? `/api/academics/guardian-links/?${qs}` : "/api/academics/guardian-links/",
      );
    },
    create: (body: {
      student: string;
      guardian: string;
      is_primary_contact?: boolean;
    }) =>
      apiFetch<StudentGuardianLink>("/api/academics/guardian-links/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: { is_primary_contact: boolean }) =>
      apiFetch<StudentGuardianLink>(`/api/academics/guardian-links/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/guardian-links/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  enrollments: {
    list: () => listResource<Enrollment>("/api/academics/enrollments/"),
    /** One page of the enrollment table, filtered on the server. */
    page: (params: EnrollmentListParams) =>
      fetchPage<Enrollment>("/api/academics/enrollments/", params),
    create: (body: Partial<Enrollment>) =>
      apiFetch<Enrollment>("/api/academics/enrollments/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<Enrollment>) =>
      apiFetch<Enrollment>(`/api/academics/enrollments/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/academics/enrollments/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  classSubjectAssignments: {
    /** Every term's rows, or one term's with ``term``. */
    list: (term?: string) =>
      listResource<ClassSubjectAssignment>(
        `/api/academics/class-subject-assignments/${term ? `?term=${encodeURIComponent(term)}` : ""}`,
      ),
    /** One teacher takes one subject in many arms. ``replace`` hands over arms someone else has. */
    bulk: (body: { teacher: string; subject: string; term: string; arms: string[]; replace?: boolean }) =>
      apiFetch<{ created: string[]; skipped: string[]; replaced: string[]; taken: string[] }>(
        "/api/academics/class-subject-assignments/bulk/",
        { method: "POST", body, auth: true },
      ),
    /** Arm ids with students this term: the classes the setup checklist counts. */
    classesInUse: (term: string) =>
      apiFetch<{ arms: string[] }>(
        `/api/academics/class-subject-assignments/classes-in-use/?term=${encodeURIComponent(term)}`,
        { auth: true },
      ),
    /** Carry over another term's subject and form teachers where this term has none. */
    copy: (body: { from_term: string; to_term: string; subject_teachers?: boolean; form_teachers?: boolean }) =>
      apiFetch<{ subject_teachers: number; form_teachers: number; already_there: number; teacher_left: number }>(
        "/api/academics/class-subject-assignments/copy/",
        { method: "POST", body, auth: true },
      ),
    create: (body: Partial<ClassSubjectAssignment>) =>
      apiFetch<ClassSubjectAssignment>(
        "/api/academics/class-subject-assignments/",
        { method: "POST", body, auth: true },
      ),
    update: (id: string, body: Partial<ClassSubjectAssignment>) =>
      apiFetch<ClassSubjectAssignment>(
        `/api/academics/class-subject-assignments/${id}/`,
        { method: "PATCH", body, auth: true },
      ),
    remove: (id: string) =>
      apiFetch(`/api/academics/class-subject-assignments/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  classTeacherAssignments: {
    list: (term?: string) =>
      listResource<ClassTeacherAssignment>(
        `/api/academics/class-teacher-assignments/${term ? `?term=${encodeURIComponent(term)}` : ""}`,
      ),
    create: (body: Partial<ClassTeacherAssignment>) =>
      apiFetch<ClassTeacherAssignment>(
        "/api/academics/class-teacher-assignments/",
        { method: "POST", body, auth: true },
      ),
    update: (id: string, body: Partial<ClassTeacherAssignment>) =>
      apiFetch<ClassTeacherAssignment>(
        `/api/academics/class-teacher-assignments/${id}/`,
        { method: "PATCH", body, auth: true },
      ),
    remove: (id: string) =>
      apiFetch(`/api/academics/class-teacher-assignments/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  myStudents: () =>
    listResource<Student>("/api/academics/my-students/"),
  myContact: () => apiFetch<MyContact>("/api/academics/my-contact/", { auth: true }),
  updateMyContact: (body: Partial<MyContact>) =>
    apiFetch<MyContact>("/api/academics/my-contact/", { method: "PATCH", body, auth: true }),
  myStudent: (id: string) =>
    apiFetch<Student>(`/api/academics/my-students/${id}/`, { auth: true }),
  myAssignments: () =>
    listResource<ClassSubjectAssignment>("/api/academics/my-assignments/"),
  myClasses: () =>
    listResource<ClassTeacherAssignment>("/api/academics/my-classes/"),
  /** Form teacher's students with guardian contacts (item 11e). */
  myFormClass: (term?: string) =>
    apiFetch<FormClassList>(
      term ? `/api/academics/my-class/?term=${encodeURIComponent(term)}` : "/api/academics/my-class/",
      { auth: true },
    ),
  redeemLinkingCode: (code: string, relationship_to_student = "guardian") =>
    apiFetch<{ detail?: string; student_id?: string }>(
      "/api/academics/linking-codes/redeem/",
      {
        method: "POST",
        body: { code, relationship_to_student },
        auth: true,
      },
    ),
  createInvite: (email: string, role: string) =>
    apiFetch("/api/memberships/invites/", {
      method: "POST",
      body: { email, role },
      auth: true,
    }),
};

/* ---------------------------------------------------------------------------
 * Term rollover and promotion (POST /api/academics/rollover/)
 * ------------------------------------------------------------------------- */

export type RolloverAction = "promote" | "repeat" | "withdraw" | "graduate";

export type RolloverClassMapEntry = {
  from: string;
  /** Destination class id, or null to graduate the class. */
  to: string | null;
  /** Source arm id → destination arm id, for arms the destination lacks. */
  arm_map?: Record<string, string>;
};

export type RolloverRequest = {
  source_term: string;
  target_term: string;
  class_map?: RolloverClassMapEntry[];
  student_actions?: Record<string, RolloverAction>;
  copy_subject_assignments: boolean;
  copy_form_teachers: boolean;
  copy_assessment_schemes: boolean;
  copy_timetable: boolean;
  make_target_current: boolean;
  dry_run: boolean;
};

export type RolloverOutcome = "enroll" | "already_enrolled" | "graduate" | "withdraw" | "conflict";

export type RolloverPlan = {
  mode: "term" | "promotion";
  source_term: { id: string; name: string; session: string };
  target_term: { id: string; name: string; session: string };
  classes: {
    from_class: string;
    from_class_name: string;
    to_class: string | null;
    to_class_name: string;
    suggested: boolean;
    students: number;
    arms: {
      from_arm: string;
      from_arm_name: string;
      to_arm: string | null;
      to_arm_name: string | null;
      students: number;
    }[];
  }[];
  students: {
    student: string;
    name: string;
    admission_number: string;
    from_class: string;
    from_class_name: string;
    from_arm_name: string;
    action: RolloverAction;
    to_class_name: string | null;
    to_arm_name: string | null;
    outcome: RolloverOutcome;
    detail: string;
  }[];
  totals: Record<"students" | "enroll" | "already_enrolled" | "graduate" | "withdraw" | "conflict", number>;
  copies: { subject_assignments: number; form_teachers: number; assessment_schemes: number; timetable_lessons?: number };
  /** After a run: timetable lessons that could not be copied (item 14c). */
  timetable_skipped?: { class_name: string; day: string; period: string; subject: string; reason: string }[];
  copies_skipped: Record<string, number>;
  conflicts: string[];
  make_target_current: boolean;
  applied: boolean;
};

export const rolloverApi = {
  /** ``dry_run: true`` previews; ``false`` applies in one transaction. */
  run: (body: RolloverRequest) =>
    apiFetch<RolloverPlan>("/api/academics/rollover/", {
      method: "POST",
      body,
      auth: true,
    }),
};


/* ---------------------------------------------------------------------------
 * Bulk student import (POST /api/academics/students/import/, multipart)
 * ------------------------------------------------------------------------- */

export type StudentImportRow = {
  row: number;
  first_name: string;
  last_name: string;
  admission_number: string;
  class_name: string | null;
  arm_name: string | null;
  status: "ok" | "error";
  errors: string[];
  warnings: string[];
};

export type StudentImportResult = {
  columns: string[];
  term: { id: string; name: string; session: string } | null;
  totals: { rows: number; valid: number; errors: number; will_enroll: number };
  rows: StudentImportRow[];
  created: {
    id: string;
    name: string;
    admission_number: string;
    class_name: string | null;
    arm_name: string | null;
    linking_code: string | null;
    guardian_phone: string;
    guardian_email: string;
  }[];
  applied: boolean;
  /** Classes/arms the file names that the school hasn't set up yet. */
  missing: { classes: string[]; arms: { class_name: string; arm_name: string }[] };
  create_missing: boolean;
  created_classes: string[];
  created_arms: { class_name: string; arm_name: string }[];
};

export const studentImportApi = {
  run: (
    file: File,
    opts: { term?: string; dryRun: boolean; skipInvalid?: boolean; createMissing?: boolean },
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (opts.term) form.append("term", opts.term);
    form.append("dry_run", opts.dryRun ? "true" : "false");
    form.append("skip_invalid", opts.skipInvalid ? "true" : "false");
    form.append("create_missing", opts.createMissing ? "true" : "false");
    return apiFetch<StudentImportResult>("/api/academics/students/import/", {
      method: "POST",
      body: form,
      auth: true,
    });
  },
};

/** Ready-to-fill template; same columns the API expects. */
export const STUDENT_IMPORT_TEMPLATE =
  "first_name,last_name,admission_number,date_of_birth,gender,admission_date,guardian_name,guardian_phone,guardian_email,relationship,class,arm\n" +
  "Adaeze,Okafor,ADM-2026-001,14/03/2014,female,08/09/2026,Ngozi Okafor,08031234567,ngozi.okafor@example.com,mother,JSS1,A\n";

/* ---------------------------------------------------------------------------
 * Student profile (GET /api/academics/students/{id}/profile/)
 * ------------------------------------------------------------------------- */

export type StudentProfile = Student & {
  current_enrollment: { class_name: string; arm_name: string; term_name: string; session_name: string } | null;
  enrollments: {
    id: string;
    term: string;
    term_name: string;
    session_name: string;
    class_name: string;
    arm_name: string;
    status: EnrollmentStatus;
  }[];
  terms: {
    term: string;
    term_name: string;
    session_name: string;
    is_current: boolean;
    class_name: string | null;
    arm_name: string | null;
    enrollment_status: EnrollmentStatus | null;
    results: {
      overall_average: string | null;
      class_position: number | null;
      subjects: number;
      is_published: boolean;
      teacher_remark: string;
      admin_remark: string;
    } | null;
    attendance: {
      days_present: number;
      days_absent: number;
      days_late: number;
      days_excused: number;
      days_marked: number;
      total_school_days: number | null;
      attendance_percentage: string | null;
    };
  }[];
  finance: {
    invoiced_total: string;
    paid_total: string;
    outstanding_total: string;
    invoices: import("@/lib/api/finance").Invoice[];
    recent_payments: import("@/lib/api/finance").Payment[];
  };
};

export const studentProfileApi = {
  get: (id: string) =>
    apiFetch<StudentProfile>(`/api/academics/students/${id}/profile/`, { auth: true }),
};

export type AdminTodoSeverity = "blocker" | "warning" | "info";

export type AdminTodo = {
  key: string;
  severity: AdminTodoSeverity;
  title: string;
  detail: string;
  href: string;
  count: number | null;
  items: string[];
};

export type AdminTodos = {
  term: { id: string; name: string } | null;
  results: AdminTodo[];
};

/** Setup gaps for the current term, worst first. Admin only. */
export function fetchAdminTodos() {
  return apiFetch<AdminTodos>("/api/academics/todos/", { auth: true });
}

// --- School setup checklist (GET /api/academics/setup/) ---

export type SetupStepKey = "profile" | "school_year" | "students" | "staff" | "fees" | "parents";
export type SetupStepState = "done" | "in_progress" | "not_started" | "waiting" | "skipped";

export type SetupStep = {
  key: SetupStepKey;
  title: string;
  state: SetupStepState;
  /** One plain sentence about where the step stands. */
  summary: string;
  /** The page that does this step's work. */
  href: string;
  can_skip: boolean;
  /** True until there is a current term (steps after the school year). */
  locked: boolean;
  counts: Record<string, number>;
  /** What the step still needs, each with the first few names it applies to. */
  gaps: SetupGap[];
};

export type SetupGap = {
  label: string;
  items: string[];
  /** How many more beyond `items`. */
  more: number;
  /** Ids matching `items`, where the page can open one directly (students). */
  ids?: string[];
};

export type SchoolSetup = {
  completed_at: string | null;
  term: { id: string; name: string } | null;
  steps: SetupStep[];
  done: number;
  total: number;
  can_finish: boolean;
};

export const schoolSetupApi = {
  get: () => apiFetch<SchoolSetup>("/api/academics/setup/", { auth: true }),
  skip: (step: SetupStepKey, skipped: boolean) =>
    apiFetch<SchoolSetup>("/api/academics/setup/skip/", {
      method: "POST",
      body: { step, skipped },
      auth: true,
    }),
  finish: () =>
    apiFetch<SchoolSetup>("/api/academics/setup/finish/", { method: "POST", auth: true }),
  reopen: () =>
    apiFetch<SchoolSetup>("/api/academics/setup/reopen/", { method: "POST", auth: true }),
};
