"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { cn } from "@/lib/cn";
import { SETUP_SEEN_KEY, useSchoolSetup } from "./use-school-setup";

/**
 * Dashboard strip while setup isn't finished: progress and a way back in.
 * On the first dashboard visit of a browser session it sends the admin to
 * the checklist instead (decision D4); after that the dashboard stays put.
 */
export function SetupCard() {
  const router = useRouter();
  const setup = useSchoolSetup();
  const data = setup.data;
  const unfinished = Boolean(data && !data.completed_at);

  useEffect(() => {
    if (!unfinished) return;
    try {
      if (window.sessionStorage.getItem(SETUP_SEEN_KEY)) return;
      window.sessionStorage.setItem(SETUP_SEEN_KEY, "1");
    } catch {
      return;
    }
    router.replace("/admin/setup");
  }, [unfinished, router]);

  if (!data || !unfinished) return null;
  const next = data.steps.find((s) => !s.locked && s.state !== "done" && s.state !== "skipped");
  return (
    <section
      aria-label="School setup"
      className="flex flex-col gap-4 rounded-[var(--radius-nb)] border-2 border-ink bg-paper-card p-4 shadow-nb sm:flex-row sm:items-center sm:justify-between sm:p-5"
    >
      <div className="min-w-0 space-y-2">
        <p className="font-bold" style={{ fontFamily: "var(--font-heading)" }}>
          Setup: {data.done} of {data.total} done
        </p>
        <ol className="flex w-56 max-w-full gap-1" aria-hidden="true">
          {data.steps.map((s) => (
            <li
              key={s.key}
              className={cn(
                "h-2 flex-1 rounded-[2px] border border-ink",
                s.state === "done" ? "bg-success" : s.state === "skipped" ? "bg-kraft" : "bg-paper-field",
              )}
            />
          ))}
        </ol>
        {next ? <p className="text-sm text-ink/75">Next: {next.title}. {next.summary}</p> : null}
      </div>
      <Link
        href="/admin/setup"
        className="inline-flex shrink-0 items-center justify-center self-start rounded-[var(--radius-nb-sm)] border-2 border-ink bg-accent-1 px-4 py-2 font-semibold text-paper-card shadow-nb-sm transition-shadow hover:shadow-nb focus-visible:outline-accent-1 sm:self-center"
      >
        Continue setup
      </Link>
    </section>
  );
}
