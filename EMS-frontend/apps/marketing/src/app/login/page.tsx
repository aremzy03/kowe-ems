import type { Metadata } from "next";
import Link from "next/link";
import { LoginFlow } from "@/components/login/LoginFlow";
import { AnalyticsChoicesButton } from "@/components/AnalyticsConsent";
import { SubpageHeader } from "@/components/SubpageHeader";
import { LOGIN_OPEN, PRIVACY_URL } from "@/lib/site";

export const metadata: Metadata = {
  title: "Log in to your school — Kowe",
  description: "Find your school on Kowe by its address and sign in on your school's own page.",
  alternates: { canonical: "/login" },
  // Not for search until schools can log in.
  robots: LOGIN_OPEN ? undefined : { index: false, follow: false },
};

/**
 * Log in from kowe.app (EMS-Marketing-Login-Playbook.md, Prompt 2). Built into
 * the static export either way; with LOGIN_OPEN off it only says logins open
 * at launch.
 */
export default function LoginPage() {
  return (
    <>
      <SubpageHeader />
      <main id="main" className="mx-auto max-w-[72rem] px-5 pb-20 pt-10 sm:px-8 sm:pt-14">
        {LOGIN_OPEN ? <LoginFlow /> : <LoginClosed />}
      </main>
      <footer className="mx-auto flex max-w-[72rem] flex-wrap gap-x-5 px-5 pb-8 text-sm sm:px-8">
        {PRIVACY_URL && (
          <a href={PRIVACY_URL} className="py-2 underline underline-offset-[3px]">
            Privacy policy
          </a>
        )}
        <AnalyticsChoicesButton />
      </footer>
    </>
  );
}

function LoginClosed() {
  return (
    <div className="max-w-[36rem]">
      <h1 className="text-balance font-heading text-[2.4rem] font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem]">
        School logins open here when Kowe launches
      </h1>
      <p className="mt-4 text-pretty text-lg leading-relaxed">
        Until then, there&apos;s nothing to sign in to. Join the waitlist to hear first when it opens.
      </p>
      <Link
        href="/#waitlist"
        className="nb-interactive mt-8 inline-flex items-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg"
      >
        Join the waitlist
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <path d="M3 9h11M10 4.5 14.5 9 10 13.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </Link>
    </div>
  );
}
