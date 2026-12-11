"use client";

import { RouteError } from "@/components/analytics/route-error";

export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <RouteError error={error} reset={reset} fullScreen />;
}
