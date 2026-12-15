/**
 * PostHog starts here, before the app hydrates (Next.js 15.3+ runs this file
 * on the client first). Off unless NEXT_PUBLIC_POSTHOG_KEY is set at build
 * time. Identity, events and privacy helpers live in src/lib/analytics.ts.
 * See EMS-api/EMS-PostHog-Playbook.md (D2, D5-D10).
 */

import posthog from "posthog-js";
import {
  POSTHOG_KEY,
  apiHostname,
  maskReplayAttribute,
  scrubEvent,
  scrubUrl,
} from "@/lib/analytics";

const CONSENT_KEY = "kowe_ph_consent";

/** PostHog stores "0" under CONSENT_KEY after opt_out_capturing(). */
function optedOutAtLoad(): boolean {
  try {
    return window.localStorage.getItem(CONSENT_KEY) === "0";
  } catch {
    return false;
  }
}

if (POSTHOG_KEY) {
  const api = apiHostname();

  posthog.init(POSTHOG_KEY, {
    // Same-origin proxy (next.config.ts rewrites): ad blockers drop
    // requests to posthog.com.
    api_host: "/ingest",
    ui_host: "https://eu.posthog.com",
    defaults: "2026-08-30",
    person_profiles: "identified_only",
    capture_exceptions: true,
    // posthog-js 1.458.5 captures `$rageclick` from the autocapture click
    // handler (3 clicks within 1s and 30px). With defaults "2026-08-30"
    // the implicit value is a RageclickConfig that only filters
    // pagination, steppers and text selection — it is already on — but
    // `true` is the boolean switch that keeps detection on if a later
    // default turns the object off. `.ph-no-capture` and
    // `.ph-no-rageclick` are still ignored. Autocapture stays at its
    // default (on); turning it off would drop `$rageclick` too.
    autocapture: true,
    rageclick: true,
    // No surveys in Kowe: don't download the 50 KB surveys bundle.
    disable_surveys: true,
    // "Help improve Kowe" (Prompt 8): the choice is stored under a key Kowe
    // names, so it can be read before init. An opted-out browser skips the
    // flags and remote-config calls too (Kowe uses no feature flags), so it
    // sends nothing tied to the user; PostHog's own JS files still load.
    consent_persistence_name: CONSENT_KEY,
    advanced_disable_flags: optedOutAtLoad(),
    // Autocapture sends no element text or attributes: a click on a row
    // with a student's name sends no name (D8).
    mask_all_text: true,
    mask_all_element_attributes: true,
    // Sends the distinct and session ids to the API, so API errors link to
    // this user and replay (D6). Only to the API host.
    tracing_headers: api ? [api] : [],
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
    before_send: scrubEvent,
  });

  posthog.register({
    environment: process.env.NEXT_PUBLIC_KOWE_ENVIRONMENT || "development",
    release: process.env.NEXT_PUBLIC_KOWE_RELEASE || "dev",
  });
}
