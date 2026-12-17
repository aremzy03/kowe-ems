"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import { AuthShell } from "@/components/layout/AuthShell";
import { handoff, startSignupSession } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { rememberWelcome } from "@/lib/auth/welcome";

/**
 * Landing for a new school owner sent from kowe.app/start with a one-time
 * ticket (EMS-Self-Serve-Signup-Playbook.md, Prompt 5). Spends the ticket,
 * then goes where any sign-in would: 2FA setup for an admin who needs it,
 * else /admin (which opens the setup checklist on a first visit). A refused
 * ticket sends the owner to sign in with their email filled in.
 */
export default function WelcomePage() {
  const router = useRouter();
  const { setSession } = useAuth();
  // A ticket works once; React's dev double-run must not spend it twice.
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    const ticket = new URLSearchParams(window.location.search).get("ticket") ?? "";
    // Keep the ticket out of history and out of anything that reads the URL.
    window.history.replaceState(null, "", "/welcome");

    const toLogin = (email?: unknown) => {
      const qs = new URLSearchParams({ continue: "1" });
      if (typeof email === "string" && email) qs.set("email", email);
      router.replace(`/login?${qs}`);
    };

    if (!ticket) {
      toLogin();
      return;
    }

    (async () => {
      try {
        const session = await handoff(ticket);
        const next = startSignupSession(session, setSession);
        // 2FA setup greets the owner by the school's name.
        if (next?.startsWith("/2fa")) rememberWelcome(session.school_name);
        if (next) router.replace(next);
        else toLogin();
      } catch (err) {
        const data = err instanceof ApiRequestError ? (err.data as { email?: unknown } | null) : null;
        toLogin(data?.email);
      }
    })();
  }, [router, setSession]);

  return (
    <AuthShell>
      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg sm:p-8">
        <h1
          className="text-3xl font-bold text-balance"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Opening your school
        </h1>
        <p className="mt-2 text-ink/75" role="status" aria-live="polite">
          Signing you in. This takes a moment.
        </p>
        <div
          aria-hidden="true"
          className="mt-6 h-2 overflow-hidden rounded-full border-[1.5px] border-ink bg-paper-field"
        >
          <div className="welcome-fill h-full bg-accent-1" />
        </div>
      </div>
    </AuthShell>
  );
}
