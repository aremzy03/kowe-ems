"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { FieldError, FormAlert, PrimaryButton, linkClass } from "@/components/form/controls";
import { track } from "@/lib/analytics";
import {
  lookupSchool,
  rememberSchool,
  rememberedSchool,
  searchKey,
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
  // "Find another": the finder shows, but the saved school stays saved until
  // a different school is opened, so nothing is lost by looking.
  const [finding, setFinding] = useState(false);
  // Set when the card comes back from "Back to …", so focus lands on it.
  const [returned, setReturned] = useState(false);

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
        ) : remembered && !prefill && !finding ? (
          <Remembered
            school={remembered}
            autoFocus={returned}
            onFindAnother={() => {
              track("school_find_another");
              setFinding(true);
            }}
          />
        ) : (
          <>
            {remembered && finding ? (
              <p className="mb-4 text-[15px] text-ink/80">
                {remembered.schoolName} stays saved until you open a different school.{" "}
                <button
                  type="button"
                  className={`${linkClass} ${tapArea} text-ink`}
                  onClick={() => {
                    setReturned(true);
                    setFinding(false);
                  }}
                >
                  Back to {remembered.schoolName}
                </button>
              </p>
            ) : null}
            <FindSchool initial={prefill} autoFocus={finding || Boolean(prefill)} />
          </>
        )}
      </div>

      <div className="mt-8 space-y-3 text-[15px] leading-relaxed text-ink/85">
        {remembered && !prefill && !finding ? null : (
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

/** Widens a text link's tap target to 44px tall without moving the text around it. */
const tapArea = "relative after:absolute after:-inset-x-1 after:-inset-y-3 after:content-['']";

function Remembered({
  school,
  autoFocus,
  onFindAnother,
}: {
  school: RememberedSchool;
  autoFocus: boolean;
  onFindAnother: () => void;
}) {
  const [leaving, setLeaving] = useState(false);
  const link = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (autoFocus) link.current?.focus();
  }, [autoFocus]);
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
        ref={link}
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
        <button type="button" onClick={onFindAnother} className={`${linkClass} ${tapArea} text-ink`}>
          Not your school? Find another
        </button>
      </p>
    </div>
  );
}

/** Letters and digits typed, ignoring spaces and punctuation. */
function letters(value: string) {
  return value.replace(/[^\p{L}\p{N}]/gu, "").length;
}

