"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { useAnalyticsChoice } from "@/components/account/use-analytics-choice";
import { needsAnalyticsChoice } from "@/lib/analytics";
import { formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

const PRIVACY_URL = process.env.NEXT_PUBLIC_PRIVACY_URL?.trim() || "";

/**
 * Asks once, in the signed-in app, before any analytics run. Closing it
 * without answering counts as no, and it asks again on the next page load.
 *
 * NDPC GAID 2025, Art. 7 and 19: in the middle of the page, not a bottom
 * banner, with declining as easy as allowing. It gives only the purpose: what is collected
 * and who holds it belong in the privacy policy it links to, so the policy must
 * be published before this goes live. When the wording changes, change
 * ANALYTICS_NOTICE_VERSION too.
 */
export function AnalyticsConsentPrompt() {
  const { profile, role } = useAuth();
  const [closed, setClosed] = useState(false);
  const save = useAnalyticsChoice();

  if (!needsAnalyticsChoice(profile)) return null;

  return (
    <Modal
      open={!closed}
      onClose={() => setClosed(true)}
      title="Help improve Kowe"
      footer={
        // Allow leads, but "No thanks" stays a full button of the same size, one click away.
        <div className="grid w-full grid-cols-2 gap-3">
          <Button variant="secondary" onClick={() => save.mutate(false)} disabled={save.isPending}>
            No thanks
          </Button>
          <Button onClick={() => save.mutate(true)} disabled={save.isPending}>
            Allow
          </Button>
        </div>
      }
    >
      <div className="space-y-3 text-sm">
        <p className="text-pretty text-base">
          With your permission, we&apos;d like to see how you use Kowe, so we can find what&apos;s slow or
          confusing and fix it.
        </p>
        <p className="text-ink/75">
          You can change this at any time in {role === "parent" ? "Account" : "your profile"}.
          {PRIVACY_URL ? (
            <>
              {" "}
              <a
                href={PRIVACY_URL}
                target="_blank"
                rel="noopener"
                className="whitespace-nowrap font-semibold text-accent-1-ink underline"
              >
                Privacy policy
              </a>
            </>
          ) : null}
        </p>
        {save.isError ? (
          <p role="alert" className="font-medium text-danger-ink">
            {formatApiError(save.error, "Your answer wasn't saved. Try again.")}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
