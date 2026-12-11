"use client";

import { RouteError } from "@/components/analytics/route-error";

// Sign-in, 2FA and password pages sit outside the (app) shell.
export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <RouteError error={error} reset={reset} fullScreen />;
}
