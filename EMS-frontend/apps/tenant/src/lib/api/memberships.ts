import { apiFetch } from "@/lib/api/client";
import { fetchAllPages, fetchPage } from "@/lib/api/paginate";

export type StaffRole = "admin" | "teacher" | "bursar";
export type MembershipRole = StaffRole | "parent";

export type SchoolMembership = {
  id: string;
  user: string;
  email: string;
  first_name: string;
  last_name: string;
  role: MembershipRole;
  is_active: boolean;
  joined_at: string;
  /** Has a confirmed authenticator app (two-factor sign-in). */
  has_two_factor: boolean;
};

export type StaffInvite = {
  id: string;
  email: string;
  role: StaffRole;
  status: "pending" | "accepted" | "expired";
  expires_at: string;
  created_at: string;
  first_name?: string;
  last_name?: string;
  /** What a teacher invite will assign on accept, e.g. "Form teacher of JSS1 A". */
  classes?: string[];
  accept_url?: string;
};

export type StaffImportRow = {
  row: number;
  name: string;
  email: string;
  role: string;
  /** invite: new person · assign: existing teacher gets classes · skip: nothing to do */
  action: "invite" | "assign" | "skip" | "error";
  form_class: string;
  subjects: { subject: string; class_name: string }[];
  errors: string[];
  warnings: string[];
};

export type StaffImportResult = {
  columns: string[];
  term: { id: string; name: string; session: string } | null;
  totals: { rows: number; invite: number; assign: number; skip: number; errors: number };
  rows: StaffImportRow[];
  /** Subjects the school doesn't have yet that the import will add. */
  new_subjects: { name: string; code: string }[];
  applied: boolean;
  invites: { email: string; id: string; accept_url?: string }[];
  email_failures: string[];
};

export type MembershipListParams = {
  role?: MembershipRole;
  is_active?: boolean;
};

function membersPath(params?: MembershipListParams): string {
  const search = new URLSearchParams();
  if (params?.role) search.set("role", params.role);
  if (params?.is_active !== undefined) {
    search.set("is_active", String(params.is_active));
  }
  const qs = search.toString();
  return qs ? `/api/memberships/members/?${qs}` : "/api/memberships/members/";
}

export const membershipsApi = {
  members: {
    /** Every member (all pages): for pickers and lookups. */
    list: (params?: MembershipListParams) => fetchAllPages<SchoolMembership>(membersPath(params)),
    /** One page of the staff table, with ``search`` (name or email). */
    page: (params: MembershipListParams & { search?: string; page?: number }) =>
      fetchPage<SchoolMembership>(membersPath(params), {
        search: params.search,
        page: params.page,
      }),
    get: (id: string) =>
      apiFetch<SchoolMembership>(`/api/memberships/members/${id}/`, {
        auth: true,
      }),
    update: (
      id: string,
      body: Partial<
        Pick<SchoolMembership, "role" | "is_active" | "first_name" | "last_name">
      >,
    ) =>
      apiFetch<SchoolMembership>(`/api/memberships/members/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    /** Admin only, not yourself: they set up two-factor again at next sign-in. */
    resetTwoFactor: (id: string) =>
      apiFetch<{ detail: string }>(`/api/memberships/members/${id}/reset-2fa/`, {
        method: "POST",
        body: {},
        auth: true,
      }),
    deactivate: (id: string) =>
      apiFetch(`/api/memberships/members/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
    /** Deactivated staff only. Their account goes too, unless another school uses it. */
    deleteAccount: (id: string) =>
      apiFetch<{ account_deleted: boolean }>(`/api/memberships/members/${id}/delete-account/`, {
        method: "POST",
        body: {},
        auth: true,
      }),
  },
  invites: {
    /** Every invite with this status (all pages). */
    list: (params?: { status?: StaffInvite["status"] }) => {
      const search = new URLSearchParams();
      if (params?.status) search.set("status", params.status);
      const qs = search.toString();
      return fetchAllPages<StaffInvite>(
        qs ? `/api/memberships/invites/?${qs}` : "/api/memberships/invites/",
      );
    },
    /** One page of the invites table, with ``search`` (email or name). */
    page: (params: { status?: StaffInvite["status"]; search?: string; page?: number }) =>
      fetchPage<StaffInvite>("/api/memberships/invites/", params),
    create: (email: string, role: StaffRole) =>
      apiFetch<StaffInvite>("/api/memberships/invites/", {
        method: "POST",
        body: { email, role },
        auth: true,
      }),
    revoke: (id: string) =>
      apiFetch(`/api/memberships/invites/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
    /** Email it again with a fresh 7-day expiry; its classes are kept. */
    resend: (id: string) =>
      apiFetch<StaffInvite>(`/api/memberships/invites/${id}/resend/`, {
        method: "POST",
        auth: true,
      }),
  },
};

/** Bulk staff import: a CSV/.xlsx file or rows pasted from a spreadsheet. */
export const staffImportApi = {
  run: (source: { file?: File; text?: string }, opts: { dryRun: boolean; skipInvalid?: boolean }) => {
    const form = new FormData();
    if (source.file) form.append("file", source.file);
    else form.append("text", source.text ?? "");
    form.append("dry_run", opts.dryRun ? "true" : "false");
    form.append("skip_invalid", opts.skipInvalid ? "true" : "false");
    return apiFetch<StaffImportResult>("/api/memberships/invites/import/", {
      method: "POST",
      body: form,
      auth: true,
    });
  },
};

/** Ready-to-fill template; same columns the API expects. */
export const STAFF_IMPORT_TEMPLATE =
  "name,email,role,form_class,subjects\n" +
  'Ada Obi,ada.obi@example.com,teacher,JSS1 A,"Mathematics: JSS1 A, JSS1 B; English: JSS2 A"\n' +
  "Kemi Ade,kemi.ade@example.com,bursar,,\n";
