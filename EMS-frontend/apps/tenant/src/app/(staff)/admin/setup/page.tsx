"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, PageHeader, type BadgeVariant } from "@/components/ui";
import { SCHOOL_SETUP_KEY, SETUP_SEEN_KEY, useSchoolSetup } from "@/components/setup/use-school-setup";
import {
  schoolSetupApi,
  type SchoolSetup,
  type SetupStep,
  type SetupStepState,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { track } from "@/lib/analytics";
import { useAppSession } from "@/lib/auth/use-app-session";
import { cn } from "@/lib/cn";

const STATE: Record<SetupStepState, { label: string; variant: BadgeVariant }> = {
  done: { label: "Done", variant: "success" },
  in_progress: { label: "In progress", variant: "info" },
  not_started: { label: "Not started", variant: "default" },
  waiting: { label: "Waiting", variant: "warning" },
  skipped: { label: "Skipped", variant: "default" },
};

/** Fill for each segment of the progress strip. */
const SEGMENT: Record<SetupStepState, string> = {
  done: "bg-success",
  in_progress: "bg-accent-1/45",
  waiting: "bg-warning",
  skipped: "bg-kraft",
  not_started: "bg-paper-field",
};

function actionLabel(step: SetupStep) {
  if (step.state === "done") return "Review";
  if (step.state === "in_progress" || step.state === "waiting") return "Continue";
  return "Start";
}

function isOpen(step: SetupStep) {
  return step.state !== "done" && step.state !== "skipped";
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
      <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function StepNumber({ step, index, current }: { step: SetupStep; index: number; current: boolean }) {
  const done = step.state === "done";
  return (
    <span
      className={cn(
        "flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-nb-sm)] border text-lg font-bold",
        done && "border-ink bg-success text-paper-card",
        !done && current && "border-ink bg-accent-1 text-paper-card shadow-nb-sm",
        !done && !current && "border-ink/40 bg-paper-field text-ink/70",
      )}
      style={{ fontFamily: "var(--font-heading)" }}
    >
      {done ? <CheckIcon /> : index + 1}
      <span className="sr-only">{done ? `Step ${index + 1}, done` : ""}</span>
    </span>
  );
}

function Progress({ setup }: { setup: SchoolSetup }) {
  const skipped = setup.steps.filter((s) => s.state === "skipped").length;
  return (
    <div className="space-y-2">
      <p className="text-sm">
        <b className="text-base" style={{ fontFamily: "var(--font-heading)" }}>
          {setup.done} of {setup.total} done
        </b>
        {skipped ? <span className="text-ink/70"> · {skipped} skipped</span> : null}
      </p>
      <ol className="flex gap-1.5" aria-hidden="true">
        {setup.steps.map((s) => (
          <li
            key={s.key}
            title={`${s.title}: ${STATE[s.state].label}`}
            className={cn("h-3 flex-1 rounded-[3px] border border-ink", SEGMENT[s.state])}
          />
        ))}
      </ol>
    </div>
  );
}

function StepRow({
  step,
  index,
  current,
  onSkip,
  skipping,
}: {
  step: SetupStep;
  index: number;
  current: boolean;
  onSkip: (step: SetupStep) => void;
  skipping: boolean;
}) {
  const { label, variant } = STATE[step.state];
  return (
    <li
      className={cn(
        "grid grid-cols-[auto_1fr] gap-x-4 gap-y-3 rounded-[var(--radius-nb)] p-4 sm:grid-cols-[auto_1fr_auto] sm:gap-x-5 sm:p-5",
        current ? "border-2 border-ink bg-paper-card shadow-nb" : "border border-transparent",
        step.locked && "opacity-60",
      )}
      aria-current={current ? "step" : undefined}
    >
      <StepNumber step={step} index={index} current={current} />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2
            className={cn("font-bold tracking-tight", current ? "text-xl" : "text-lg")}
            style={{ fontFamily: "var(--font-heading)" }}
          >
            {step.title}
          </h2>
          {step.locked ? null : <Badge variant={variant}>{label}</Badge>}
        </div>
        <p className={cn("max-w-[65ch]", current ? "text-ink" : "text-ink/75")}>{step.summary}</p>
      </div>
      {step.locked ? null : (
        <div className="col-start-2 flex flex-wrap items-center gap-x-4 gap-y-2 sm:col-start-3 sm:row-start-1 sm:flex-col sm:items-end">
          <Link
            href={step.href}
            onClick={() => track("setup_step_opened", { step: step.key })}
            className={cn(
              "font-semibold focus-visible:outline-accent-1",
              step.state === "done"
                ? "py-2 text-accent-1 underline underline-offset-4 hover:no-underline"
                : "inline-flex items-center justify-center rounded-[var(--radius-nb-sm)] border-2 border-ink px-4 py-2 transition-shadow",
              step.state !== "done" && current && "bg-accent-1 text-paper-card shadow-nb hover:shadow-nb-lg",
              step.state !== "done" && !current && "bg-paper-card text-ink shadow-nb-sm hover:shadow-nb",
            )}
          >
            {actionLabel(step)}
            <span className="sr-only">: {step.title}</span>
          </Link>
          {step.can_skip && step.state !== "done" ? (
            <button
              type="button"
              onClick={() => onSkip(step)}
              disabled={skipping}
              className="text-sm text-ink/75 underline underline-offset-4 hover:text-ink disabled:opacity-50"
            >
              {step.state === "skipped" ? "Undo skip" : "Skip for now"}
            </button>
          ) : null}
        </div>
      )}
    </li>
  );
}

export default function SchoolSetupPage() {
  const { schoolName } = useAppSession();
  const queryClient = useQueryClient();
  const setup = useSchoolSetup();

  // Coming here counts as having seen the checklist this session (D4).
  useEffect(() => {
    try {
      window.sessionStorage.setItem(SETUP_SEEN_KEY, "1");
    } catch {
      /* private mode: the dashboard just won't redirect */
    }
  }, []);

  const save = (data: SchoolSetup) => {
    queryClient.setQueryData(SCHOOL_SETUP_KEY, data);
  };
  const skip = useMutation({
    mutationFn: (step: SetupStep) => schoolSetupApi.skip(step.key, step.state !== "skipped"),
    onSuccess: save,
  });
  const finish = useMutation({ mutationFn: schoolSetupApi.finish, onSuccess: save });
  const reopen = useMutation({ mutationFn: schoolSetupApi.reopen, onSuccess: save });
  const actionError = skip.error ?? finish.error ?? reopen.error;

  const data = setup.data;
  const current = data?.steps.find((s) => isOpen(s) && !s.locked);
  const finished = Boolean(data?.completed_at);

  return (
    <div className="mx-auto max-w-4xl space-y-8">
      <PageHeader
        title={`Set up ${schoolName}`}
        description="Work through these in order. You can leave and come back; each step updates as you go."
      />

      {setup.isLoading ? <p className="text-ink/70">Loading the checklist…</p> : null}
      {setup.error ? (
        <EmptyState
          headline="Couldn't load the checklist"
          body={formatApiError(setup.error, "Try again in a moment.")}
        />
      ) : null}

      {data ? (
        <>
          {finished ? (
            <div className="flex flex-col gap-3 rounded-[var(--radius-nb)] border-2 border-ink bg-wash-success p-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                  Setup is finished
                </p>
                <p className="text-sm text-ink/80">
                  Finished on{" "}
                  {new Date(data.completed_at!).toLocaleDateString("en-NG", {
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                  })}
                  . The steps below still update, so you can come back to check anything.
                </p>
              </div>
              <div className="flex shrink-0 gap-2">
                <Link href="/admin">
                  <Button size="sm">Go to dashboard</Button>
                </Link>
                <Button size="sm" variant="ghost" onClick={() => reopen.mutate()} disabled={reopen.isPending}>
                  Reopen checklist
                </Button>
              </div>
            </div>
          ) : (
            <Progress setup={data} />
          )}

          <ol className="space-y-2">
            {data.steps.map((step, index) => (
              <StepRow
                key={step.key}
                step={step}
                index={index}
                current={!finished && step.key === current?.key}
                onSkip={(s) => skip.mutate(s)}
                skipping={skip.isPending}
              />
            ))}
          </ol>

          {actionError ? (
            <p role="alert" className="text-danger">
              {formatApiError(actionError, "That didn't work. Try again.")}
            </p>
          ) : null}

          {!finished ? (
            <div className="flex flex-col gap-3 border-t border-rule pt-6 sm:flex-row sm:items-center sm:justify-between">
              <p className="max-w-[60ch] text-sm text-ink/75">
                {data.can_finish
                  ? "Every step is done or skipped. Finish setup to hide this checklist from the dashboard. You can reopen it any time."
                  : "Finish setup becomes available once every step is done or skipped."}
              </p>
              <Button onClick={() => finish.mutate()} disabled={!data.can_finish || finish.isPending}>
                {finish.isPending ? "Finishing…" : "Finish setup"}
              </Button>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
