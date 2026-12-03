"use client";

import Link from "next/link";
import { EmptyState, Button } from "@/components/ui";
import { ROLE_HOME } from "@/lib/api/auth";
import { useAppSession } from "@/lib/auth/use-app-session";

export default function ForbiddenPage() {
  const { role } = useAppSession();
  // Platform admins live in apps/platform, so they get no in-app home here.
  const home = role && role !== "platform_admin" ? ROLE_HOME[role] : null;

  return (
    <main
      className="flex min-h-screen items-center justify-center bg-paper px-4 py-12 text-ink"
      style={{
        backgroundImage:
          "radial-gradient(circle at 1px 1px, color-mix(in srgb, var(--color-ink) 8%, transparent) 1px, transparent 0)",
        backgroundSize: "12px 12px",
      }}
    >
      <EmptyState
        headline="You can't open this page"
        body="Your account doesn't have access to this part of the school app. If you need it, ask a school admin."
        aside="Wrong door — try another path."
        primaryAction={
          home ? (
            <Link href={home}>
              <Button>Go to my dashboard</Button>
            </Link>
          ) : (
            <Link href="/login">
              <Button>Sign in</Button>
            </Link>
          )
        }
        secondaryAction={
          home ? (
            <Link href="/login">
              <Button variant="secondary">Sign in with another account</Button>
            </Link>
          ) : undefined
        }
      />
    </main>
  );
}
