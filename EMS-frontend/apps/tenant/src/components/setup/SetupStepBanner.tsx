"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { buttonClass } from "@/components/ui";
import { SETUP_SEGMENT, useSchoolSetup } from "@/components/setup/use-school-setup";
import type { SchoolSetup, SetupGap, SetupStep, SetupStepKey } from "@/lib/api/academics";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";

/**
 * Pages that do each setup step's work. A step's own `href` changes with its
 * state (import first, then enrollment), so every page it can send the admin
 * to is listed here.
 */
const STEP_PAGES: Record<SetupStepKey, string[]> = {
  profile: ["/admin/school"],
  school_year: ["/admin/academics"],
  students: ["/admin/students/import", "/admin/enrollment", "/admin/students"],
  staff: ["/admin/staff/import", "/admin/staff", "/admin/assignments"],
  fees: ["/admin/fee-structures", "/admin/payment-account"],
  parents: ["/admin/setup/parents"],
};

/** Names for the pages a step can point to, for "Continue on …". */
const PAGE_NAMES: Record<string, string> = {
  "/admin/school": "School profile",
  "/admin/academics": "Academics",
  "/admin/students/import": "Import students",
  "/admin/enrollment": "Enrollment",
  "/admin/students": "Students",
  "/admin/staff/import": "Import staff",
  "/admin/staff": "Staff",
  "/admin/assignments": "Assignments",
  "/admin/fee-structures": "Fee structures",
  "/admin/payment-account": "Payment account",
  "/admin/setup/parents": "Invite parents",
};

function stepForPath(pathname: string): SetupStepKey | undefined {
  return (Object.keys(STEP_PAGES) as SetupStepKey[]).find((key) =>
    STEP_PAGES[key].includes(pathname),
  );
}

function isOpen(step: SetupStep) {
  return !step.locked && step.state !== "done" && step.state !== "skipped";
}

/** The next open step after this one, wrapping round to any skipped over earlier. */
function nextAfter(data: SchoolSetup, key: SetupStepKey) {
  const at = data.steps.findIndex((s) => s.key === key);
  const after = data.steps.slice(at + 1).find(isOpen);
  return after ?? data.steps.slice(0, at).find(isOpen);
}

