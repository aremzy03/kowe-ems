"use client";

import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui";
import { useAnalyticsChoice } from "@/components/account/use-analytics-choice";
import { isAnalyticsEnabled } from "@/lib/analytics";
import { formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

/**
 * "Help improve Kowe": change the answer given to AnalyticsConsentPrompt.
 * Off unless the person accepted. Saved on the account, so it covers every
 * school and device they use.
 *
 * Off doesn't stop server events (results published, payment received, …).
 * They record what the school did and carry no user id.
 *
 * Hidden when PostHog is off (no NEXT_PUBLIC_POSTHOG_KEY).
 */
export function AnalyticsPreferenceCard() {
  const { profile } = useAuth();
  const save = useAnalyticsChoice();

  if (!profile || !isAnalyticsEnabled()) return null;
  const on = profile.analytics_consent === true;

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Help improve Kowe</CardTitle>
      </CardHeader>
      <CardBody className="space-y-3">
        <div className="flex items-start justify-between gap-4">
          <p id="analytics-pref-desc" className="text-sm text-ink/80">
            Lets Kowe record the pages you open, what you click, errors and a replay of your screen, with
            your first name and email. All text on screen is hidden in the replay.
          </p>
          <button
            type="button"
            role="switch"
            aria-checked={on}
            aria-label="Help improve Kowe"
            aria-describedby="analytics-pref-desc"
            disabled={save.isPending}
            onClick={() => save.mutate(!on)}
            className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border-2 border-ink transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-1-ink disabled:opacity-60 ${
              on ? "bg-accent-1" : "bg-paper"
            }`}
          >
            <span
              aria-hidden="true"
              className={`inline-block h-5 w-5 rounded-full border-2 border-ink bg-white transition-transform ${
                on ? "translate-x-5" : "translate-x-0.5"
              }`}
            />
          </button>
        </div>
        <p className="text-xs text-ink/70">
          {on
            ? "On, on every device you sign in to."
            : "Off: Kowe doesn't record what you do. It still counts school activity, such as results published, without your name."}
        </p>
        {save.isError ? (
          <p role="alert" className="text-sm font-medium text-danger-ink">
            {formatApiError(save.error, "Your answer wasn't saved. Try again.")}
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}
