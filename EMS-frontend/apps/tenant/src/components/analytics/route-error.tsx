"use client";

import { useEffect } from "react";
import { Button, EmptyState } from "@/components/ui";
import { captureError } from "@/lib/analytics";

/**
 * Shared body for the route-group error.tsx files: reports the error to
 * PostHog once, then offers a retry. Kept quiet (turned-down intensity) so
 * it fits inside the staff and parent shells.
 */
export function RouteError({
  error,
  reset,
  fullScreen = false,
}: {
  error: Error & { digest?: string };
  reset: () => void;
  fullScreen?: boolean;
}) {
  useEffect(() => {
    captureError(error, { digest: error.digest, source: "error_boundary" });
  }, [error]);

  const content = (
    <EmptyState
      headline="Something went wrong"
      body="This page hit an error. We've been told about it. Try again, and if it keeps happening, reload the page."
      aside="Not your fault."
      primaryAction={<Button onClick={() => reset()}>Try again</Button>}
      secondaryAction={
        <Button variant="secondary" onClick={() => window.location.reload()}>
          Reload page
        </Button>
      }
    />
  );

  if (!fullScreen) return <div className="px-4 py-12">{content}</div>;
  return (
    <main className="flex min-h-screen items-center justify-center bg-paper px-4 py-12 text-ink">
      {content}
    </main>
  );
}
