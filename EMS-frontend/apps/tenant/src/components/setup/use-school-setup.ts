"use client";

import { useQuery } from "@tanstack/react-query";
import { schoolSetupApi } from "@/lib/api/academics";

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
