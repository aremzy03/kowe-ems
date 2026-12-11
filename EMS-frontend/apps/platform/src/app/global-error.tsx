"use client";

import { useEffect } from "react";
import { captureError } from "@/lib/analytics";
import "./globals.css";

/**
 * Last-resort boundary: an error in the root layout itself. It replaces the
 * whole document, so it can't use the app's providers or fonts.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    captureError(error, { digest: error.digest, source: "global_error_boundary" });
  }, [error]);

  return (
    <html lang="en">
      <body className="flex min-h-screen items-center justify-center bg-paper px-4 text-ink">
        <main className="max-w-md rounded-lg border-2 border-ink bg-paper-card p-8 text-center">
          <h1 className="text-2xl font-bold">Kowe hit an error</h1>
          <p className="mt-3">We&apos;ve been told about it. Try again, or reload the page.</p>
          <div className="mt-6 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => reset()}
              className="rounded-lg border-2 border-ink bg-accent-1 px-4 py-2 font-semibold text-white"
            >
              Try again
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-lg border-2 border-ink bg-paper-field px-4 py-2 font-semibold"
            >
              Reload
            </button>
          </div>
        </main>
      </body>
    </html>
  );
}
