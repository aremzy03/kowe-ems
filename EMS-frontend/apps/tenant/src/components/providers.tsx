"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { captureError } from "@/lib/analytics";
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
  const [queryClient] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({ onError: reportQueryError("query") }),
        mutationCache: new MutationCache({ onError: reportQueryError("mutation") }),
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MockSessionProvider>{children}</MockSessionProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
