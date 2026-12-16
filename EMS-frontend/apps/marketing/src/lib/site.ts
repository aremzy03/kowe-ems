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

/**
 * Self-serve school signup at /start is open. Off: the site is the waitlist
 * site and /start only says sign-up isn't open yet
 * (EMS-Self-Serve-Signup-Playbook.md, D13).
 */
export const SIGNUP_OPEN = process.env.NEXT_PUBLIC_SIGNUP_OPEN?.trim() === "true";

/**
 * kowe.app/login and the "Log in" links show. Once owners can create schools,
 * their staff need a way in, so sign-up being open turns it on too
 * (EMS-Marketing-Login-Playbook.md, D2).
 */
export const LOGIN_OPEN = SCHOOLS_LIVE || SIGNUP_OPEN;

/** The Kowe API, e.g. https://api.kowe.app. /start and /login call it from the browser. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL?.trim() || "http://localhost:8000").replace(/\/$/, "");

/**
 * The Terms and Privacy Policy that /start's required checkbox agrees to
 * (EMS-Self-Serve-Signup-Playbook.md, D12): a path on kowe.app such as /terms,
 * or a full https:// link. Empty: the words show without links (local,
 * preview); next.config.ts refuses a production build with sign-up open.
 */
export const TERMS_URL = process.env.NEXT_PUBLIC_TERMS_URL?.trim() || "";
export const PRIVACY_URL = process.env.NEXT_PUBLIC_PRIVACY_URL?.trim() || "";

/** Cloudflare Turnstile site key for /start. Empty skips the check (local, CI). */
export const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY?.trim() || "";

export const WHATSAPP_MESSAGE = SIGNUP_OPEN
  ? "Hello Kowe, I run a school and I have a question before I sign up."
  : "Hello Kowe, I run a school and I'd like to join the waitlist.";

export function whatsappHref(): string | null {
  if (!WHATSAPP_NUMBER) return null;
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(WHATSAPP_MESSAGE)}`;
}

/** Looks like a web address or link rather than a name: a scheme, a dot or a slash, and no spaces. */
export function looksLikeLink(input: string): boolean {
  const v = input.trim();
  return !/\s/.test(v) && /:\/\/|[./]/.test(v);
}

/**
 * The school's address (its subdomain) from whatever was typed or pasted
 * (EMS-Marketing-Login-Playbook.md, D4):
 * - a link or host, "https://bright-stars.kowe.app/login" or
 *   "bright-stars.kowe.app": the first part of the host, on any domain (so a
 *   staging or local link works too);
 * - an address, "bright-stars";
 * - a name, "St. Mary's College": made into one, "st-marys-college", the way
 *   /start suggests addresses. `fromName` says so, so the page can explain.
 */
export function readSchoolAddress(input: string): { slug: string; fromName: boolean } {
  const v = input.trim().toLowerCase();
  if (looksLikeLink(v)) {
    const host = v.replace(/^[a-z][a-z0-9+.-]*:\/\//, "").replace(/^www\./, "").split(/[/:?#]/)[0];
    return { slug: host.split(".")[0], fromName: false };
  }
  const slug = v
    .replace(/['’]/g, "")
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");
  return { slug, fromName: slug !== v };
}

export function isValidSlug(slug: string): boolean {
  return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(slug);
}
