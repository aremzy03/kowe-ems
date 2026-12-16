/**
 * Calls /start makes to the Kowe API (EMS-Self-Serve-Signup-Playbook.md, D3).
 * Plain fetch, no cookies: nothing here is signed in until the school's own
 * site spends the hand-off ticket.
 */
import { API_URL } from "@/lib/site";

export type Section = "nursery" | "primary" | "jss" | "ss";

export type SignupStatus = {
  status: "pending" | "verified" | "provisioning" | "ready" | "failed";
  slug: string;
  error?: string;
  school_url?: string;
  welcome_url?: string;
};

/** A refused call: field messages for the form, plus one line for the top. */
export class SignupError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly fields: Record<string, string> = {},
    readonly data: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

function firstMessage(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(firstMessage).filter(Boolean).join(" ") || null;
  return null;
}

type CallInit = { method?: string; body?: unknown; headers?: Record<string, string>; signal?: AbortSignal };

/**
 * One call from kowe.app to the Kowe API (`path` under /api/). Plain fetch, no
 * cookies. Failures become a SignupError with a line a visitor can act on.
 */
export async function kowe<T>(path: string, init: CallInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/${path}`, {
      method: init.method ?? "POST",
      headers: { "Content-Type": "application/json", ...init.headers },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: "omit",
      signal: init.signal,
    });
  } catch (err) {
    // A cancelled request (a newer search replaced it) is not a connection problem.
    if (init.signal?.aborted) throw err;
    throw new SignupError("We can't reach Kowe right now. Check your connection and try again.", 0);
  }
  const data = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  if (response.ok) return data as T;
  if (response.status === 429) {
    throw new SignupError("Too many tries for now. Wait a few minutes, then try again.", 429);
  }
  const fields: Record<string, string> = {};
  for (const [key, value] of Object.entries(data)) {
    if (key === "detail" || key === "attempts_left") continue;
    const message = firstMessage(value);
    if (message) fields[key] = message;
  }
  const detail = firstMessage(data.detail);
  throw new SignupError(
    detail ?? (Object.keys(fields).length ? "Check the highlighted fields." : "Something went wrong. Try again."),
    response.status,
    fields,
    data,
  );
}

const call = <T,>(path: string, init: CallInit = {}) => kowe<T>(`signup/${path}`, init);

export const signupApi = {
  start: (body: { first_name: string; last_name: string; email: string; phone: string; turnstile_token: string }) =>
    call<{ signup_id: string }>("start/", { body }),

  resend: (signup_id: string) => call<{ detail: string }>("resend/", { body: { signup_id } }),

  verify: (signup_id: string, code: string) =>
    call<{ signup_token: string; existing_account: boolean; first_name: string }>("verify/", {
      body: { signup_id, code },
    }),

  checkAddress: (slug: string) =>
    call<{ slug: string; available: boolean; reason: string }>(
      `address-check/?${new URLSearchParams({ slug })}`,
      { method: "GET" },
    ),

  create: (body: {
    signup_token: string;
    school_name: string;
    slug: string;
    sections: Section[];
    state: string;
    password: string;
    terms_accepted: boolean;
  }) => call<SignupStatus>("create/", { body }),

  status: (token: string) =>
    call<SignupStatus>("status/", { method: "GET", headers: { "X-Signup-Token": token } }),

  retry: (signup_token: string) => call<SignupStatus>("retry/", { body: { signup_token } }),
};

/**
 * An address suggested from the school's name (D8): lowercase, without
 * "the", "school(s)", "limited/ltd" and punctuation, hyphen-joined, starting
 * with a letter, at most 40 characters.
 */
export function suggestSlug(schoolName: string): string {
  const words = schoolName
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9\s-]/g, " ")
    .split(/[\s-]+/)
    .filter((w) => w && !["the", "school", "schools", "limited", "ltd"].includes(w));
  let slug = words.join("-").replace(/^[^a-z]+/, "");
  if (slug.length > 40) slug = slug.slice(0, 40);
  return slug.replace(/-+$/, "");
}

/** Lowercase letters, digits and hyphens only, as the owner types. */
export function cleanSlugInput(raw: string): string {
  return raw.toLowerCase().replace(/\s+/g, "-").replace(/[^a-z0-9-]/g, "").slice(0, 40);
}
