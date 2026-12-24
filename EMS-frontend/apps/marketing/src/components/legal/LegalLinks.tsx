import { AnalyticsChoicesButton } from "@/components/AnalyticsConsent";
import { PRIVACY_URL, TERMS_URL } from "@/lib/site";

/** The footer's small print. A page without a URL yet gets no link. */
export function LegalLinks({ className = "" }: { className?: string }) {
  const link = "py-2 underline underline-offset-[3px]";
  return (
    <div className={`flex flex-wrap gap-x-5 ${className}`}>
      {TERMS_URL && (
        <a href={TERMS_URL} className={link}>
          Terms of Use
        </a>
      )}
      {PRIVACY_URL && (
        <a href={PRIVACY_URL} className={link}>
          Privacy policy
        </a>
      )}
      <AnalyticsChoicesButton />
    </div>
  );
}
