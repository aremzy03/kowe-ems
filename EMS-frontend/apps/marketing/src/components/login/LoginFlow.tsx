"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { FieldError, FormAlert, PrimaryButton, linkClass } from "@/components/form/controls";
import { track } from "@/lib/analytics";
import {
  forgetSchool,
  lookupSchool,
  rememberSchool,
  rememberedSchool,
  type RememberedSchool,
} from "@/lib/school-lookup";
import { SCHOOL_DOMAIN, SIGNUP_OPEN, isValidSlug, looksLikeLink, readSchoolAddress } from "@/lib/site";
import type { SignupError } from "@/lib/signup-api";

/**
 * kowe.app/login (EMS-Marketing-Login-Playbook.md, D4–D5): find the school by
 * its address, then hand over to the school's own login page. No password here.
 */
export function LoginFlow() {
  // undefined until mounted: the remembered school lives in this browser only.
  const [remembered, setRemembered] = useState<RememberedSchool | null | undefined>(undefined);
  const [prefill, setPrefill] = useState("");
  const [forgot, setForgot] = useState(false);

  useEffect(() => {
    setRemembered(rememberedSchool());
    setPrefill(new URLSearchParams(window.location.search).get("school") ?? "");
  }, []);

  return (
    <div className="max-w-[34rem]">
      <h1 className="text-balance font-heading text-[2.4rem] font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem]">
        Log in to your school
      </h1>
      <p className="mt-4 text-pretty text-lg leading-relaxed">
        Find your school, then sign in on its own page.
      </p>

      <div className="mt-8 rounded-nb-lg border-2 border-ink bg-paper-card p-5 shadow-nb sm:p-7">
        <noscript>
          <p className="font-medium">
            Finding your school needs JavaScript. You can also go straight to your-school.{SCHOOL_DOMAIN}.
          </p>
        </noscript>
        {remembered === undefined ? (
          <div className="min-h-[11rem]" aria-hidden="true" />
        ) : remembered && !prefill ? (
          <Remembered
            school={remembered}
            onForget={() => {
              forgetSchool();
              track("school_forgotten");
              setRemembered(null);
              setForgot(true);
            }}
          />
        ) : (
          <FindSchool initial={prefill} autoFocus={forgot || Boolean(prefill)} />
        )}
      </div>

      <div className="mt-8 space-y-3 text-[15px] leading-relaxed text-ink/85">
        <p>
          Don&apos;t know the address? Your school&apos;s admin or bursar can tell you. It&apos;s also in every Kowe
          email and WhatsApp message from your school.
        </p>
        {SIGNUP_OPEN ? (
          <p>
            Running a school that isn&apos;t on Kowe yet?{" "}
            <Link href="/start" className={linkClass}>
              Get started
            </Link>
          </p>
        ) : null}
      </div>
    </div>
  );
}

function Remembered({ school, onForget }: { school: RememberedSchool; onForget: () => void }) {
  const [leaving, setLeaving] = useState(false);
  const host = (() => {
    try {
      return new URL(school.loginUrl).host;
    } catch {
      return `${school.slug}.${SCHOOL_DOMAIN}`;
    }
  })();

  return (
    <div>
      <h2 className="text-balance font-heading text-2xl font-bold leading-tight sm:text-[1.75rem]">{school.schoolName}</h2>
      <p className="mt-1 font-mono text-[15px] text-ink/80 [overflow-wrap:anywhere]">{host}</p>
      <a
        href={school.loginUrl}
        onClick={() => {
          setLeaving(true);
          track("school_login_continue", { remembered: true, slug: school.slug });
        }}
        aria-busy={leaving || undefined}
        className="nb-interactive mt-6 inline-flex w-full items-center justify-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 text-center font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg"
      >
        {/* One text run, so on a narrow phone the arrow wraps with the last word, not alone. */}
        <span className="text-balance">
          {leaving ? `Opening ${school.schoolName}…` : `Continue to ${school.schoolName}`}
          {!leaving && (
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="ml-2 inline-block align-[-2px]">
              <path d="M3 9h11M10 4.5 14.5 9 10 13.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          )}
        </span>
      </a>
      <p className="mt-5 text-[15px] text-ink/80">
        Saved on this device.{" "}
        <button type="button" onClick={onForget} className={`${linkClass} text-ink`}>
          Not your school? Use another address
        </button>
      </p>
    </div>
  );
}

function FindSchool({ initial, autoFocus }: { initial: string; autoFocus: boolean }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (autoFocus) input.current?.focus();
  }, [autoFocus]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setAlert(null);
    const { slug, fromName } = readSchoolAddress(value);
    if (!slug || !isValidSlug(slug)) {
      setError(`Type your school's address, the part before .${SCHOOL_DOMAIN}, or its name.`);
      input.current?.focus();
      return;
    }
    setError(null);
    setBusy(`Looking for ${slug}.${SCHOOL_DOMAIN}…`);
    try {
      const school = await lookupSchool(slug);
      track("school_lookup", { found: true, slug: school.slug });
      rememberSchool({ slug: school.slug, schoolName: school.school_name, loginUrl: school.login_url });
      track("school_login_continue", { remembered: false, slug: school.slug });
      setBusy(`Opening ${school.school_name}…`);
      window.location.assign(school.login_url);
    } catch (err) {
      const e = err as SignupError;
      setBusy(null);
      if (e.status === 404) {
        track("school_lookup", { found: false });
        setError(
          fromName
            ? `We couldn't find a school at ${slug}.${SCHOOL_DOMAIN}. Schools choose their own address, so it may be shorter: ask your school's admin or bursar.`
            : `We couldn't find a school at ${slug}.${SCHOOL_DOMAIN}. Check the spelling, or ask your school for its Kowe address.`,
        );
        input.current?.focus();
      } else {
        setAlert(e.message);
      }
    }
  }

  const errorId = `${id}-error`;
  return (
    <form onSubmit={submit} noValidate>
      <FormAlert>{alert}</FormAlert>
      <label htmlFor={`${id}-school`} className="mb-1.5 block font-heading text-[15px] font-bold">
        Your school&apos;s address
      </label>
      <div
        className={`flex items-stretch overflow-hidden rounded-nb border-2 bg-paper-field focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-2 focus-within:outline-accent-1 ${
          error ? "border-accent-2-ink" : "border-ink"
        }`}
      >
        <input
          ref={input}
          id={`${id}-school`}
          name="school"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            if (error) setError(null);
          }}
          inputMode="url"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          autoComplete="off"
          placeholder="your-school"
          aria-invalid={error ? true : undefined}
          aria-describedby={`${id}-hint${error ? ` ${errorId}` : ""}`}
          size={1}
          className="w-full min-w-0 flex-1 bg-transparent px-3 py-2.5 font-mono text-[16px] text-ink outline-none placeholder:text-ink/65"
        />
        {/* A pasted link already has its domain: no suffix after it. */}
        {looksLikeLink(value) ? null : (
          <span className="flex shrink-0 items-center border-l-2 border-ink bg-kraft px-3 font-mono text-[15px] text-ink/80">
            .{SCHOOL_DOMAIN}
          </span>
        )}
      </div>
      <p id={`${id}-hint`} className="mt-1.5 text-sm text-ink/75">
        Or type the school&apos;s name, or paste the link your school sent you.
      </p>
      <FieldError id={errorId} announce>
        {error}
      </FieldError>
      <div className="mt-6">
        <PrimaryButton busy={busy !== null} busyLabel={busy ?? ""}>
          Continue
        </PrimaryButton>
      </div>
    </form>
  );
}
