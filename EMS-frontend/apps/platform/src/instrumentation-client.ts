/**
 * PostHog starts here, before the app hydrates (Next.js 15.3+ runs this file
 * on the client first). Off unless NEXT_PUBLIC_POSTHOG_KEY is set at build
 * time. Identity, events and privacy helpers live in src/lib/analytics.ts.
 * See EMS-api/EMS-PostHog-Playbook.md (D2, D5-D10). Copy of the school
 * app's file (no shared package).
 */

import posthog from "posthog-js";
import {
  POSTHOG_KEY,
  apiHostname,
  maskReplayAttribute,
  scrubEvent,
  scrubUrl,
} from "@/lib/analytics";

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
    // Same as the school app: posthog-js 1.458.5 emits `$rageclick` only
    // while autocapture is on. `rageclick: true` is the boolean form of
    // that option (3 clicks within 1s and 30px). The "2026-08-30"
    // default is already an enabled RageclickConfig; this keeps it on
    // explicitly. `.ph-no-capture` and `.ph-no-rageclick` stay ignored.
    autocapture: true,
    rageclick: true,
    // No surveys in Kowe: don't download the 50 KB surveys bundle.
    disable_surveys: true,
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
