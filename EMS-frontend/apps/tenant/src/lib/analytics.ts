/**
 * PostHog for the school app: identity, events, errors and privacy helpers.
 *
 * PostHog starts only when NEXT_PUBLIC_POSTHOG_KEY is set and the signed-in
 * person has accepted (`analytics_consent` on their account). Until then, and
 * on every signed-out page, everything here is a no-op. Nothing here throws.
 * Rules (EMS-api/EMS-PostHog-Playbook.md):
 *
 * - distinct id is the user's UUID. The person gets first_name, email,
 *   and the internal flags. Never phone or last name (D5).
 * - role is per school, so it is a super property, not a person property.
 * - no child data in events (D8); URLs are scrubbed before sending (D10).
 */

import posthog from "posthog-js";
import type { CaptureResult, Properties } from "posthog-js";
import type { MeResponse } from "@/lib/api/auth";
import { TENANT_API_URL } from "@/lib/api/config";

const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? "";

/** Demo school: its traffic is internal, like platform operators (D11). */
const INTERNAL_SCHOOL_SLUGS = new Set(["testacademy"]);

export function isAnalyticsEnabled(): boolean {
  return POSTHOG_KEY !== "" && typeof window !== "undefined";
}

/** Hostname of the API, for PostHog tracing headers (D6). */
function apiHostname(): string | null {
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
function scrubEvent(event: CaptureResult | null): CaptureResult | null {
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
function maskReplayAttribute(name: string, value: string): string {
  if (MASKED_ATTRIBUTES.has(name) || name.startsWith("data-")) return "***";
  if (name === "href" || name === "src" || name === "action") return stripQuery(value);
  return value;
}

// --- Identity -------------------------------------------------------------------

function identify(me: MeResponse): void {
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
}

// --- Consent ---------------------------------------------------------------------

/** Change it whenever the prompt's wording changes: it is saved with each answer. */
export const ANALYTICS_NOTICE_VERSION = "2026-12-24.2";

/** Where posthog-js keeps its own on/off copy, so other open tabs stop too. */
const CONSENT_KEY = "kowe_ph_consent";

let initialised = false;
let running = false;

/**
 * Start PostHog. Only `syncAnalytics` calls this, for someone who accepted:
 * before that nothing is loaded, stored or sent.
 */
function startAnalytics(): void {
  if (running) return;
  const api = apiHostname();
  // Sends the distinct and session ids to the API, so API errors link to
  // this user and replay (D6). Only to the API host.
  const tracingHeaders = api ? [api] : [];
  running = true;

  if (initialised) {
    // Accepted again, or the next person signed in, without a page load.
    posthog.set_config({ tracing_headers: tracingHeaders });
    posthog.opt_in_capturing({ captureEventName: false });
    // Replay doesn't restart on its own after an opt-out.
    posthog.startSessionRecording();
  } else {
    initialised = true;
    try {
      window.localStorage.setItem(CONSENT_KEY, "1");
    } catch {
      // No storage: PostHog stays off, because off is the default below.
    }
    posthog.init(POSTHOG_KEY, {
      // Same-origin proxy (next.config.ts rewrites): ad blockers drop
      // requests to posthog.com.
      api_host: "/ingest",
      ui_host: "https://eu.posthog.com",
      defaults: "2026-08-30",
      person_profiles: "identified_only",
      // Off, and no ids stored, unless CONSENT_KEY says yes. posthog.reset()
      // clears that key, so without these a sign-out would turn it back on.
      consent_persistence_name: CONSENT_KEY,
      opt_out_capturing_by_default: true,
      opt_out_persistence_by_default: true,
      capture_exceptions: true,
      // posthog-js 1.458.5 emits `$rageclick` (3 clicks within 1s and 30px)
      // from the autocapture click handler, so both stay on.
      autocapture: true,
      rageclick: true,
      // No surveys in Kowe: don't download the 50 KB surveys bundle.
      disable_surveys: true,
      // Autocapture sends no element text or attributes: a click on a row
      // with a student's name sends no name (D8).
      mask_all_text: true,
      mask_all_element_attributes: true,
      tracing_headers: tracingHeaders,
      session_recording: {
        maskAllInputs: true,
        maskTextSelector: "*",
        blockSelector: ".ph-no-capture",
        maskAttributeFn: maskReplayAttribute,
        recordHeaders: false,
        recordBody: false,
        captureJsonLd: false,
        maskCapturedNetworkRequestFn: (request) => ({
          ...request,
          name: scrubUrl(request.name),
        }),
      },
      before_send: (event) => (running ? scrubEvent(event) : null),
    });
    // Turned off, or signed out, in another tab: this tab would otherwise
    // write its ids back to storage.
    window.addEventListener("storage", (e) => {
      if (e.key === CONSENT_KEY && e.newValue !== "1") stopAnalytics();
    });
  }

  // Again after every stop: reset() clears these too.
  posthog.register({
    environment: process.env.NEXT_PUBLIC_KOWE_ENVIRONMENT || "development",
    release: process.env.NEXT_PUBLIC_KOWE_RELEASE || "dev",
  });
}

/** Sign-out, or a withdrawn choice: stop, and forget this browser's ids. */
export function stopAnalytics(): void {
  if (!running) return;
  running = false;
  try {
    posthog.opt_out_capturing();
    posthog.set_config({ tracing_headers: [] });
    posthog.reset();
  } catch {
    // ignore
  }
}

/**
 * Called with every /api/auth/me/ payload (login, reload, profile update, a
 * changed choice). The account holds the choice, not the browser, so on a
 * shared computer one person's yes never covers the next.
 */
export function syncAnalytics(me: MeResponse): void {
  if (!isAnalyticsEnabled() || !me?.id) return;
  if (me.analytics_consent !== true) {
    stopAnalytics();
    return;
  }
  try {
    startAnalytics();
    identify(me);
  } catch {
    // Analytics must never break sign-in.
  }
}

/** Signed in and not asked yet. Always false when PostHog is off. */
export function needsAnalyticsChoice(me: MeResponse | null): boolean {
  return isAnalyticsEnabled() && me?.analytics_consent === null;
}

// --- Events and errors -----------------------------------------------------------

/** Send a product event, if this person accepted. No child data in properties (D8). */
export function track(event: string, properties?: Properties): void {
  if (!running) return;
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
  if (!running) return;
  try {
    posthog.captureException(error, properties);
  } catch {
    // ignore
  }
}
