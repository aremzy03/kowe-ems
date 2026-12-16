// Everything the site links out to lives here so it can change without
// touching the page. Values come from NEXT_PUBLIC_* at build time.

export const SCHOOL_DOMAIN =
  process.env.NEXT_PUBLIC_SCHOOL_DOMAIN?.trim() || "kowe.app";

/** Tally embed URL, e.g. https://tally.so/embed/abc123. Empty until the form exists. */
export const TALLY_FORM_URL = process.env.NEXT_PUBLIC_TALLY_FORM_URL?.trim() || "";

/** International format without "+", e.g. 2348012345678. */
export const WHATSAPP_NUMBER =
  process.env.NEXT_PUBLIC_WHATSAPP_NUMBER?.replace(/\D/g, "") || "";

/**
 * School logins are open. Until then the page shows no login link or school
 * finder at all: a greyed-out control reads as broken, not as "coming".
 */
export const SCHOOLS_LIVE = process.env.NEXT_PUBLIC_SCHOOLS_LIVE?.trim() === "true";

export const CONTACT_EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim() || "";

export const WHATSAPP_MESSAGE =
  "Hello Kowe, I run a school and I'd like to join the waitlist.";

export function whatsappHref(): string | null {
  if (!WHATSAPP_NUMBER) return null;
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(WHATSAPP_MESSAGE)}`;
}

/** School subdomains are lowercase letters, digits and hyphens. */
export function normaliseSlug(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(new RegExp(`\\.${SCHOOL_DOMAIN.replace(/\./g, "\\.")}.*$`), "")
    .replace(/\s+/g, "-");
}

export function isValidSlug(slug: string): boolean {
  return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(slug);
}

export function schoolLoginUrl(slug: string): string {
  return `https://${slug}.${SCHOOL_DOMAIN}/login`;
}
