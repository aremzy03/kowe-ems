import { apiFetch } from "@/lib/api/client";

export type SchoolProfile = {
  school_name: string;
  address: string;
  phone: string;
  email: string;
  motto: string;
  principal_name: string;
  principal_title: string;
  /** Nigerian state ("" = not set) and whether kowe.app's name search lists the
   *  school. Both live on the school's Kowe record, not the profile. */
  state: string;
  listed_by_name: boolean;
  has_logo: boolean;
  logo_updated_at: string | null;
  has_signature: boolean;
  signature_updated_at: string | null;
  updated_at: string;
};

export type SchoolProfileText = Pick<
  SchoolProfile,
  "address" | "phone" | "email" | "motto" | "principal_name" | "principal_title" | "state"
>;

export type SchoolImageKind = "logo" | "signature";

const BASE = "/api/academics/school-profile/";

/**
 * The school's public name before anyone signs in (login page heading).
 * Uses the public kowe.app lookup (EMS-Marketing-Login-Playbook.md, D3).
 */
export function lookupSchoolName(slug: string) {
  return apiFetch<{ slug: string; school_name: string; login_url: string }>(
    `/api/schools/lookup/?slug=${encodeURIComponent(slug)}`,
  ).then((school) => school.school_name);
}

export const schoolApi = {
  get: () => apiFetch<SchoolProfile>(BASE, { auth: true }),
  update: (body: Partial<SchoolProfileText & Pick<SchoolProfile, "listed_by_name">>) =>
    apiFetch<SchoolProfile>(BASE, { method: "PATCH", body, auth: true }),
  /** PNG or JPEG, at most 1 MB. The API resizes it. */
  uploadImage: (kind: SchoolImageKind, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<SchoolProfile>(`${BASE}${kind}/`, { method: "PUT", body: form, auth: true });
  },
  removeImage: (kind: SchoolImageKind) =>
    apiFetch<SchoolProfile>(`${BASE}${kind}/`, { method: "DELETE", auth: true }),
  /** Object URL for the stored image (caller revokes it). */
  imageUrl: async (kind: SchoolImageKind) => {
    const bytes = await apiFetch<ArrayBuffer>(`${BASE}${kind}/`, { auth: true });
    return URL.createObjectURL(new Blob([bytes]));
  },
};
