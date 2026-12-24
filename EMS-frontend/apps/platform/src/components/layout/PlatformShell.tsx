"use client";

import Link from "next/link";
import { AnalyticsConsentPrompt } from "@/components/account/AnalyticsConsentPrompt";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { cn } from "@/lib/cn";
import { logout } from "@/lib/api/auth";
import { fetchPaymentAccounts } from "@/lib/api/platform";
import { useAuth } from "@/lib/auth/auth-provider";
import { KoweMark } from "./KoweMark";
import { ThemeSwitch } from "@/components/ui/theme-switch";

const PLATFORM_NAV = [
  { href: "/", label: "Revenue", match: (p: string) => p === "/" },
  {
    href: "/tenants",
    label: "Tenants",
    match: (p: string) => p.startsWith("/tenants"),
  },
  {
    href: "/bank-accounts",
    label: "Bank accounts",
    match: (p: string) => p.startsWith("/bank-accounts"),
  },
  {
    href: "/webhooks",
    label: "Webhooks",
    match: (p: string) => p.startsWith("/webhooks"),
  },
  {
    href: "/account",
    label: "Account",
    match: (p: string) => p.startsWith("/account"),
  },
] as const;

export function PlatformShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { accessToken, role, ready, displayName } = useAuth();
  const signedIn = ready && Boolean(accessToken) && role === "platform_admin";
  // Shares the page's query key, so approving on that page updates the count.
  const pending = useQuery({
    queryKey: ["platform", "payment-accounts", "pending_approval"],
    queryFn: () => fetchPaymentAccounts({ status: "pending_approval" }),
    enabled: signedIn,
    refetchInterval: 60_000,
  });
  const pendingCount = pending.data?.count ?? 0;

  useEffect(() => {
    if (!ready) return;
    if (!accessToken || role !== "platform_admin") {
      window.location.assign("/login");
    }
  }, [ready, accessToken, role]);

  if (!ready || !accessToken) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-paper text-ink/70">
        Checking session…
      </div>
    );
  }

  async function handleLogout() {
    await logout();
    window.location.assign("/login");
  }

  return (
    <div className="min-h-screen text-ink">
      <header className="border-b border-ink/15 bg-paper">
        {/* Phones: identity + log out on one row, nav scrolls sideways below.
            md and up: everything on one row. */}
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 md:flex-nowrap md:px-8">
          <KoweMark size={28} />
          <div className="min-w-0 flex-1 md:flex-none md:max-w-[14rem]">
            <p className="truncate text-sm font-medium text-ink/80">Platform</p>
            {displayName ? (
              <p className="truncate text-xs text-ink/60">{displayName}</p>
            ) : null}
          </div>
          <ThemeSwitch className="w-36 shrink-0 md:order-last" />
          <Button
            variant="ghost"
            size="sm"
            className="shrink-0 md:order-last"
            onClick={() => void handleLogout()}
          >
            Log out
          </Button>
          <nav
            className="-mx-4 flex w-[calc(100%+2rem)] gap-1 overflow-x-auto px-4 pb-0.5 md:mx-0 md:w-auto md:flex-1 md:justify-end md:overflow-visible md:px-0 md:pb-0"
            aria-label="Platform"
          >
            {PLATFORM_NAV.map((item) => {
              const active = item.match(pathname);
              const count = item.href === "/bank-accounts" ? pendingCount : 0;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[var(--radius-nb-sm)] px-3 py-1.5 text-sm",
                    active
                      ? "bg-paper-tint font-semibold text-ink"
                      : "font-medium text-ink/65 hover:bg-paper-tint/70 hover:text-ink",
                  )}
                  style={{ fontFamily: "var(--font-heading)" }}
                  aria-current={active ? "page" : undefined}
                >
                  {item.label}
                  {count > 0 ? (
                    <span
                      className="inline-flex min-w-5 items-center justify-center rounded-full border border-ink bg-warning px-1.5 text-[11px] font-bold leading-5 text-charcoal"
                      style={{ fontFamily: "var(--font-mono)" }}
                      aria-label={`${count} awaiting approval`}
                    >
                      {count}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6 md:px-8 md:py-8">{children}</main>
      <AnalyticsConsentPrompt />
    </div>
  );
}
