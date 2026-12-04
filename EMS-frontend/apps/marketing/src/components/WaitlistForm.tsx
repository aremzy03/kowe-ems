"use client";

import { useEffect, useRef, useState } from "react";
import { TALLY_FORM_URL } from "@/lib/site";

/**
 * Waitlist sign-up. The form itself is a Tally embed so sign-ups land in the
 * owner's Tally account. Until NEXT_PUBLIC_TALLY_FORM_URL is set, a clearly
 * marked placeholder holds the slot in development, and production says
 * sign-ups open soon, pointing only at contact channels that are configured.
 */
export function WaitlistForm({ hasContact }: { hasContact: boolean }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState(false);

  // Tally posts its content height so the frame never scrolls on its own.
  useEffect(() => {
    if (!TALLY_FORM_URL) return;
    const onMessage = (e: MessageEvent) => {
      if (typeof e.data !== "string" || !e.origin.endsWith("tally.so")) return;
      try {
        const data = JSON.parse(e.data);
        if (data.event === "Tally.FormHeightChanged" && frame.current) {
          frame.current.style.height = `${data.payload.height}px`;
        }
      } catch {
        /* not a Tally message */
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  if (!TALLY_FORM_URL) {
    if (process.env.NODE_ENV !== "production") {
      return (
        <div className="grid min-h-[320px] place-items-center rounded-nb-sm border-2 border-dashed border-ink/50 bg-paper-field p-6 text-center">
          <p className="max-w-xs text-sm">
            <span className="stamp mb-2 block">Placeholder</span>
            The Tally sign-up form goes here. Set <code className="font-mono">NEXT_PUBLIC_TALLY_FORM_URL</code> to
            its embed link.
          </p>
        </div>
      );
    }
    // Production with no form: only point at channels that actually exist.
    return (
      <div className="grid h-full min-h-[240px] place-items-center rounded-nb-sm border-2 border-dashed border-ink/50 p-6 text-center">
        <p className="max-w-xs">
          <span className="block font-heading text-xl font-bold">Sign-ups open soon</span>
          <span className="mt-2 block text-ink/85">
            {hasContact
              ? "Until the form is live, message us using the details on the left and we'll add your school to the waitlist."
              : "The waitlist opens shortly."}
          </span>
        </p>
      </div>
    );
  }

  const src = `${TALLY_FORM_URL}${TALLY_FORM_URL.includes("?") ? "&" : "?"}hideTitle=1&transparentBackground=1&dynamicHeight=1`;

  return (
    <div className="relative min-h-[420px]">
      {!loaded && (
        <p className="absolute inset-0 grid place-items-center font-mono text-sm text-ink/70" aria-hidden="true">
          Loading the sign-up form…
        </p>
      )}
      <iframe
        ref={frame}
        src={src}
        title="Join the Kowe waitlist"
        loading="lazy"
        onLoad={() => setLoaded(true)}
        className="relative block h-[520px] w-full border-0"
      />
    </div>
  );
}
