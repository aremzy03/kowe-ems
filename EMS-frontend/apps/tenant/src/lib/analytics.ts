/**
 * PostHog for the school app: identity, events, errors and privacy helpers.
 *
 * PostHog starts in `src/instrumentation-client.ts`, only when
 * NEXT_PUBLIC_POSTHOG_KEY is set. Everything here is a no-op otherwise, and
 * nothing here throws. Rules (EMS-api/EMS-PostHog-Playbook.md):
 *
 * - distinct id is the user's UUID. The person gets first_name, email,
 *   and the internal flags. Never phone or last name (D5). An opted-out
 *   browser sends none of it: posthog-js drops the identify when
 *   capturing is off.
 * - role is per school, so it is a super property, not a person property.
 * - no child data in events (D8); URLs are scrubbed before sending (D10).
 */

import posthog from "posthog-js";
import type { CaptureResult, Properties } from "posthog-js";
import type { MeResponse } from "@/lib/api/auth";
import { TENANT_API_URL } from "@/lib/api/config";

export const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? "";

/** Demo school: its traffic is internal, like platform operators (D11). */
const INTERNAL_SCHOOL_SLUGS = new Set(["testacademy"]);

export function isAnalyticsEnabled(): boolean {
  return POSTHOG_KEY !== "" && typeof window !== "undefined";
}

/** Hostname of the API, for PostHog tracing headers (D6). */
export function apiHostname(): string | null {
  try {
    return new URL(TENANT_API_URL).hostname;
  } catch {
    return null;
  }
}

// --- URL privacy (D10) ------------------------------------------------------

/**
 * Query parameters that may stay in captured URLs. Everything else is
 * dropped: tokens, linking codes, Paystack references, and list search text
 * (`q`), which can be a student's name.
 */
const SAFE_QUERY_PARAM = /^(?:[a-z]?page|term|status|role|tab|ordering|utm_[a-z]+)$/;

