import type { Metadata } from "next";
import Link from "next/link";
import { AnalyticsChoicesButton } from "@/components/AnalyticsConsent";
import { SubpageHeader } from "@/components/SubpageHeader";
import { StartFlow } from "@/components/signup/StartFlow";
import { SIGNUP_OPEN, PRIVACY_URL } from "@/lib/site";

export const metadata: Metadata = {
  title: "Create your school — Kowe",
  description: "Create your school on Kowe in about three minutes: confirm your email, name your school and choose its web address.",
  alternates: { canonical: "/start" },
  // Not for search until sign-up is open.
  robots: SIGNUP_OPEN ? undefined : { index: false, follow: false },
};

/**
 * Self-serve school sign-up (EMS-Self-Serve-Signup-Playbook.md, Prompt 6).
 * Built into the static export either way; with NEXT_PUBLIC_SIGNUP_OPEN off
 * it only says sign-up isn't open yet.
 */
export default function StartPage() {
  return (
    <>
      <SubpageHeader />
      <main id="main" className="mx-auto max-w-[72rem] px-5 pb-20 pt-10 sm:px-8 sm:pt-14">
        {SIGNUP_OPEN ? <StartFlow /> : <SignupClosed />}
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

function SignupClosed() {
  return (
    <div className="max-w-[36rem]">
      <h1 className="text-balance font-heading text-[2.4rem] font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem]">
        Kowe isn&apos;t open for sign-up yet
      </h1>
      <p className="mt-4 text-pretty text-lg leading-relaxed">
        Schools on the waitlist hear first when it opens, and we&apos;ll help you set up.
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