/** Lower case, punctuation as spaces, single-spaced: "St. Mary's  School" → "st mary s school". */
function plain(value: string) {
  return value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

/** No spaces and not a link: what's typed could be an address (Continue looks it up). */
function addressLike(value: string) {
  return !/\s/.test(value.trim()) && !looksLikeLink(value);
}

const SEARCH_DELAY_MS = 300;
/** After this long, say "Searching…" (counted from when the search starts). */
const SLOW_SEARCH_MS = 300;
/** The most schools the search returns (API: platform_admin/search.py MAX_RESULTS). */
const SEARCH_LIMIT = 3;

/** The name search for one query: its schools, or that it failed. */
type Search = { key: string; results: FoundSchool[] } | { key: string; failed: true };

/**
 * The finder (EMS-School-Name-Search-Playbook.md, D6): a combobox. As you type
 * a name, up to three schools show under the field; pick one to go to its
 * sign-in page. Continue acts on what the name search found, whether or not
 * the list is open, and only looks the text up as an address or link when no
 * school name matched.
 */
function FindSchool({ initial, autoFocus }: { initial: string; autoFocus: boolean }) {
  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const label = useRef<HTMLLabelElement>(null);
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [search, setSearch] = useState<Search | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [slow, setSlow] = useState(false);
  const [announce, setAnnounce] = useState("");
  // After Continue found several schools: how many, until the text changes.
  const [choose, setChoose] = useState(0);

  const key = searchKey(value);
  const searchable = !looksLikeLink(value) && letters(value) >= 3;
  // Only what was found for the text in the field now counts.
  const current = searchable && search?.key === key ? search : null;
  const results = current && "results" in current ? current.results : null;
  const failed = Boolean(current && "failed" in current);

  useEffect(() => {
    if (autoFocus) input.current?.focus();
  }, [autoFocus]);

  // The list closes on a tap outside the form, not on blur: a tap on Continue
  // must not collapse the list and move the button out from under the finger.
  useEffect(() => {
    function outside(e: PointerEvent) {
      if (!form.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);

  const runSearch = useCallback(async (query: string, signal?: AbortSignal): Promise<Search> => {
    const k = searchKey(query);
    try {
      const found = await searchSchools(query, signal);
      return { key: k, results: found };
    } catch (err) {
      if (signal?.aborted) throw err;
      return { key: k, failed: true };
    }
  }, []);

  function show(result: Search, query: string) {
    setSearch(result);
    setActive(-1);
    if ("failed" in result) {
      setOpen(false);
      setAnnounce("Couldn't search school names just now.");
      return;
    }
    setError(null);
    setOpen(document.activeElement === input.current);
    const n = result.results.length;
    // A hyphenated address finds no names; say nothing rather than "none".
    setAnnounce(
      n === 0 ? (clearlyAddress(query) ? "" : "No schools found") : n === 1 ? "1 school found" : `${n} schools found`,
    );
    track("school_search", { results: n });
  }

  // Search a pause after typing stops; a newer search cancels an older one.
  useEffect(() => {
    const query = value.trim();
    if (looksLikeLink(query) || letters(query) < 3) {
      setAnnounce("");
      setOpen(false);
      setSlow(false);
      return;
    }
    const controller = new AbortController();
    let slowTimer = 0;
    const timer = window.setTimeout(async () => {
      slowTimer = window.setTimeout(() => setSlow(true), SLOW_SEARCH_MS);
      try {
        const result = await runSearch(query, controller.signal);
        if (!controller.signal.aborted) show(result, query);
      } catch {
        /* cancelled by newer typing */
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
  }, [value, runSearch]);

  function go(school: FoundSchool) {
    rememberSchool({ slug: school.slug, schoolName: school.school_name, loginUrl: school.login_url });
    track("school_login_continue", { remembered: false, slug: school.slug });
    setOpen(false);
    setBusy(`Opening ${school.school_name}…`);
    window.location.assign(school.login_url);
  }

  function pick(list: FoundSchool[], index: number) {
    const school = list[index];
    if (!school) return;
    track("school_search_pick", { position: index + 1, slug: school.slug });
    go(school);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setAlert(null);
    const query = value.trim();

    // 1. What the name search found (run it now if it hasn't answered yet).
    let found = results;
    let searchFailed = failed;
    if (searchable && !current) {
      setBusy("Searching…");
      const result = await runSearch(query).catch(() => null);
      setBusy(null);
      if (result) {
        show(result, query);
        found = "results" in result ? result.results : null;
        searchFailed = "failed" in result;
      }
    }
    if (found?.length) {
      // Its exact name or address wins; otherwise one match is the answer.
      const exact = found.findIndex((s) => s.slug === query.toLowerCase() || plain(s.school_name) === plain(query));
      if (found.length === 1 || exact >= 0) return pick(found, Math.max(exact, 0));
      // Several schools match: show them and ask for a pick. Nothing is
      // preselected, so a second Enter can't open the wrong school.
      setOpen(true);
      setActive(-1);
      setError(null);
      setChoose(found.length);
      setAnnounce(`${found.length} schools match. Pick yours from the list.`);
      input.current?.focus();
      return;
    }

    // 2. No name matched: the text may be an address or a link.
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
          searchFailed
            ? "We couldn't search school names just now. Check your connection and try again, or paste the link your school sent you."
            : looksLikeLink(value)
              ? "That link doesn't lead to a school on Kowe. Ask your school to send it again."
              : fromName
                ? `No school on Kowe is called “${query}”. Check the spelling, or ask your school's admin or bursar for its Kowe address.`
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
    } else if (e.key === "Enter" && open && active >= 0 && results) {
      e.preventDefault();
      pick(results, active);
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  }

  // On a phone the keyboard covers the lower half: lift the field to the top.
  function onFocus() {
    if (results?.length) setOpen(true);
    if (window.matchMedia("(max-width: 639px)").matches) {
      const smooth = window.matchMedia("(prefers-reduced-motion: no-preference)").matches;
      window.setTimeout(() => label.current?.scrollIntoView({ block: "start", behavior: smooth ? "smooth" : "auto" }), 250);
    }
  }

  const errorId = `${id}-error`;
  const listId = `${id}-schools`;
  const optionId = (i: number) => `${id}-school-${i}`;
  const shown = open && results?.length ? results : [];
  // No name matched. A one-word miss may be a misspelt name or an address:
  // say so, rather than only growing the address suffix.
  const noMatch = open && results !== null && results.length === 0 && !clearlyAddress(value);
  const oneWord = addressLike(value);
  // The suffix is for addresses only: shown once no name matched, or with a hyphen.
  const suffix =
    addressLike(value) && value.trim() !== "" && (value.includes("-") || (results !== null && results.length === 0));

  return (
    <form ref={form} onSubmit={submit} noValidate>
      <FormAlert>{alert}</FormAlert>
      <label ref={label} htmlFor={`${id}-school`} className="mb-1.5 block scroll-mt-4 font-heading text-[15px] font-bold">
        School name or address
      </label>
      <div>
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
              setChoose(0);
              if (error) setError(null);
            }}
            onKeyDown={onKeyDown}
            onFocus={onFocus}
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
          {suffix ? (
            <span className="flex shrink-0 items-center border-l-2 border-ink bg-kraft px-3 font-mono text-[15px] text-ink/80">
              .{SCHOOL_DOMAIN}
            </span>
          ) : null}
        </div>
        {/* In the page flow, so it never covers Continue. It only closes on a tap
            outside the form, so a tap on Continue doesn't move the button. */}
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
            // Only the arrow keys move the highlight; a resting pointer doesn't
            // change what Enter picks (hover is a tint, not the highlight).
            <li
              key={school.slug}
              id={optionId(i)}
              role="option"
              aria-selected={i === active}
              // Name and address read as separate phrases, not "Test AcademyLagos".
              aria-label={[school.school_name, school.state, hostOf(school)].filter(Boolean).join(", ")}
              // Keep focus in the field while the tap lands.
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(shown, i)}
              className={`flex min-h-12 cursor-pointer flex-col justify-center px-3 py-2 ${
                i > 0 ? "border-t border-ink/20" : ""
              } ${i === active ? "bg-accent-1 text-white" : "hover:bg-accent-1/10"}`}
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
            {oneWord
              ? `No school is called “${value.trim()}”. If that's your school's address, press Continue.`
              : "No school by that name. Check the spelling, or try its address."}
          </p>
        ) : null}
      </div>
      <p id={`${id}-hint`} className={`mt-1.5 text-sm ${choose && shown.length ? "font-medium text-ink" : "text-ink/75"}`}>
        {slow
          ? "Searching…"
          : choose && shown.length
            ? `${choose} schools match. Pick yours from the list.`
            : shown.length === SEARCH_LIMIT
              ? "Showing 3 schools. Not there? Add another word from its name."
              : failed
            ? "Couldn't search school names just now. You can still type the address or paste the link."
            : "Start typing the name, or paste the link your school sent you."}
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

/** A hyphenated single word: an address, never a school's name. */
function clearlyAddress(value: string) {
  return addressLike(value) && value.includes("-");
}

/** "bright-stars.kowe.app" from the school's login link. */
function hostOf(school: FoundSchool) {
  try {
    return new URL(school.login_url).host;
  } catch {
    return `${school.slug}.${SCHOOL_DOMAIN}`;
  }
}
