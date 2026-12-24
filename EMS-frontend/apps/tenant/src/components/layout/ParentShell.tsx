"use client";

import Link from "next/link";
import { AnalyticsConsentPrompt } from "@/components/account/AnalyticsConsentPrompt";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { useAppSession } from "@/lib/auth/use-app-session";
import { ChildSwitcher } from "./ChildSwitcher";
import { KoweMark } from "./KoweMark";
import { StaffNavIcon } from "./StaffNavIcon";

const PARENT_TABS = [
  { href: "/parent", label: "Home", match: (p: string) => p === "/parent" },
  {
    href: "/parent/results",
    label: "Results",
    match: (p: string) => p.startsWith("/parent/results"),
  },
  {
    href: "/parent/attendance",
    label: "Attendance",
    match: (p: string) => p.startsWith("/parent/attendance"),
  },
  {
    href: "/parent/fees",
    label: "Fees",
    match: (p: string) => p.startsWith("/parent/fees"),
  },
  {
    href: "/parent/more",
    label: "More",
    // Linked students, account, timetable, calendar and notices live under More.
    match: (p: string) =>
      ["/parent/more", "/parent/students", "/parent/account", "/parent/timetable", "/parent/calendar", "/parent/announcements"].some(
        (prefix) => p.startsWith(prefix),
      ),
  },
] as const;

/** The pay flow is about the invoices already chosen; switching child there changes nothing. */
const NO_CHILD_SWITCHER = ["/parent/fees/pay", "/parent/fees/result", "/parent/account", "/parent/more"];

type ParentShellProps = {
  children: ReactNode;
};

export function ParentShell({ children }: ParentShellProps) {
  const pathname = usePathname();
  const { displayName, schoolName, logout } = useAppSession();

  function handleLogout() {
    void logout();
  }

  return (
    <div className="flex min-h-screen flex-col text-ink">
      <header className="border-b border-ink/15 bg-paper">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-3 md:px-6">
          <KoweMark size={28} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-ink/80">{schoolName}</p>
          </div>
          <Link
            href="/parent/account"
            className="inline-flex size-11 items-center justify-center rounded-full border border-ink/25 dark:border-ink/40 bg-paper-card font-heading text-sm font-bold"
            aria-label="Your account"
          >
            {(displayName ?? "P").charAt(0)}
          </Link>
        </div>

        <nav
          className="mx-auto hidden max-w-5xl items-center gap-1 px-4 pb-2 md:px-6 lg:flex"
          aria-label="Parent"
        >
          {PARENT_TABS.map((tab) => {
            const active = tab.match(pathname);
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={cn(
                  "rounded-[var(--radius-nb-sm)] px-3 py-2 font-heading text-sm",
                  active
                    ? "bg-paper-tint font-semibold text-ink shadow-[inset_0_-3px_0_0_var(--color-ink)]"
                    : "font-medium text-ink/70 hover:bg-paper-tint/70 hover:text-ink",
                )}
                aria-current={active ? "page" : undefined}
              >
                {tab.label}
              </Link>
            );
          })}
          <button
            type="button"
            onClick={handleLogout}
            className="ml-auto px-3 py-2 font-heading text-sm font-medium text-ink/70 hover:text-ink"
          >
            Log out
          </button>
        </nav>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 md:px-6 md:py-8">
        {NO_CHILD_SWITCHER.some((prefix) => pathname.startsWith(prefix)) ? null : (
          <ChildSwitcher className="mb-6" />
        )}
        {children}
      </main>

      <nav
        className="sticky bottom-0 z-30 border-t border-ink/15 bg-paper lg:hidden"
        aria-label="Parent mobile"
      >
        {/* Five tabs fit a 360px phone; the bottom padding clears the iPhone home bar. */}
        <div className="mx-auto grid max-w-5xl grid-cols-5 gap-0.5 px-1 pt-1.5 pb-[max(0.375rem,env(safe-area-inset-bottom))]">
          {PARENT_TABS.map((tab) => {
            const active = tab.match(pathname);
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={cn(
                  "flex min-h-12 min-w-0 flex-col items-center justify-center gap-0.5 rounded-[var(--radius-nb-sm)] font-heading text-xs tracking-tight",
                  active
                    ? "bg-paper-tint font-semibold text-ink shadow-[inset_0_3px_0_0_var(--color-ink)]"
                    : "font-medium text-ink/70",
                )}
                aria-current={active ? "page" : undefined}
              >
                <StaffNavIcon href={tab.href} className="size-5 shrink-0" />
                <span className="max-w-full truncate">{tab.label}</span>
              </Link>
            );
          })}
        </div>
      </nav>
      <AnalyticsConsentPrompt />
    </div>
  );
}
