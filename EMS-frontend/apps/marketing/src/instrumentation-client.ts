/**
 * PostHog web analytics for kowe.app (playbook Prompt 7, D7 and D12).
 * Off unless NEXT_PUBLIC_POSTHOG_KEY is set at build time: this is a static
 * export, so the key is baked into the files. Anonymous visitors only: no
 * identify, no person profiles, no session replay.
 *
 * /ingest is proxied to PostHog EU by src/worker.ts (the Next rewrites the
 * school apps use don't exist in a static export).
 */

import posthog from "posthog-js";

const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY?.trim() || "";

if (POSTHOG_KEY) {
  posthog.init(POSTHOG_KEY, {
    api_host: "/ingest",
    ui_host: "https://eu.posthog.com",
    defaults: "2026-08-30",
    person_profiles: "identified_only",
    // Same SDK option as the product apps (posthog-js 1.458.5): `$rageclick`
    // fires from autocapture after 3 clicks within 1s and 30px.
    autocapture: true,
    rageclick: true,
    disable_session_recording: true,
    disable_surveys: true,
    capture_exceptions: true,
  });

  posthog.register({
    environment: process.env.NEXT_PUBLIC_KOWE_ENVIRONMENT || "production",
    app: "marketing",
  });

  // CTA events. page.tsx is a server component, so links carry
  // data-ph-event / data-ph-location and one listener sends them.
  document.addEventListener(
    "click",
    (e) => {
      const el = (e.target as Element | null)?.closest<HTMLElement>("[data-ph-event]");
      if (!el?.dataset.phEvent) return;
      posthog.capture(el.dataset.phEvent, { location: el.dataset.phLocation || "unknown" });
    },
    { capture: true },
  );
}
