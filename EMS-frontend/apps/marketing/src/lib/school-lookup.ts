/**
 * Finding a school for kowe.app/login, and remembering it on this device
 * (EMS-Marketing-Login-Playbook.md, D3 and D5). kowe.app never signs anyone in:
 * it sends the visitor to the school's own login page.
 */
import { kowe } from "@/lib/signup-api";

export type FoundSchool = {
  slug: string;
  school_name: string;
  /** The school's own frontend /login, from the API (right in every environment). */
  login_url: string;
};

export function lookupSchool(slug: string) {
  return kowe<FoundSchool>(`schools/lookup/?slug=${encodeURIComponent(slug)}`, { method: "GET" });
}

export type RememberedSchool = {
  slug: string;
  schoolName: string;
  loginUrl: string;
  savedAt: number;
};

const KEY = "kowe.lastSchool";

/** The last school used on this device, or null. Read it after mount only. */
export function rememberedSchool(): RememberedSchool | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<RememberedSchool>;
    if (
      typeof value.slug === "string" &&
      typeof value.schoolName === "string" &&
      typeof value.loginUrl === "string" &&
      /^https?:\/\//.test(value.loginUrl)
    ) {
      return { slug: value.slug, schoolName: value.schoolName, loginUrl: value.loginUrl, savedAt: Number(value.savedAt) || 0 };
    }
  } catch {
    /* unreadable: fall through and drop it */
  }
  forgetSchool();
  return null;
}

/** One school only: the last one. Name and address, nothing personal. */
export function rememberSchool(school: { slug: string; schoolName: string; loginUrl: string }) {
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...school, savedAt: Date.now() }));
  } catch {
    /* private mode or storage full: login still works, it just won't be remembered */
  }
}

export function forgetSchool() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* nothing stored */
  }
}
