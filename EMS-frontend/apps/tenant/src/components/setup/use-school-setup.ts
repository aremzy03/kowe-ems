"use client";

import { useQuery } from "@tanstack/react-query";
import { schoolSetupApi, type SchoolSetup, type SetupStepState } from "@/lib/api/academics";

export const SCHOOL_SETUP_KEY = ["academics", "setup"] as const;

/** Set once per browser session after the admin has been shown the checklist. */
export const SETUP_SEEN_KEY = "kowe.setup.seen";

/**
 * The setup checklist for admins. Step states come from data that many pages
 * change (imports, fees, the payment account), so it always refetches when a
 * component using it mounts instead of relying on every mutation to
 * invalidate it.
 */
export function useSchoolSetup(enabled = true) {
  return useQuery({
    queryKey: SCHOOL_SETUP_KEY,
    queryFn: schoolSetupApi.get,
    enabled,
    refetchOnMount: "always",
  });
}

/** The step the dashboard points to next, or undefined once setup is finished. */
export function nextSetupStep(data: SchoolSetup | undefined) {
  if (!data || data.completed_at) return undefined;
  return data.steps.find((s) => !s.locked && s.state !== "done" && s.state !== "skipped");
}

/** Fill for each segment of a setup progress strip, the same everywhere it appears. */
export const SETUP_SEGMENT: Record<SetupStepState, string> = {
  done: "bg-success",
  in_progress: "bg-accent-1/45",
  waiting: "bg-warning",
  skipped: "bg-kraft",
  not_started: "bg-paper-field",
};
