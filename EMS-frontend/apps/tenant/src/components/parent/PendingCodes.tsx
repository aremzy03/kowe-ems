"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch, ApiRequestError } from "@/lib/api/client";
import {
  clearPendingCodes,
  formatCode,
  readPendingCodes,
  savePendingCodes,
} from "@/lib/parent/linking-codes";

type Redeemed = { student_name?: string };
type Outcome = { linked: string[]; failed: string[]; later: boolean };

function joinNames(names: string[]) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
}

/**
 * Links the codes a parent brought from an invite link before signing in
 * (stored by the login page), one at a time, then reports what happened.
 * Renders nothing when there were no codes.
 */
export function PendingCodes() {
  const queryClient = useQueryClient();
  const started = useRef(false);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const codes = readPendingCodes();
    if (codes.length === 0) return;
    clearPendingCodes();
    setBusy(true);
    (async () => {
      const result: Outcome = { linked: [], failed: [], later: false };
      for (let i = 0; i < codes.length; i++) {
        try {
          const data = await apiFetch<Redeemed>("/api/academics/linking-codes/redeem/", {
            method: "POST",
            body: { code: codes[i], relationship_to_student: "guardian" },
            auth: true,
            scope: "tenant",
          });
          result.linked.push(data.student_name || formatCode(codes[i]));
        } catch (err) {
          if (err instanceof ApiRequestError && err.status === 429) {
            // Too many tries this hour: keep the rest for the next visit.
            savePendingCodes(codes.slice(i));
            result.later = true;
            break;
          }
          result.failed.push(codes[i]);
        }
      }
      if (result.linked.length) {
        await queryClient.invalidateQueries({ queryKey: ["academics", "my-students"] });
      }
      setOutcome(result);
      setBusy(false);
    })();
  }, [queryClient]);

  if (busy) {
    return (
      <p role="status" className="text-sm text-ink/70">
        Linking your children…
      </p>
    );
  }
  if (!outcome) return null;

  return (
    <div role="status" className="space-y-3">
      {outcome.linked.length ? (
        <div className="rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-wash-success px-4 py-3">
          <p className="font-semibold text-ink">Linked {joinNames(outcome.linked)}.</p>
        </div>
      ) : null}
      {outcome.failed.length || outcome.later ? (
        <div className="rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-wash-warning px-4 py-3 text-sm">
          {outcome.failed.length ? (
            <p className="text-ink">
              {outcome.failed.length === 1 ? "This code didn't work" : "These codes didn't work"}:{" "}
              <span style={{ fontFamily: "var(--font-mono)" }}>
                {outcome.failed.map(formatCode).join(", ")}
              </span>
              . It may be used or expired. Ask the school for a new one, then{" "}
              <Link href="/link-student" className="font-semibold text-accent-1 underline">
                link a student
              </Link>
              .
            </p>
          ) : null}
          {outcome.later ? (
            <p className="text-ink">
              Some codes are still waiting. Too many tries this hour, so we&apos;ll link them next
              time you open this page.
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
