"use client";

import { useEffect, useState } from "react";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui";
import { hasOptedOut, isAnalyticsEnabled, setAnalyticsOptOut } from "@/lib/analytics";

/**
 * "Help improve Kowe": browser analytics on or off (playbook Prompt 8, D2).
 * Off stops every browser event and session replay from this browser.
 *
 * It doesn't stop server events (results published, payment received, …).
 * Those record what the school did, not how someone browsed, and the school
 * needs them whatever one person chooses.
 *
 * Hidden when PostHog is off (no NEXT_PUBLIC_POSTHOG_KEY).
 */
export function AnalyticsPreferenceCard() {
  // null until mounted: the choice lives in localStorage.
  const [on, setOn] = useState<boolean | null>(null);

  useEffect(() => {
    if (isAnalyticsEnabled()) setOn(!hasOptedOut());
  }, []);

  if (on === null) return null;

  function toggle() {
    const next = !on;
    setAnalyticsOptOut(!next);
    setOn(next);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Help improve Kowe</CardTitle>
      </CardHeader>
      <CardBody className="space-y-3">
        <div className="flex items-start justify-between gap-4">
          <p id="analytics-pref-desc" className="text-sm text-ink/80">
            Kowe records how the app is used, including your email so we can follow up on a problem.
            Student details stay hidden. Turning this off applies to this browser.
          </p>
          <button
            type="button"
            role="switch"
            aria-checked={on}
            aria-label="Help improve Kowe"
            aria-describedby="analytics-pref-desc"
            onClick={toggle}
            className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border-2 border-ink transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-1-ink ${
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
        <p className="text-xs text-ink/70">{on ? "On" : "Off: nothing is recorded from this browser."}</p>
      </CardBody>
    </Card>
  );
}
