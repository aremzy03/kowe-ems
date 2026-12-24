"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import {
  ANALYTICS_AVAILABLE,
  readAnalyticsChoice,
  saveAnalyticsChoice,
  startAnalytics,
} from "@/lib/analytics";
import { PRIVACY_URL } from "@/lib/site";

const OPEN_EVENT = "kowe:analytics-choices";

/**
 * Asks before any analytics run on kowe.app. Closing it with Esc counts as no,
 * and it asks again on the next page load.
 *
 * NDPC GAID 2025, Art. 7 and 19: in the middle of the page, not a bottom
 * banner, with declining as easy as allowing and a way to change the answer later
 * (AnalyticsChoicesButton). It gives only the purpose; the details belong in
 * the privacy policy it links to. When the wording changes, change NOTICE_VERSION in
 * lib/analytics.ts.
 */
export function AnalyticsConsent() {
  const dialog = useRef<HTMLDialogElement>(null);
  // Never over the policy it links to, or the Terms people are asked to agree to.
  const readingPolicy = /^\/(privacy|terms)/.test(usePathname());

  useEffect(() => {
    if (!ANALYTICS_AVAILABLE) return;
    const open = () => {
      if (!dialog.current || dialog.current.open) return;
      dialog.current.showModal();
      // The browser focuses the first button, whose ring would favour it.
      dialog.current.focus();
    };
    const choice = readAnalyticsChoice();
    if (choice) startAnalytics();
    else if (choice === null && !readingPolicy) open();
    window.addEventListener(OPEN_EVENT, open);
    return () => window.removeEventListener(OPEN_EVENT, open);
  }, [readingPolicy]);

  if (!ANALYTICS_AVAILABLE) return null;

  function answer(granted: boolean) {
    saveAnalyticsChoice(granted);
    dialog.current?.close();
  }

  // Allow leads, but "No thanks" stays a full button of the same size, one click away.
  const button =
    "nb-interactive rounded-nb border-2 border-ink px-4 py-3 font-heading font-bold shadow-nb hover:shadow-nb-lg";

  return (
    <dialog
      ref={dialog}
      tabIndex={-1}
      aria-labelledby="analytics-consent-title"
      className="m-auto max-h-[90dvh] w-[min(100%-2rem,28rem)] overflow-auto rounded-nb-lg border-[3px] border-ink bg-paper-card p-5 text-ink shadow-nb-xl outline-none backdrop:bg-ink/50 sm:p-6"
    >
      <h2 id="analytics-consent-title" className="text-balance font-heading text-2xl font-bold">
        Help improve Kowe
      </h2>
      <div className="mt-3 space-y-3">
        <p>
          With your permission, we&apos;d like to see how you use this site, so we can make it clearer and
          easier to use.
        </p>
        <p className="text-sm text-ink/75">
          You can change this at any time under &ldquo;Analytics choices&rdquo; at the bottom of the page.
          {PRIVACY_URL ? (
            <>
              {" "}
              <a href={PRIVACY_URL} className="whitespace-nowrap font-medium underline decoration-accent-1 decoration-2">
                Privacy policy
              </a>
            </>
          ) : null}
        </p>
      </div>
      <div className="mt-5 grid grid-cols-2 gap-3">
        <button type="button" className={`${button} bg-paper-field`} onClick={() => answer(false)}>
          No thanks
        </button>
        <button type="button" className={`${button} bg-accent-1 text-white`} onClick={() => answer(true)}>
          Allow
        </button>
      </div>
    </dialog>
  );
}

/** Reopens the prompt. Hidden when analytics is off for this build. */
export function AnalyticsChoicesButton({ className = "" }: { className?: string }) {
  if (!ANALYTICS_AVAILABLE) return null;
  return (
    <button
      type="button"
      onClick={() => window.dispatchEvent(new Event(OPEN_EVENT))}
      className={`cursor-pointer py-2 underline underline-offset-[3px] ${className}`}
    >
      Analytics choices
    </button>
  );
}
