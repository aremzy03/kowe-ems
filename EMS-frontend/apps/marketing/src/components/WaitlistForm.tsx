"use client";

import { useEffect, useRef, useState } from "react";
import { TALLY_FORM_URL, whatsappHref } from "@/lib/site";

/** How long the Tally form gets before the visitor is offered a direct link. */
const LOAD_GRACE_MS = 10_000;

/**
 * Waitlist sign-up. The form itself is a Tally embed so sign-ups land in the
 * owner's Tally account. A production build of kowe.app refuses to build
 * without it (next.config.ts), so the no-form branch below only shows on
 * local, CI and preview builds: WhatsApp takes the sign-up when it's set,
 * otherwise a marked placeholder says what's missing.
 */
export function WaitlistForm() {
  const frame = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [slow, setSlow] = useState(false);

  // A blocked or slow network can leave the embed blank; after a grace
  // period, offer the same form on Tally's own page.
  useEffect(() => {
    if (!TALLY_FORM_URL || loaded) return;
    const t = window.setTimeout(() => setSlow(true), LOAD_GRACE_MS);
    return () => window.clearTimeout(t);
  }, [loaded]);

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
    const wa = whatsappHref();
    if (wa) {
      return (
        <div className="grid h-full min-h-[240px] place-items-center rounded-nb-sm border-2 border-ink bg-paper-card p-6 text-center">
          <div className="max-w-xs">
            <p className="font-heading text-xl font-bold">Join on WhatsApp</p>
            <p className="mt-2 text-ink/85">
              Send us one message with your school&apos;s name and town, and we&apos;ll add you to the waitlist.
            </p>
            <WhatsAppButton href={wa} location="waitlist_form" className="mt-5" />
          </div>
        </div>
      );
    }
    return (
      <div className="grid min-h-[320px] place-items-center rounded-nb-sm border-2 border-dashed border-ink/50 bg-paper-field p-6 text-center">
        <p className="max-w-xs text-sm">
          <span className="stamp mb-2 block">Placeholder</span>
          The Tally sign-up form goes here. Set <code className="font-mono">NEXT_PUBLIC_TALLY_FORM_URL</code> to
          its embed link. A production build won&apos;t ship without it.
        </p>
      </div>
    );
  }

  const src = `${TALLY_FORM_URL}${TALLY_FORM_URL.includes("?") ? "&" : "?"}hideTitle=1&transparentBackground=1&dynamicHeight=1`;

  return (
    <div className="relative min-h-[420px]">
      {!loaded && (
        <div className="absolute inset-0 grid place-items-center p-6 text-center" role="status">
          {slow ? (
            <p className="max-w-xs">
              The sign-up form is taking a while to load.{" "}
              <a
                href={TALLY_FORM_URL.replace("/embed/", "/r/")}
                target="_blank"
                rel="noopener"
                className="font-medium underline decoration-accent-1 underline-offset-2"
              >
                Open it in a new tab
              </a>
              .
            </p>
          ) : (
            <p className="font-mono text-sm text-ink/70">Loading the sign-up form…</p>
          )}
        </div>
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

/** WhatsApp with the waitlist message already typed. Same weight as the form. */
export function WhatsAppButton({
  href,
  location,
  className = "",
}: {
  href: string;
  location: string;
  className?: string;
}) {
  return (
    <a
      href={href}
      data-ph-event="whatsapp_cta_clicked"
      data-ph-location={location}
      target="_blank"
      rel="noopener"
      className={`nb-interactive inline-flex items-center justify-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-5 py-3 font-heading text-base font-bold text-white shadow-nb ${className}`}
    >
      <WhatsAppIcon />
      Message us on WhatsApp
    </a>
  );
}

function WhatsAppIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M4 20l1.2-3.6A8 8 0 1 1 8 19.2L4 20Z"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path
        d="M9 8.5c0 3.5 2.6 6.5 6.5 6.5l.9-1.6-1.9-.9-.9.8c-1-.4-2.1-1.5-2.5-2.5l.8-.9-.9-1.9L9 8.5Z"
        fill="currentColor"
      />
    </svg>
  );
}