/** Path segments that are secrets themselves. */
const SECRET_PATH_SEGMENTS: [RegExp, string][] = [[/\/verify\/[^/?#]+/g, "/verify/:code"]];

const ABSOLUTE_URL = /^[a-z][a-z\d+.-]*:\/\//i;

/** Remove unsafe query params and secret path segments from a URL or path. */
export function scrubUrl(value: string): string {
  if (!value || value.startsWith("data:")) return value;
  const absolute = ABSOLUTE_URL.test(value);
  // Not a URL or a path: PostHog placeholders such as "$direct".
  if (!absolute && !value.startsWith("/")) return value;
  try {
    const url = new URL(value, "http://scrub.invalid");
    for (const key of Array.from(url.searchParams.keys())) {
      if (!SAFE_QUERY_PARAM.test(key)) url.searchParams.delete(key);
    }
    let path = url.pathname;
    for (const [pattern, replacement] of SECRET_PATH_SEGMENTS) {
      path = path.replace(pattern, replacement);
    }
    const query = url.searchParams.toString();
    const rest = `${path}${query ? `?${query}` : ""}`;
    // The hash can carry tokens too; drop it.
    return absolute ? `${url.origin}${rest}` : rest;
  } catch {
    return "";
  }
}

/** Remove every query string (replay attributes: signed R2 links, tokens). */
function stripQuery(value: string): string {
  if (!value || value.startsWith("data:")) return value;
  return scrubUrl(value.split(/[?#]/)[0]);
}

const URL_PROPERTIES = [
  "$current_url",
  "$referrer",
  "$pathname",
  "$initial_current_url",
  "$initial_referrer",
  "$initial_pathname",
  "$prev_pageview_pathname",
  "$prev_pageview_url",
];

function scrubProperties(props: Properties | undefined): void {
  if (!props) return;
  for (const key of URL_PROPERTIES) {
    const value = props[key];
    if (typeof value === "string") props[key] = scrubUrl(value);
  }
}

/** `before_send`: scrub URLs in the event and its person updates. Never drops. */
export function scrubEvent(event: CaptureResult | null): CaptureResult | null {
  if (!event) return event;
  try {
    scrubProperties(event.properties);
    scrubProperties(event.properties?.$set as Properties | undefined);
    scrubProperties(event.properties?.$set_once as Properties | undefined);
    scrubProperties(event.$set);
    scrubProperties(event.$set_once);
  } catch {
    // Never lose an event to the scrubber.
  }
  return event;
}

/** Attributes that can carry names or values in session replay. */
const MASKED_ATTRIBUTES = new Set(["title", "alt", "aria-label", "placeholder", "value", "download"]);

/** Session replay `maskAttributeFn`: hide text-like attributes, strip URL queries. */
export function maskReplayAttribute(name: string, value: string): string {
  if (MASKED_ATTRIBUTES.has(name) || name.startsWith("data-")) return "***";
  if (name === "href" || name === "src" || name === "action") return stripQuery(value);
  return value;
}

// --- Identity -------------------------------------------------------------------

/** Called with every /api/auth/me/ payload (login, reload, profile update). */
export function identifyFromMe(me: MeResponse): void {
  if (!isAnalyticsEnabled() || !me?.id) return;
  try {
    const isPlatformAdmin = me.role === "platform_admin";
    const isInternal =
      isPlatformAdmin || (me.tenant_slug ? INTERNAL_SCHOOL_SLUGS.has(me.tenant_slug) : false);
    posthog.identify(me.id, {
      first_name: me.first_name || undefined,
      // Account email only, so a stuck person can be reached. Kept off
      // the event stream for children and guardians (D8).
      email: me.email?.trim() || undefined,
      is_platform_admin: isPlatformAdmin,
      is_internal: isInternal,
    });
    if (me.role) posthog.register({ role: me.role });
    if (me.tenant_slug) {
      posthog.group("school", me.tenant_slug, { name: me.school_name ?? me.tenant_slug });
    }
  } catch {
    // Analytics must never break sign-in.
  }
}

/** Called on sign-out: the next events are anonymous. */
export function resetAnalytics(): void {
  if (!isAnalyticsEnabled()) return;
  try {
    posthog.reset();
  } catch {
    // ignore
  }
}

// --- Opt-out (playbook Prompt 8) -------------------------------------------------

/**
 * True when this browser has turned browser analytics off ("Help improve
 * Kowe" in Account / Profile). PostHog keeps the choice in localStorage per
 * browser, and posthog.reset() on sign-out doesn't clear it.
 */
export function hasOptedOut(): boolean {
  if (!isAnalyticsEnabled()) return false;
  try {
    return posthog.has_opted_out_capturing();
  } catch {
    return false;
  }
}

/** Off stops every browser event and session replay; on resumes them. */
export function setAnalyticsOptOut(optOut: boolean): void {
  if (!isAnalyticsEnabled()) return;
  try {
    if (optOut) {
      posthog.opt_out_capturing();
    } else {
      posthog.opt_in_capturing();
      // Replay stopped with the opt-out; start it again for this session.
      posthog.startSessionRecording();
    }
  } catch {
    // ignore
  }
}

// --- Events and errors -----------------------------------------------------------

/** Send a product event. Properties must hold no child data (D8). */
export function track(event: string, properties?: Properties): void {
  if (!isAnalyticsEnabled()) return;
  try {
    posthog.capture(event, properties);
  } catch {
    // ignore
  }
}

/** 'parent' or 'staff', for download events (D8: no ids). */
export function asRole(role: string | null | undefined): "parent" | "staff" {
  return role === "parent" ? "parent" : "staff";
}

// Paystack checkout is a full-page redirect, so the result page can't see
// what the pay page knew. The pay page leaves the invoice count here; the
// result page reads it once, which also stops a reload counting twice.
const CHECKOUT_KEY = "kowe_checkout";

/** Pay page: the parent is being sent to Paystack. */
export function trackCheckoutStarted(invoiceCount: number, amountNgn: number): void {
  track("fee_payment_started", { invoice_count: invoiceCount, amount_ngn: amountNgn });
  try {
    sessionStorage.setItem(CHECKOUT_KEY, JSON.stringify({ invoice_count: invoiceCount }));
  } catch {
    // ignore
  }
}

/** Result page: Paystack came back. A failure means the parent left or the charge failed. */
export function trackCheckoutReturned(succeeded: boolean): void {
  let invoiceCount: number | null = null;
  try {
    const raw = sessionStorage.getItem(CHECKOUT_KEY);
    sessionStorage.removeItem(CHECKOUT_KEY);
    if (raw) invoiceCount = Number(JSON.parse(raw).invoice_count) || 0;
  } catch {
    // ignore
  }
  // Success is captured on the server (payment_succeeded).
  if (!succeeded && invoiceCount !== null) {
    track("fee_payment_abandoned", { invoice_count: invoiceCount });
  }
}

/** Report a caught error to PostHog error tracking. */
export function captureError(error: unknown, properties?: Properties): void {
  if (!isAnalyticsEnabled()) return;
  try {
    posthog.captureException(error, properties);
  } catch {
    // ignore
  }
}
