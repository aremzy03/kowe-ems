/**
 * PostHog web analytics for kowe.app (EMS-PostHog-Playbook.md Prompt 7, D7
 * and D12). Off unless NEXT_PUBLIC_POSTHOG_KEY is set at build time: this is a
 * static export, so the key is baked into the files. It starts only after the
 * visitor accepts in components/AnalyticsConsent.tsx. Anonymous visitors only:
 * no identify, no person profiles, no session replay.
 *
 * /ingest is proxied to PostHog EU by src/worker.ts (the Next rewrites the
 * school apps use don't exist in a static export).
 */

import posthog from "posthog-js";

const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY?.trim() || "";

export const ANALYTICS_AVAILABLE = POSTHOG_KEY !== "";

/** Change it whenever the prompt's wording changes: everyone is asked again. */
const NOTICE_VERSION = "2026-12-24.2";

/** This visitor's answer: { granted, version, at }. */
const CHOICE_KEY = "kowe.analytics-choice";

/** Where posthog-js keeps its own on/off copy, so other open tabs stop too. */
const CONSENT_KEY = "kowe_ph_consent";

let initialised = false;
let running = false;

/** true, false, or null when they haven't answered the current wording. */
export function readAnalyticsChoice(): boolean | null {
  try {
    const saved = JSON.parse(window.localStorage.getItem(CHOICE_KEY) ?? "null");
    return saved?.version === NOTICE_VERSION && typeof saved.granted === "boolean" ? saved.granted : null;
  } catch {
    return null;
  }
}

export function saveAnalyticsChoice(granted: boolean): void {
  try {
    window.localStorage.setItem(
      CHOICE_KEY,
      JSON.stringify({ granted, version: NOTICE_VERSION, at: new Date().toISOString() }),
    );
  } catch {
    // Private mode: the answer holds for this page only.
  }
  if (granted) startAnalytics();
  else stopAnalytics();
}

/** Call only after a yes. */
export function startAnalytics(): void {
  if (running || !ANALYTICS_AVAILABLE) return;
  running = true;
  if (initialised) {
    posthog.opt_in_capturing({ captureEventName: false });
  } else {
    initialised = true;
    try {
      window.localStorage.setItem(CONSENT_KEY, "1");
    } catch {
      // No storage: PostHog stays off, because off is the default below.
    }
    posthog.init(POSTHOG_KEY, {
      api_host: "/ingest",
      ui_host: "https://eu.posthog.com",
      defaults: "2026-08-30",
      person_profiles: "identified_only",
      consent_persistence_name: CONSENT_KEY,
      opt_out_capturing_by_default: true,
      opt_out_persistence_by_default: true,
      // Same SDK option as the product apps (posthog-js 1.458.5): `$rageclick`
      // fires from autocapture after 3 clicks within 1s and 30px.
      autocapture: true,
      rageclick: true,
      // /start and /login show names, emails and schools; clicks send no text.
      mask_all_text: true,
      mask_all_element_attributes: true,
      disable_session_recording: true,
      disable_surveys: true,
      capture_exceptions: true,
      before_send: (event) => (running ? event : null),
    });
    listenForCtaClicks();
    // Turned off, or signed out, in another tab: this tab would otherwise
    // write its ids back to storage.
    window.addEventListener("storage", (e) => {
      if (e.key === CONSENT_KEY && e.newValue !== "1") stopAnalytics();
    });
  }
  posthog.register({
    environment: process.env.NEXT_PUBLIC_KOWE_ENVIRONMENT || "production",
    app: "marketing",
  });
}

function stopAnalytics(): void {
  if (!running) return;
  running = false;
  posthog.opt_out_capturing();
  posthog.reset();
}

// CTA events. page.tsx is a server component, so links carry
// data-ph-event / data-ph-location and one listener sends them.
function listenForCtaClicks(): void {
  document.addEventListener(
    "click",
    (e) => {
      const el = (e.target as Element | null)?.closest<HTMLElement>("[data-ph-event]");
      if (el?.dataset.phEvent) track(el.dataset.phEvent, { location: el.dataset.phLocation || "unknown" });
    },
    { capture: true },
  );
}

/**
 * Send a PostHog event, if this visitor accepted.
 * Never send names, emails, phone numbers or school names (playbook D15).
 */
export function track(event: string, properties: Record<string, string | number | boolean | string[]> = {}) {
  if (!running) return;
  posthog.capture(event, properties);
}
