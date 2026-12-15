"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { SCHOOL_SETUP_KEY } from "@/components/setup/use-school-setup";
import { captureError } from "@/lib/analytics";
import type { SchoolSetup } from "@/lib/api/academics";
import { ApiRequestError } from "@/lib/api/client";
import { AuthProvider } from "@/lib/auth/auth-provider";
import { MockSessionProvider } from "@/lib/mocks/session-client";

/**
 * React Query catches query and mutation errors, so PostHog's autocapture
 * never sees them. Report the ones the user hit as a failure: the network
 * (fetch threw) and API 5xx. The API reports its own 5xx too, with the same
 * distinct id; these are kept, tagged source 'client', because they show
 * what the user saw. 4xx are expected answers (validation, permissions), so
 * they're skipped. onError runs once, after the retries.
 */
function reportQueryError(kind: "query" | "mutation") {
  return (error: unknown) => {
    if (error instanceof ApiRequestError) {
      if (error.status < 500) return;
      captureError(error, { source: "client", kind, status: error.status });
      return;
    }
    // A cancelled request (navigation, unmount) is not a failure.
    if (error instanceof DOMException && error.name === "AbortError") return;
    if (error instanceof TypeError) {
      captureError(error, { source: "client", kind, status: 0 });
    }
  };
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(() => {
    const client: QueryClient = new QueryClient({
      queryCache: new QueryCache({ onError: reportQueryError("query") }),
      mutationCache: new MutationCache({
        onError: reportQueryError("mutation"),
        // Setup steps are worked out from the school's data, so any save can
        // finish one. While setup is open, refetch the checklist after every
        // save so the step banner notices; only mounted observers refetch,
        // and only admins ever load it.
        onSuccess: () => {
          const setup = client.getQueryData<SchoolSetup>(SCHOOL_SETUP_KEY);
          if (!setup || setup.completed_at) return;
          void client.invalidateQueries({ queryKey: SCHOOL_SETUP_KEY });
        },
      }),
      defaultOptions: {
        queries: {
          staleTime: 30_000,
          retry: 1,
          refetchOnWindowFocus: false,
        },
      },
    });
    return client;
  });

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MockSessionProvider>{children}</MockSessionProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
