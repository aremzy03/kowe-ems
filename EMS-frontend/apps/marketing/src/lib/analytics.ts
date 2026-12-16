import posthog from "posthog-js";

/**
 * Send a PostHog event when analytics is on (instrumentation-client.ts).
 * Never send names, emails, phone numbers or school names (playbook D15).
 */
export function track(event: string, properties: Record<string, string | number | boolean | string[]> = {}) {
  if (!(posthog as unknown as { __loaded?: boolean }).__loaded) return;
  posthog.capture(event, properties);
}
