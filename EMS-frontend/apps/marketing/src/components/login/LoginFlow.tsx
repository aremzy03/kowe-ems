"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { FieldError, FormAlert, PrimaryButton, linkClass } from "@/components/form/controls";
import { track } from "@/lib/analytics";
import {
  forgetSchool,
  lookupSchool,
  rememberSchool,
  rememberedSchool,
  searchSchools,
  type FoundSchool,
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
        {remembered && !prefill ? null : (
          <p>
            Can&apos;t find it? Your school&apos;s admin or bursar can tell you its Kowe address. It&apos;s also in
            every Kowe email and WhatsApp message from your school.
          </p>
        )}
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

/** Letters and digits typed, ignoring spaces and punctuation. */
function letters(value: string) {
  return value.replace(/[^\p{L}\p{N}]/gu, "").length;
}

/** No spaces and not a link: what's typed could be an address (Continue looks it up). */
function addressLike(value: string) {
  return !/\s/.test(value.trim()) && !looksLikeLink(value);
}

const SEARCH_DELAY_MS = 300;
const SLOW_SEARCH_MS = 600;

/**
 * The finder (EMS-School-Name-Search-Playbook.md, D6): a combobox. As you type
 * a name, up to three schools show under the field; pick one to go to its
 * sign-in page. Continue still takes an address or a pasted link.
 */
function FindSchool({ initial, autoFocus }: { initial: string; autoFocus: boolean }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // Search: null = no search for what's typed; [] = searched, nothing found.
  const [results, setResults] = useState<FoundSchool[] | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [slow, setSlow] = useState(false);
  const [announce, setAnnounce] = useState("");

  useEffect(() => {
    if (autoFocus) input.current?.focus();
  }, [autoFocus]);

  // Search a pause after typing stops; a newer search cancels an older one.
  useEffect(() => {
    const query = value.trim();
    if (looksLikeLink(query) || letters(query) < 3) {
      setAnnounce("");
      setResults(null);
      setOpen(false);
      setSlow(false);
      return;
    }
    const controller = new AbortController();
    let slowTimer = 0;
    const timer = window.setTimeout(async () => {
      slowTimer = window.setTimeout(() => setSlow(true), SLOW_SEARCH_MS);
      try {
        const found = await searchSchools(query, controller.signal);
        if (controller.signal.aborted) return;
        setResults(found);
        setActive(-1);
        setOpen(document.activeElement === input.current);
        // An address typed whole finds no names; say nothing rather than "none".
        setAnnounce(
          found.length === 0
            ? addressLike(query)
              ? ""
              : "No schools found"
            : found.length === 1
              ? "1 school found"
              : `${found.length} schools found`,
        );
        track("school_search", { results: found.length });
      } catch {
        // Offline, rate-limited or cancelled: no list, and Continue still works.
        if (!controller.signal.aborted) setResults(null);
      } finally {
        window.clearTimeout(slowTimer);
        if (!controller.signal.aborted) setSlow(false);
      }
    }, SEARCH_DELAY_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.clearTimeout(slowTimer);
    };
  }, [value]);

  function go(school: FoundSchool) {
    rememberSchool({ slug: school.slug, schoolName: school.school_name, loginUrl: school.login_url });
    track("school_login_continue", { remembered: false, slug: school.slug });
    setOpen(false);
    setBusy(`Opening ${school.school_name}…`);
    window.location.assign(school.login_url);
  }

  function pick(index: number) {
    const school = results?.[index];
    if (!school) return;
    track("school_search_pick", { position: index + 1, slug: school.slug });
    go(school);
  }

  const shown = open && results !== null && results.length > 0 ? results : [];

  async function submit(e: FormEvent) {
    e.preventDefault();
    setAlert(null);
    if (shown.length === 1) return pick(0);
    if (shown.length > 1 && !addressLike(value)) {
      // Several schools match the name: ask for a pick, don't guess an address.
      setActive(0);
      setAnnounce(`${shown.length} schools found. Use the arrow keys to choose yours.`);
      return;
    }
    const { slug, fromName } = readSchoolAddress(value);
    if (!slug || !isValidSlug(slug)) {
      setError(`Type your school's name or its address, the part before .${SCHOOL_DOMAIN}.`);
      input.current?.focus();
      return;
    }
    setError(null);
    setOpen(false);
    setBusy(`Looking for ${slug}.${SCHOOL_DOMAIN}…`);
    try {
      const school = await lookupSchool(slug);
      track("school_lookup", { found: true, slug: school.slug });
      go(school);
    } catch (err) {
      const e = err as SignupError;
      setBusy(null);
      if (e.status === 404) {
        track("school_lookup", { found: false });
        setError(
          fromName
            ? `No school on Kowe matches “${value.trim()}”. Check the spelling, or ask your school's admin or bursar for its Kowe address.`
            : `We couldn't find a school at ${slug}.${SCHOOL_DOMAIN}. Check the spelling, or ask your school for its Kowe address.`,
        );
        input.current?.focus();
      } else {
        setAlert(e.message);
      }
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!results?.length) return;
      e.preventDefault();
      const n = results.length;
      if (!open) {
        setOpen(true);
        setActive(e.key === "ArrowDown" ? 0 : n - 1);
        return;
      }
      setActive((i) => (e.key === "ArrowDown" ? (i + 1) % n : (i - 1 + n) % n));
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
      setActive(-1);
    } else if (e.key === "Enter" && open && active >= 0) {
      e.preventDefault();
      pick(active);
    }
  }

  const errorId = `${id}-error`;
  const listId = `${id}-schools`;
  const optionId = (i: number) => `${id}-school-${i}`;
  const noMatch = open && results !== null && results.length === 0 && !addressLike(value);

  return (
    <form onSubmit={submit} noValidate>
      <FormAlert>{alert}</FormAlert>
      <label htmlFor={`${id}-school`} className="mb-1.5 block font-heading text-[15px] font-bold">
        School name or address
      </label>
      <div
        className={`flex items-stretch overflow-hidden border-2 bg-paper-field focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-2 focus-within:outline-accent-1 ${
          error ? "border-accent-2-ink" : "border-ink"
        } ${shown.length || noMatch ? "rounded-t-nb" : "rounded-nb"}`}
      >
        <input
          ref={input}
          id={`${id}-school`}
          name="school"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={shown.length > 0}
          aria-controls={listId}
          aria-activedescendant={shown.length && active >= 0 ? optionId(active) : undefined}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setActive(-1);
            if (error) setError(null);
          }}
          onKeyDown={onKeyDown}
          onFocus={() => results?.length && setOpen(true)}
          onBlur={() => setOpen(false)}
          inputMode="text"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          autoComplete="off"
          placeholder="Bright Stars Academy"
          aria-invalid={error ? true : undefined}
          aria-describedby={`${id}-hint${error ? ` ${errorId}` : ""}`}
          size={1}
          className="w-full min-w-0 flex-1 bg-transparent px-3 py-2.5 text-[16px] text-ink outline-none placeholder:text-ink/65"
        />
        {/* Only an address gets the suffix: not a name, not a pasted link. */}
        {addressLike(value) && value.trim() ? (
          <span className="flex shrink-0 items-center border-l-2 border-ink bg-kraft px-3 font-mono text-[15px] text-ink/80">
            .{SCHOOL_DOMAIN}
          </span>
        ) : null}
      </div>
      <ul
        id={listId}
        role="listbox"
        aria-label="Schools"
        className={
          shown.length
            ? "-mt-0.5 overflow-hidden rounded-b-nb border-2 border-ink bg-paper-field"
            : "hidden"
        }
      >
        {shown.map((school, i) => (
          <li
            key={school.slug}
            id={optionId(i)}
            role="option"
            aria-selected={i === active}
            // Name and address read as separate phrases, not "Test AcademyLagos".
            aria-label={[school.school_name, school.state, hostOf(school)].filter(Boolean).join(", ")}
            // Keep focus in the field, so the list doesn't close before the tap lands.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => pick(i)}
            onMouseMove={() => setActive(i)}
            className={`flex min-h-12 cursor-pointer flex-col justify-center px-3 py-2 ${
              i > 0 ? "border-t border-ink/20" : ""
            } ${i === active ? "bg-accent-1 text-white" : ""}`}
          >
            <span className="font-heading text-[16px] font-bold leading-snug">{school.school_name}</span>
            <span
              className={`font-mono text-[13px] [overflow-wrap:anywhere] ${i === active ? "text-white/90" : "text-ink/75"}`}
            >
              {school.state ? `${school.state} · ` : ""}
              {hostOf(school)}
            </span>
          </li>
        ))}
      </ul>
      {noMatch ? (
        <p className="-mt-0.5 rounded-b-nb border-2 border-ink bg-paper-field px-3 py-2.5 text-[15px] text-ink/80">
          No school names match that yet. Keep typing, or try its address.
        </p>
      ) : null}
      <p id={`${id}-hint`} className="mt-1.5 text-sm text-ink/75">
        {slow ? "Searching…" : "Start typing the name, or paste the link your school sent you."}
      </p>
      <p className="sr-only" aria-live="polite">
        {announce}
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

/** "bright-stars.kowe.app" from the school's login link. */
function hostOf(school: FoundSchool) {
  try {
    return new URL(school.login_url).host;
  } catch {
    return `${school.slug}.${SCHOOL_DOMAIN}`;
  }
}
