"use client";

import { useMutation } from "@tanstack/react-query";
import { saveAnalyticsConsent } from "@/lib/api/auth";
import { useAuth } from "@/lib/auth/auth-provider";

/** Save the choice on the account, then start or stop analytics to match. */
export function useAnalyticsChoice() {
  const { profile, applyProfile } = useAuth();
  return useMutation({
    mutationFn: saveAnalyticsConsent,
    onSuccess: (saved) => {
      if (profile) applyProfile({ ...profile, ...saved });
    },
  });
}
