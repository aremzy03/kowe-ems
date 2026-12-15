/**
 * PostHog for the platform (operator) app: identity, events, errors and
 * privacy helpers. A copy of apps/tenant/src/lib/analytics.ts: there is no
 * shared workspace package, so keep the two in step by hand.
 *
 * Differences from the school app (EMS-api/EMS-PostHog-Playbook.md):
 * - no `school` group: operators work on the public schema (D4);
 * - every identified user is internal (D11);
 * - no fee or download helpers.
 * - the person still gets `email`, same as the school app (D5).
 *
 * PostHog starts in `src/instrumentation-client.ts`, only when
 * NEXT_PUBLIC_POSTHOG_KEY is set. Everything here is a no-op otherwise.
 */

import posthog from "posthog-js";
import type { CaptureResult, Properties } from "posthog-js";
import type { MeResponse } from "@/lib/api/auth";
import { PLATFORM_API_URL } from "@/lib/api/config";

export const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? "";

export function isAnalyticsEnabled(): boolean {
  return POSTHOG_KEY !== "" && typeof window !== "undefined";
}

/** Hostname of the API, for PostHog tracing headers (D6). */
export function apiHostname(): string | null {
  try {
    return new URL(PLATFORM_API_URL).hostname;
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
    // Operators only: always internal, never a school group (D4, D11).
    posthog.identify(me.id, {
      first_name: me.first_name || undefined,
      email: me.email?.trim() || undefined,
      is_platform_admin: true,
      is_internal: true,
    });
    if (me.role) posthog.register({ role: me.role });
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

/** Report a caught error to PostHog error tracking. */
export function captureError(error: unknown, properties?: Properties): void {
  if (!isAnalyticsEnabled()) return;
  try {
    posthog.captureException(error, properties);
  } catch {
    // ignore
  }
}