function ArrowIcon() {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" className="shrink-0">
      <path
        d="M4 10h11m-4.5-4.5L15 10l-4.5 4.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" className="shrink-0">
      <path
        d="M4.5 10.5l3.5 3.5 7.5-8"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.25"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

const LINK =
  "inline-flex min-h-11 items-center font-semibold text-accent-1-ink underline underline-offset-4 hover:no-underline";

function Strip({ data, current }: { data: SchoolSetup; current: SetupStepKey }) {
  return (
    <ol className="flex w-36 gap-1" aria-hidden="true">
      {data.steps.map((s) => (
        <li
          key={s.key}
          className={cn(
            "h-2 flex-1 rounded-[2px] border border-ink",
            s.key === current && isOpen(s) ? "bg-accent-1" : SETUP_SEGMENT[s.state],
          )}
        />
      ))}
    </ol>
  );
}

function Gaps({ gaps }: { gaps: SetupGap[] }) {
  if (!gaps.length) return null;
  return (
    <dl className="space-y-2 text-sm">
      {gaps.map((gap) => (
        <div key={gap.label} className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <dt className="font-semibold">{gap.label}:</dt>
          <dd className="min-w-0">
            <ul className="inline">
              {gap.items.map((item, i) => {
                const id = gap.ids?.[i];
                const last = i === gap.items.length - 1 && !gap.more;
                return (
                  <li key={`${item}-${i}`} className="inline">
                    {id ? (
                      <Link
                        href={`/admin/enrollment?student=${encodeURIComponent(id)}`}
                        className="text-accent-1-ink underline underline-offset-4 hover:no-underline"
                      >
                        {item}
                        <span className="sr-only">: place in a class</span>
                      </Link>
                    ) : (
                      item
                    )}
                    {last ? "" : ", "}
                  </li>
                );
              })}
              {gap.more ? <li className="inline text-ink/75">and {gap.more} more</li> : null}
            </ul>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * Shown above a setup step's page while the school is still being set up:
 * which step this is, what it still needs, and, once the page's saves finish
 * the step, a button straight to the next one. Saves refetch the checklist
 * (see the MutationCache in providers.tsx), so the banner notices on its own.
 */
export function SetupStepBanner() {
  const pathname = usePathname();
  const key = stepForPath(pathname);
  const setup = useSchoolSetup(Boolean(key));
  const data = setup.data;
  const step = key ? data?.steps.find((s) => s.key === key) : undefined;

  // Remember the state we first saw on this page, so a step finished here
  // (not one that was already done) gets the hand-off card.
  const seen = useRef<{ path: string; state: string } | null>(null);
  const [finishedHere, setFinishedHere] = useState(false);
  useEffect(() => {
    if (!step) return;
    if (seen.current?.path !== pathname) {
      seen.current = { path: pathname, state: step.state };
      setFinishedHere(false);
      return;
    }
    if (seen.current.state !== "done" && step.state === "done") {
      setFinishedHere(true);
      track("setup_step_finished_in_page", { step: step.key });
    }
    seen.current.state = step.state;
  }, [pathname, step]);

  if (!key || !data || !step || data.completed_at || step.locked) return null;

  const index = data.steps.findIndex((s) => s.key === key);
  const number = `Step ${index + 1} of ${data.total}`;
  const next = nextAfter(data, key);
  const closed = step.state === "done" || step.state === "skipped";
  const elsewhere = !closed && step.href !== pathname;

  const nextLink = next ? (
    <Link
      href={next.href}
      onClick={() => track("setup_next_step", { from: key, to: next.key })}
      className={buttonClass({ size: "sm" })}
    >
      Next: {next.title}
      <ArrowIcon />
    </Link>
  ) : data.can_finish ? (
    <Link href="/admin/setup" className={buttonClass({ size: "sm" })}>
      Finish setup
      <ArrowIcon />
    </Link>
  ) : null;

  return (
    <>
      <section
        aria-labelledby="setup-step-banner"
        className={cn(
          "mb-6 flex flex-col gap-4 rounded-[var(--radius-nb)] border-2 border-ink p-4 sm:p-5 lg:flex-row lg:items-start lg:justify-between",
          step.state === "done" ? "bg-wash-success" : "bg-paper-card shadow-nb-sm",
        )}
      >
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Strip data={data} current={key} />
            <h2 id="setup-step-banner" className="font-heading text-lg font-bold tracking-tight">
              {step.state === "done" ? (
                <span className="inline-flex items-center gap-1.5">
                  <CheckIcon />
                  {number} done: {step.title}
                </span>
              ) : step.state === "skipped" ? (
                <>
                  {number} skipped: {step.title}
                </>
              ) : (
                <>
                  Setup {number.toLowerCase()}: {step.title}
                </>
              )}
            </h2>
          </div>
          <p className="max-w-[70ch] text-ink/85">{step.summary}</p>
          {closed ? null : <Gaps gaps={step.gaps} />}
          {step.state === "waiting" && next ? (
            <p className="text-sm text-ink/75">You don&apos;t need to wait here. Carry on with the next step.</p>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 lg:flex-col lg:items-end">
          {elsewhere ? (
            <Link href={step.href} className={buttonClass({ size: "sm" })}>
              Continue on {PAGE_NAMES[step.href] ?? "the next page"}
              <ArrowIcon />
            </Link>
          ) : null}
          {closed || step.state === "waiting" ? nextLink : null}
          <Link href="/admin/setup" className={LINK}>
            Back to checklist
          </Link>
        </div>
      </section>

      <div aria-live="polite" className="sr-only">
        {finishedHere ? `${step.title} is done.${next ? ` Next: ${next.title}.` : ""}` : ""}
      </div>
      {finishedHere ? (
        <HandOff title={step.title} next={nextLink} onClose={() => setFinishedHere(false)} />
      ) : null}
    </>
  );
}

/**
 * The step was finished on this page, maybe far down a long form. Pinned to
 * the corner so the next step is in reach without scrolling back up.
 */
function HandOff({
  title,
  next,
  onClose,
}: {
  title: string;
  next: ReactNode;
  onClose: () => void;
}) {
  return (
    <div className="setup-handoff fixed inset-x-4 bottom-4 z-30 flex flex-col gap-3 rounded-[var(--radius-nb)] border-2 border-ink bg-wash-success p-4 shadow-nb sm:inset-x-auto sm:right-6 sm:bottom-6 sm:max-w-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="flex items-center gap-1.5 font-heading font-bold">
          <CheckIcon />
          {title} is done
        </p>
        <button
          type="button"
          onClick={onClose}
          className="-m-2 inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--radius-nb-sm)] text-ink/75 hover:text-ink"
          aria-label="Close"
        >
          <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
            <path d="M5 5l10 10M15 5L5 15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
      </div>
      {next ?? (
        <Link href="/admin/setup" className={LINK}>
          Back to checklist
        </Link>
      )}
    </div>
  );
}
