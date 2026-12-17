"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { track } from "@/lib/analytics";
import { rememberSchool } from "@/lib/school-lookup";
import { NG_STATES } from "@/lib/ng-states";
import {
  SignupError,
  cleanSlugInput,
  signupApi,
  suggestSlug,
  type Section,
} from "@/lib/signup-api";
import { CONTACT_EMAIL, PRIVACY_URL, SCHOOL_DOMAIN, TERMS_URL, TURNSTILE_SITE_KEY, whatsappHref } from "@/lib/site";
import {
  FieldError,
  FormAlert,
  PrimaryButton,
  SelectField,
  TextField,
  fieldClass,
  focusFirstInvalid,
  linkClass,
} from "@/components/form/controls";
import { SECTION_LABELS, Slip, SlipStrip, type SlipStage } from "./Slip";
import { Turnstile } from "./Turnstile";

/* ── State kept for this tab (never the password) ─────────────────── */

type Step = 1 | 2 | 3 | 4 | 5;

type Saved = {
  step: Step;
  signupId: string;
  token: string;
  existing: boolean;
  codeSentAt: number;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  schoolName: string;
  slug: string;
  slugTouched: boolean;
  sections: Section[];
  state: string;
};

const STORE_KEY = "kowe.signup";

const EMPTY: Saved = {
  step: 1,
  signupId: "",
  token: "",
  existing: false,
  codeSentAt: 0,
  firstName: "",
  lastName: "",
  email: "",
  phone: "",
  schoolName: "",
  slug: "",
  slugTouched: false,
  sections: [],
  state: "",
};

function load(): Saved {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    return raw ? { ...EMPTY, ...(JSON.parse(raw) as Partial<Saved>) } : EMPTY;
  } catch {
    return EMPTY;
  }
}

function save(value: Saved) {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(value));
  } catch {
    /* private mode: the flow still works, it just won't survive a refresh */
  }
}

function clear() {
  try {
    sessionStorage.removeItem(STORE_KEY);
  } catch {
    /* nothing stored */
  }
}

/** The stepper's four labels; screens 3 and 4 are both "School". */
const STEPS: { label: string; screens: Step[] }[] = [
  { label: "About you", screens: [1] },
  { label: "Email", screens: [2] },
  { label: "School", screens: [3, 4] },
  { label: "Building", screens: [5] },
];

const RESEND_AFTER_MS = 60_000;

function without(errors: Record<string, string>, key: string): Record<string, string> {
  const next = { ...errors };
  delete next[key];
  return next;
}

/* ── The flow ─────────────────────────────────────────────────────── */

export function StartFlow() {
  const [data, setData] = useState<Saved>(EMPTY);
  const [hydrated, setHydrated] = useState(false);
  const [stage, setStage] = useState<SlipStage>("draft");
  // Errors from creating the school that send the owner back to screen 3.
  const [schoolErrors, setSchoolErrors] = useState<Record<string, string>>({});
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    setData(load());
    setHydrated(true);
  }, []);

  const update = useCallback((patch: Partial<Saved>) => {
    setData((prev) => {
      const next = { ...prev, ...patch };
      save(next);
      return next;
    });
  }, []);

  const goTo = useCallback(
    (step: Step, patch: Partial<Saved> = {}) => {
      update({ ...patch, step });
      // Move focus to the new screen's heading for keyboard and screen readers.
      requestAnimationFrame(() => heading.current?.focus());
    },
    [update],
  );

  // Start again (an expired sign-up, or an address taken while building):
  // a new email code is needed, but the owner's answers are kept, never the
  // token or password.
  const restart = useCallback(() => {
    setData((prev) => {
      const next: Saved = {
        ...EMPTY,
        firstName: prev.firstName,
        lastName: prev.lastName,
        email: prev.email,
        phone: prev.phone,
        schoolName: prev.schoolName,
        slug: prev.slug,
        slugTouched: prev.slugTouched,
        sections: prev.sections,
        state: prev.state,
      };
      save(next);
      return next;
    });
    setStage("draft");
    requestAnimationFrame(() => heading.current?.focus());
  }, []);

  const owner = [data.firstName, data.lastName].filter(Boolean).join(" ");
  // Past screen 1, phones get a smaller title and no lede, so each screen's
  // own heading and button sit near the top instead of 370px down.
  const compact = hydrated && data.step > 1;

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,32rem)_minmax(0,26rem)] lg:justify-between lg:gap-16">
      <div>
        <h1
          className={`text-balance font-heading font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem] ${
            compact ? "text-[1.75rem]" : "text-[2.4rem]"
          }`}
        >
          Create your school on Kowe
        </h1>
        <p className={`mt-4 max-w-[34rem] text-pretty text-lg leading-relaxed ${compact ? "max-sm:hidden" : ""}`}>
          Takes about three minutes. You&apos;ll set up classes, staff and fees after.
        </p>

        <Stepper current={data.step === 5 && stage === "ready" ? 6 : data.step} compact={compact} />

        {hydrated && data.step >= 3 ? (
          <div className="mt-3 sm:mt-5 lg:hidden">
            <SlipStrip schoolName={data.schoolName} slug={data.slug} stage={data.step === 5 ? stage : "draft"} />
          </div>
        ) : null}

        <div
          className={`rounded-nb-lg border-[3px] border-ink bg-paper-card p-5 shadow-nb-lg sm:mt-6 sm:p-7 ${compact ? "mt-4" : "mt-6"}`}
        >
          <noscript>
            <p className="font-medium">Creating a school needs JavaScript. Turn it on and reload this page.</p>
          </noscript>
          {hydrated ? (
            <>
              {data.step === 1 && <AboutYou data={data} heading={heading} onDone={(patch) => goTo(2, patch)} />}
              {data.step === 2 && (
                <CheckEmail
                  data={data}
                  heading={heading}
                  onBack={() => goTo(1)}
                  onResent={(codeSentAt) => update({ codeSentAt })}
                  onDone={(patch) => goTo(3, patch)}
                />
              )}
              {data.step === 3 && (
                <SchoolName
                  data={data}
                  heading={heading}
                  update={update}
                  initialErrors={schoolErrors}
                  onDone={() => {
                    setSchoolErrors({});
                    goTo(4);
                  }}
                />
              )}
              {data.step === 4 && (
                <SchoolSetup
                  data={data}
                  heading={heading}
                  update={update}
                  onBack={() => goTo(3)}
                  onSchoolErrors={(errors) => {
                    setSchoolErrors(errors);
                    goTo(3);
                  }}
                  onExpired={restart}
                  onDone={() => goTo(5)}
                />
              )}
              {data.step === 5 && (
                <Building data={data} heading={heading} onStage={setStage} onExpired={restart} />
              )}
            </>
          ) : (
            <div className="min-h-[22rem]" aria-hidden="true" />
          )}
        </div>
        {hydrated && data.step === 1 ? (
          <p className="mt-6 text-[15px]">
            Already have a school on Kowe?{" "}
            <Link href="/login" className={linkClass}>
              Log in
            </Link>
          </p>
        ) : null}
      </div>

      <aside className="hidden lg:block">
        <div className="lg:sticky lg:top-28 lg:mt-24">
          <Slip
            schoolName={data.schoolName}
            slug={data.slug}
            sections={data.sections}
            state={data.state}
            owner={owner}
            stage={data.step === 5 ? stage : "draft"}
          />
          <p className="mt-4 text-sm text-ink/75">
            This becomes your school&apos;s record. Staff and parents only see it once you invite them.
          </p>
        </div>
      </aside>
    </div>
  );
}

/** `current` past the last screen (6) marks every step done: the school is ready. */
function Stepper({ current, compact }: { current: number; compact: boolean }) {
  return (
    <ol className={`grid grid-cols-4 gap-1.5 sm:mt-8 ${compact ? "mt-4" : "mt-8"}`} aria-label="Sign-up steps">
      {STEPS.map(({ label, screens }) => {
        const state = (screens as number[]).includes(current) ? "current" : Math.max(...screens) < current ? "done" : "todo";
        return (
          <li key={label} aria-current={state === "current" ? "step" : undefined}>
            <span
              className={`block h-2 rounded-full border-[1.5px] border-ink ${
                state === "todo" ? "bg-paper-field" : state === "current" ? "bg-accent-1" : "bg-ink"
              }`}
            />
            <span
              className={`mt-2 block font-mono text-[12px] font-bold uppercase tracking-[0.04em] ${
                state === "todo" ? "text-ink/70" : "text-ink"
              }`}
            >
              <span className="sr-only">{state === "done" ? "Done: " : state === "current" ? "Now: " : ""}</span>
              {label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

type HeadingRef = React.RefObject<HTMLHeadingElement | null>;

function ScreenHeading({ heading, children }: { heading: HeadingRef; children: React.ReactNode }) {
  return (
    <h2
      ref={heading}
      tabIndex={-1}
      className="text-balance font-heading text-2xl font-bold leading-tight caret-transparent outline-none sm:text-[1.75rem]"
    >
      {children}
    </h2>
  );
}

/* ── 1. About you ─────────────────────────────────────────────────── */

function AboutYou({
  data,
  heading,
  onDone,
}: {
  data: Saved;
  heading: HeadingRef;
  onDone: (patch: Partial<Saved>) => void;
}) {
  const [form, setForm] = useState({
    firstName: data.firstName,
    lastName: data.lastName,
    email: data.email,
    phone: data.phone,
  });
  const [turnstileToken, setTurnstileToken] = useState("");
  const [turnstileKey, setTurnstileKey] = useState(0);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [alert, setAlert] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm((f) => ({ ...f, [key]: e.target.value }));
    if (errors[key]) setErrors((prev) => without(prev, key));
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!form.firstName.trim()) local.firstName = "Enter your first name.";
    if (!form.lastName.trim()) local.lastName = "Enter your last name.";
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) local.email = "Enter an email address you can open now.";
    if (form.phone.replace(/\D/g, "").length < 10) local.phone = "Enter a Nigerian phone number, e.g. 0803 123 4567.";
    if (TURNSTILE_SITE_KEY && !turnstileToken) local.turnstile = "Complete the check that you are human.";
    const aboutForm = e.currentTarget as HTMLFormElement;
    setErrors(local);
    setAlert(null);
    if (Object.keys(local).length) return focusFirstInvalid(aboutForm);

    setBusy(true);
    try {
      const { signup_id } = await signupApi.start({
        first_name: form.firstName.trim(),
        last_name: form.lastName.trim(),
        email: form.email.trim(),
        phone: form.phone.trim(),
        turnstile_token: turnstileToken,
      });
      track("signup_started");
      onDone({ ...form, email: form.email.trim(), signupId: signup_id, codeSentAt: Date.now() });
    } catch (err) {
      const e = err as SignupError;
      const f = e.fields ?? {};
      setErrors({
        firstName: f.first_name,
        lastName: f.last_name,
        email: f.email,
        phone: f.phone,
        turnstile: f.turnstile_token,
      } as Record<string, string>);
      focusFirstInvalid(aboutForm);
      setAlert(Object.keys(f).length ? null : e.message);
      if (f.turnstile_token || TURNSTILE_SITE_KEY) {
        setTurnstileToken("");
        setTurnstileKey((k) => k + 1);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate>
      <ScreenHeading heading={heading}>About you</ScreenHeading>
      <p className="mb-6 mt-2 text-pretty text-ink/80">
        You&apos;ll be the school&apos;s first admin. We&apos;ll email you a code to confirm it&apos;s you.
      </p>
      <FormAlert>{alert}</FormAlert>
      <div className="space-y-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <TextField
            id="first-name"
            label="First name"
            autoComplete="given-name"
            value={form.firstName}
            onChange={set("firstName")}
            error={errors.firstName}
          />
          <TextField
            id="last-name"
            label="Last name"
            autoComplete="family-name"
            value={form.lastName}
            onChange={set("lastName")}
            error={errors.lastName}
          />
        </div>
        <TextField
          id="email"
          label="Email"
          type="email"
          inputMode="email"
          autoComplete="email"
          autoCapitalize="none"
          spellCheck={false}
          value={form.email}
          onChange={set("email")}
          error={errors.email}
        />
        <TextField
          id="phone"
          label="Phone (WhatsApp)"
          type="tel"
          inputMode="tel"
          autoComplete="tel-national"
          placeholder="0803 123 4567"
          hint="Nigerian number. We'll only use it about your school's account."
          value={form.phone}
          onChange={set("phone")}
          error={errors.phone}
        />
        {TURNSTILE_SITE_KEY ? (
          <div>
            <Turnstile key={turnstileKey} siteKey={TURNSTILE_SITE_KEY} onToken={setTurnstileToken} />
            <FieldError id="turnstile-error">{errors.turnstile}</FieldError>
          </div>
        ) : null}
        <PrimaryButton busy={busy} busyLabel="Sending your code…">
          Send my code
        </PrimaryButton>
      </div>
    </form>
  );
}

/* ── 2. Check your email ──────────────────────────────────────────── */

function CheckEmail({
  data,
  heading,
  onBack,
  onResent,
  onDone,
}: {
  data: Saved;
  heading: HeadingRef;
  onBack: () => void;
  onResent: (at: number) => void;
  onDone: (patch: Partial<Saved>) => void;
}) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);

  const wait = Math.max(0, Math.ceil((data.codeSentAt + RESEND_AFTER_MS - now) / 1000));

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    const digits = code;
    const form = e.currentTarget as HTMLFormElement;
    if (digits.length !== 6) {
      setError("Enter the 6 digits from the email.");
      return focusFirstInvalid(form);
    }
    setBusy(true);
    setError(null);
    try {
      const result = await signupApi.verify(data.signupId, digits);
      track("signup_email_verified");
      onDone({ token: result.signup_token, existing: result.existing_account });
    } catch (err) {
      const e = err as SignupError;
      const left = typeof e.data.attempts_left === "number" ? e.data.attempts_left : null;
      const base = e.fields.code ?? e.message;
      setError(left !== null ? `${base} ${left} ${left === 1 ? "try" : "tries"} left.` : base);
      focusFirstInvalid(form);
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    setNotice(null);
    setError(null);
    try {
      await signupApi.resend(data.signupId);
      onResent(Date.now());
      setNow(Date.now());
      setCode("");
      setNotice(`A new code is on its way to ${data.email}.`);
    } catch (err) {
      setError((err as SignupError).message);
    }
  }

  return (
    <form ref={formRef} onSubmit={submit} noValidate>
      <ScreenHeading heading={heading}>Check your email</ScreenHeading>
      {/* Proportional digits in prose: the page's tabular digits spread "6-digit" apart. */}
      <p className="mb-6 mt-2 text-pretty text-ink/80 [font-variant-numeric:proportional-nums]">
        We sent a 6-digit code to <strong className="font-semibold text-ink [overflow-wrap:anywhere]">{data.email}</strong>. It
        works for 15 minutes.
      </p>
      <div className="space-y-5">
        <div>
          <label htmlFor="code" className="mb-1.5 block font-heading text-[15px] font-bold">
            Code
          </label>
          <CodeField
            value={code}
            invalid={Boolean(error)}
            onChange={(next, pasted) => {
              setCode(next);
              if (error) setError(null);
              // All six arriving at once (paste, or the keyboard's one-time-code
              // suggestion) confirms straight away; typed digits wait for the button.
              if (pasted && next.length === 6) window.setTimeout(() => formRef.current?.requestSubmit(), 0);
            }}
          />
          <FieldError id="code-error">{error}</FieldError>
          {notice ? (
            <p role="status" className="mt-1.5 text-sm font-medium text-success-ink">
              {notice}
            </p>
          ) : null}
        </div>
        <PrimaryButton busy={busy} busyLabel="Checking…">
          Confirm my email
        </PrimaryButton>
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 text-[15px]">
          <button type="button" onClick={resend} disabled={wait > 0} className={linkClass}>
            {wait > 0 ? `Send a new code in ${wait}s` : "Send a new code"}
          </button>
          <button type="button" onClick={onBack} className={linkClass}>
            Wrong email? Change it
          </button>
        </div>
      </div>
    </form>
  );
}

/**
 * The 6-digit code as six slips. One real input lies over the cells (so
 * paste, autofill, the one-time-code keyboard suggestion, selection and
 * screen readers all behave as a normal field); the cells only draw it.
 */
function CodeField({
  value,
  invalid,
  onChange,
}: {
  value: string;
  invalid: boolean;
  onChange: (value: string, pasted: boolean) => void;
}) {
  const [focused, setFocused] = useState(false);
  const cursor = Math.min(value.length, 5);
  return (
    // Fluid cells: six fit the card on a 320px phone and stop growing at 3rem.
    <div className="relative w-full max-w-[22rem]">
      <div aria-hidden="true" className="flex items-center gap-1.5 sm:gap-2">
        {Array.from({ length: 6 }, (_, i) => {
          const digit = value[i];
          const here = focused && i === cursor && value.length < 6;
          const last = focused && value.length === 6 && i === 5;
          return (
            <Fragment key={i}>
              {/* Two halves of three are easier to check against the email. */}
              {i === 3 ? <span className="h-[3px] w-2 shrink-0 rounded-full bg-ink/40 sm:w-3" /> : null}
              <span
                className={`relative grid h-14 min-w-0 max-w-12 flex-1 place-items-center rounded-nb border-2 font-mono text-[1.75rem] font-bold leading-none transition-[box-shadow,border-color] duration-100 sm:h-16 sm:text-[2rem] ${
                  invalid ? "border-accent-2-ink bg-wash-danger" : "border-ink bg-paper-field"
                } ${here || last ? "shadow-[0_0_0_3px_var(--color-accent-1)]" : digit ? "shadow-nb-sm" : ""}`}
              >
                {digit ?? (here ? null : <span className="h-1.5 w-1.5 rounded-full bg-ink/30" />)}
                {here ? (
                  <span className="absolute h-7 w-[2px] bg-accent-1 motion-safe:animate-[relay-caret_1s_steps(1)_infinite]" />
                ) : null}
              </span>
            </Fragment>
          );
        })}
      </div>
      <input
        id="code"
        value={value}
        onChange={(e) => {
          const next = e.target.value.replace(/\D/g, "").slice(0, 6);
          onChange(next, next.length - value.length > 1);
        }}
        onFocus={(e) => {
          setFocused(true);
          // Always type at the end: the cells have no caret of their own to move.
          const end = e.target.value.length;
          e.target.setSelectionRange(end, end);
        }}
        onBlur={() => setFocused(false)}
        onSelect={(e) => {
          const el = e.currentTarget;
          if (el.selectionStart === el.selectionEnd && el.selectionStart !== el.value.length) {
            el.setSelectionRange(el.value.length, el.value.length);
          }
        }}
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]*"
        // No maxLength: a pasted "123 456" must keep all six digits; onChange trims.
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? "code-error" : "code-hint"}
        className="absolute inset-0 h-full w-full cursor-text rounded-nb bg-transparent font-mono text-transparent caret-transparent outline-none selection:bg-transparent [-webkit-text-fill-color:transparent]"
      />
      <span id="code-hint" className="sr-only">
        6 digits
      </span>
    </div>
  );
}

/* ── 3–4. Your school, then setting it up ─────────────────────────── */

type AddressState =
  | { kind: "idle" }
  | { kind: "checking" }
  | { kind: "free" }
  | { kind: "taken"; reason: string; suggestion: string | null };

function slugifyState(state: string) {
  return state.toLowerCase().replace(/[^a-z]+/g, "-").replace(/^-|-$/g, "");
}

/** Field errors from creating the school that belong on screen 3 (name, address, state). */
const SCHOOL_FIELDS = ["school_name", "slug", "state"] as const;

/*
 * Screen 3 is the one permanent choice: the school's name and its address,
 * with the address shown large, as staff and parents will see it. State sits
 * here because a taken address is offered a state-based alternative.
 * Screen 4 is the rest: sections, the password and the terms.
 */
function SchoolName({
  data,
  heading,
  update,
  initialErrors,
  onDone,
}: {
  data: Saved;
  heading: HeadingRef;
  update: (patch: Partial<Saved>) => void;
  initialErrors: Record<string, string>;
  onDone: () => void;
}) {
  const [errors, setErrors] = useState<Record<string, string>>(initialErrors);
  const [address, setAddress] = useState<AddressState>({ kind: "idle" });

  const clearError = (key: string) => {
    if (errors[key]) setErrors((prev) => without(prev, key));
  };

  // Errors handed back from screen 4: put focus on the first one.
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (Object.keys(initialErrors).length) focusFirstInvalid(form.current);
  }, [initialErrors]);

  // The state only shapes the suggestion for a taken address, so choosing
  // one must not re-run the check (Continue would then say "still checking").
  const stateRef = useRef(data.state);
  stateRef.current = data.state;

  // Check the address 400 ms after typing stops.
  useEffect(() => {
    const slug = data.slug;
    if (slug.length < 3) {
      setAddress({ kind: "idle" });
      return;
    }
    setAddress({ kind: "checking" });
    let stale = false;
    const t = window.setTimeout(async () => {
      try {
        const result = await signupApi.checkAddress(slug);
        if (stale) return;
        if (result.available) {
          setAddress({ kind: "free" });
          return;
        }
        let suggestion: string | null = null;
        if (result.reason.startsWith("A school already uses")) {
          const region = slugifyState(stateRef.current);
          const withState = region ? `${slug}-${region}` : "";
          suggestion = withState && withState.length <= 40 && withState !== slug ? withState : `${slug.slice(0, 38)}-2`;
        }
        setAddress({ kind: "taken", reason: result.reason, suggestion });
      } catch {
        if (!stale) setAddress({ kind: "idle" });
      }
    }, 400);
    return () => {
      stale = true;
      window.clearTimeout(t);
    };
  }, [data.slug]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!data.schoolName.trim()) local.school_name = "Enter your school's name.";
    if (!data.state) local.state = "Choose your state.";
    if (data.slug.length < 3) local.slug = "Choose an address of at least 3 characters.";
    else if (address.kind === "taken") local.slug = address.reason;
    else if (address.kind === "checking") local.slug = "Still checking that address. Try again in a moment.";
    setErrors(local);
    if (Object.keys(local).length) return focusFirstInvalid(e.currentTarget as HTMLFormElement);
    onDone();
  }

  const addressId = "address";
  const repeatsStatus = address.kind === "taken" && errors.slug === address.reason;
  const addressDescribedBy = [`${addressId}-status`, errors.slug && !repeatsStatus ? `${addressId}-error` : ""]
    .filter(Boolean)
    .join(" ");

  return (
    <form ref={form} onSubmit={submit} noValidate>
      <ScreenHeading heading={heading}>Your school</ScreenHeading>
      <p className="mb-6 mt-2 text-pretty text-ink/80">
        Email confirmed{data.firstName ? `, ${data.firstName}` : ""}. First, the school&apos;s name and its web address.
      </p>
      <div className="space-y-5">
        <TextField
          id="school-name"
          label="School name"
          autoComplete="organization"
          placeholder="Bright Stars Academy"
          value={data.schoolName}
          onChange={(e) => {
            const schoolName = e.target.value;
            update(data.slugTouched ? { schoolName } : { schoolName, slug: suggestSlug(schoolName) });
            clearError("school_name");
            if (!data.slugTouched) clearError("slug");
          }}
          error={errors.school_name}
        />

        <SelectField
          id="state"
          label="State"
          value={data.state}
          onChange={(e) => {
            update({ state: e.target.value });
            clearError("state");
          }}
          error={errors.state}
        >
          <option value="" disabled>
            Choose a state
          </option>
          {NG_STATES.map((s) => (
            <option key={s} value={s}>
              {s === "FCT" ? "FCT (Abuja)" : s}
            </option>
          ))}
        </SelectField>

        <div>
          <label htmlFor={addressId} className="mb-1.5 block font-heading text-[15px] font-bold">
            Web address
          </label>
          <div
            className={`flex items-stretch overflow-hidden rounded-nb border-2 bg-paper-field focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-2 focus-within:outline-accent-1 ${
              errors.slug || address.kind === "taken" ? "border-accent-2-ink" : "border-ink"
            }`}
          >
            <input
              id={addressId}
              value={data.slug}
              onChange={(e) => {
                update({ slug: cleanSlugInput(e.target.value), slugTouched: true });
                clearError("slug");
              }}
              inputMode="url"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              autoComplete="off"
              placeholder="bright-stars"
              aria-invalid={errors.slug || address.kind === "taken" ? true : undefined}
              aria-describedby={addressDescribedBy}
              size={1}
              className="w-full min-w-0 flex-1 bg-transparent px-3 py-2.5 font-mono text-[16px] outline-none placeholder:text-ink/65"
            />
            <span className="flex shrink-0 items-center border-l-2 border-ink bg-kraft px-3 font-mono text-[15px] text-ink/80">
              .{SCHOOL_DOMAIN}
            </span>
          </div>
          <AddressStatus
            id={`${addressId}-status`}
            slug={data.slug}
            state={address}
            onUse={(slug) => {
              update({ slug, slugTouched: true });
              clearError("slug");
            }}
          />
          {/* A taken address already says why in the status line; don't repeat it. */}
          <FieldError id={`${addressId}-error`}>
            {address.kind === "taken" && errors.slug === address.reason ? null : errors.slug}
          </FieldError>
        </div>

        <PrimaryButton busy={false} busyLabel="">
          Continue
        </PrimaryButton>
      </div>
    </form>
  );
}

function SchoolSetup({
  data,
  heading,
  update,
  onBack,
  onSchoolErrors,
  onExpired,
  onDone,
}: {
  data: Saved;
  heading: HeadingRef;
  update: (patch: Partial<Saved>) => void;
  onBack: () => void;
  /** Creating failed on the name, address or state: back to screen 3 with these. */
  onSchoolErrors: (errors: Record<string, string>) => void;
  onExpired: () => void;
  onDone: () => void;
}) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [terms, setTerms] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [alert, setAlert] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [busy, setBusy] = useState(false);

  const clearError = (key: string) => {
    if (errors[key]) setErrors((prev) => without(prev, key));
  };

  function toggleSection(section: Section) {
    const has = data.sections.includes(section);
    const order: Section[] = ["nursery", "primary", "jss", "ss"];
    const next = has ? data.sections.filter((s) => s !== section) : [...data.sections, section];
    update({ sections: order.filter((s) => next.includes(s)) });
    clearError("sections");
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!data.sections.length) local.sections = "Choose at least one: Nursery, Primary, JSS or SS.";
    if (!password) local.password = data.existing ? "Enter your Kowe password." : "Choose a password.";
    else if (!data.existing && password.length < 8) local.password = "Use at least 8 characters.";
    if (!terms) local.terms_accepted = "Agree to the Terms and Privacy Policy to continue.";
    const form = e.currentTarget as HTMLFormElement;
    setErrors(local);
    setAlert(null);
    if (Object.keys(local).length) return focusFirstInvalid(form);

    setBusy(true);
    try {
      await signupApi.create({
        signup_token: data.token,
        school_name: data.schoolName.trim(),
        slug: data.slug,
        sections: data.sections,
        state: data.state,
        password,
        terms_accepted: true,
      });
      track("signup_school_submitted", { sections: data.sections });
      onDone();
    } catch (err) {
      const e = err as SignupError;
      track("signup_failed", { stage: "create" });
      if (e.fields.signup_token) {
        setExpired(true);
        return;
      }
      const schoolErrors = Object.fromEntries(
        SCHOOL_FIELDS.filter((key) => e.fields[key]).map((key) => [key, e.fields[key]]),
      );
      if (Object.keys(schoolErrors).length) {
        onSchoolErrors(schoolErrors);
        return;
      }
      setErrors(e.fields);
      setAlert(e.fields.detail ?? (Object.keys(e.fields).length ? null : e.message));
      if (e.fields.password) setPassword("");
      focusFirstInvalid(form);
    } finally {
      setBusy(false);
    }
  }

  if (expired) {
    return (
      <div>
        <ScreenHeading heading={heading}>This sign-up has expired</ScreenHeading>
        <p className="mb-6 mt-2 text-pretty text-ink/80">
          For your security, a confirmed email only holds for an hour. Start again and we&apos;ll send a new code. Your answers are kept.
        </p>
        <button
          type="button"
          onClick={onExpired}
          className="nb-interactive inline-flex w-full items-center justify-center rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg"
        >
          Start again
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} noValidate>
      <ScreenHeading heading={heading}>Set up {data.schoolName.trim() || "your school"}</ScreenHeading>
      <p className="mb-6 mt-2 text-pretty text-ink/80">
        Last step. We&apos;ll build <span className="font-mono [overflow-wrap:anywhere]">{data.slug}.{SCHOOL_DOMAIN}</span> when you
        press Create.{" "}
        <button type="button" onClick={onBack} className={linkClass}>
          Change the name or address
        </button>
      </p>
      <FormAlert>{alert}</FormAlert>
      <div className="space-y-5">
        <fieldset aria-describedby={errors.sections ? "sections-error" : undefined}>
          <legend className="mb-1.5 font-heading text-[15px] font-bold">Sections you run</legend>
          <div className="flex flex-wrap gap-2.5">
            {(Object.keys(SECTION_LABELS) as Section[]).map((section) => {
              const on = data.sections.includes(section);
              return (
                <label
                  key={section}
                  className={`flex cursor-pointer items-center gap-2 rounded-nb border-2 border-ink py-2.5 pl-3 pr-4 font-heading font-bold transition-[background-color,box-shadow] has-[:focus-visible]:outline has-[:focus-visible]:outline-[3px] has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent-1 ${
                    on ? "bg-accent-1 text-white shadow-nb-sm" : "bg-paper-field hover:bg-paper-tint"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={() => toggleSection(section)}
                    aria-invalid={errors.sections ? true : undefined}
                    aria-describedby={errors.sections ? "sections-error" : undefined}
                    className="sr-only"
                  />
                  <span
                    aria-hidden="true"
                    className="grid h-5 w-5 shrink-0 place-items-center rounded-nb-sm border-2 border-ink bg-paper-field"
                  >
                    {on && (
                      <svg width="12" height="12" viewBox="0 0 12 12">
                        <path d="M2.5 6.2 5 8.6l4.5-5" fill="none" stroke="var(--color-ink)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    )}
                  </span>
                  {SECTION_LABELS[section]}
                </label>
              );
            })}
          </div>
          <p className="mt-1.5 text-sm text-ink/75">We&apos;ll add their classes, each with arm A. You can change them later.</p>
          <FieldError id="sections-error">{errors.sections}</FieldError>
        </fieldset>

        <div>
          <label htmlFor="password" className="mb-1.5 block font-heading text-[15px] font-bold">
            {data.existing ? "Your Kowe password" : "Choose a password"}
          </label>
          <div className="relative">
            <input
              id="password"
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                clearError("password");
              }}
              autoComplete={data.existing ? "current-password" : "new-password"}
              aria-invalid={errors.password ? true : undefined}
              aria-describedby={`password-hint${errors.password ? " password-error" : ""}`}
              className={`${fieldClass} pr-20`}
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-pressed={showPassword}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-nb-sm px-2.5 py-1.5 text-sm font-semibold underline decoration-accent-1 decoration-2 underline-offset-[3px] hover:bg-paper-tint"
            >
              {showPassword ? "Hide" : "Show"}
            </button>
          </div>
          <p id="password-hint" className="mt-1.5 text-sm text-ink/75">
            {data.existing
              ? "This email already has a Kowe account, for example at another school. Enter its current password."
              : "At least 8 characters. You'll use it to sign in to your school."}
          </p>
          <FieldError id="password-error">{errors.password}</FieldError>
        </div>

        <div>
          <label className="flex cursor-pointer items-start gap-3 text-[15px]">
            <input
              type="checkbox"
              checked={terms}
              onChange={(e) => {
                setTerms(e.target.checked);
                clearError("terms_accepted");
              }}
              aria-invalid={errors.terms_accepted ? true : undefined}
              aria-describedby={errors.terms_accepted ? "terms-error" : undefined}
              className="mt-0.5 h-5 w-5 shrink-0 accent-[var(--color-accent-1)]"
            />
            <span>
              I agree to the <PolicyLink href={TERMS_URL}>Terms</PolicyLink> and the{" "}
              <PolicyLink href={PRIVACY_URL}>Privacy Policy</PolicyLink>.
            </span>
          </label>
          <FieldError id="terms-error">{errors.terms_accepted}</FieldError>
        </div>

        <PrimaryButton busy={busy} busyLabel="Creating your school…">
          Create my school
        </PrimaryButton>
      </div>
    </form>
  );
}

/**
 * A policy the owner agrees to. It opens in a new tab so the half-filled form
 * stays put. Without a URL (local, preview) the words stay plain text rather
 * than a link that goes nowhere; production builds require both URLs.
 */
function PolicyLink({ href, children }: { href: string; children: React.ReactNode }) {
  if (!href) return <>{children}</>;
  return (
    <a href={href} target="_blank" rel="noopener" className={linkClass}>
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

function AddressStatus({
  id,
  slug,
  state,
  onUse,
}: {
  id: string;
  slug: string;
  state: AddressState;
  onUse: (slug: string) => void;
}) {
  let body: React.ReactNode;
  if (state.kind === "checking") {
    body = <span className="text-ink/70">Checking {slug}.{SCHOOL_DOMAIN}…</span>;
  } else if (state.kind === "free") {
    body = (
      <>
        <span className="flex items-start gap-1.5 font-medium text-success-ink">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="mt-0.5 shrink-0">
            <path d="M3 8.4 6.4 11.5 13 4.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span>It&apos;s free.</span>
        </span>
        {/* The caution is not good news, so it isn't green. */}
        <span className="mt-1 block text-pretty text-ink/80">
          Staff and parents will sign in here. Pick carefully: changing it later means asking Kowe.
        </span>
      </>
    );
  } else if (state.kind === "taken") {
    body = (
      <span className="block text-accent-2-ink">
        <span className="font-medium">{state.reason}</span>
        {state.suggestion ? (
          <>
            {" "}
            <button type="button" onClick={() => onUse(state.suggestion!)} className={`${linkClass} text-ink`}>
              Use <span className="font-mono">{state.suggestion}</span>
            </button>
          </>
        ) : null}
      </span>
    );
  } else {
    body = <span className="text-ink/75">Lowercase letters, numbers and hyphens.</span>;
  }
  return (
    <p id={id} aria-live="polite" className="mt-1.5 min-h-[1.25rem] text-sm">
      {body}
    </p>
  );
}

/* ── 5. Building ──────────────────────────────────────────────────── */

/** Past this, the wait says so and shows the time. */
const LONGER_MS = 30_000;
/** Past this, help appears: refreshing is safe, and how to reach Kowe. */
const GIVE_UP_MS = 90_000;
/** Seconds "Your school is ready" counts down before opening the school. */
const READY_COUNTDOWN_S = 8;
/** The welcome hand-off link lasts 2 minutes; past this, Open fetches a fresh one. */
const HANDOFF_FRESH_MS = 90_000;

function elapsedLabel(ms: number) {
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function Building({
  data,
  heading,
  onStage,
  onExpired,
}: {
  data: Saved;
  heading: HeadingRef;
  onStage: (stage: SlipStage) => void;
  onExpired: () => void;
}) {
  const school = data.schoolName || "your school";
  const lines = [`Creating ${school}…`, "Setting up classes…", "Getting your admin account ready…"];
  const [line, setLine] = useState(0);
  const [failed, setFailed] = useState<string | null>(null);
  // The address was taken while building: only a fresh start can pick another.
  const [addressTaken, setAddressTaken] = useState(false);
  const [ready, setReady] = useState<{ target: string; shareUrl: string; at: number } | null>(null);
  const [expired, setExpired] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (failed || ready) return;
    const t = window.setInterval(() => setLine((n) => Math.min(n + 1, lines.length - 1)), 2400);
    return () => window.clearInterval(t);
  }, [failed, ready, lines.length]);

  // A visible clock once it runs long, so a slow build never looks frozen.
  useEffect(() => {
    if (failed || ready) return;
    const started = Date.now();
    setElapsed(0);
    const t = window.setInterval(() => setElapsed(Date.now() - started), 1000);
    return () => window.clearInterval(t);
  }, [failed, ready, attempt]);

  // Poll every 2 s until ready or failed.
  useEffect(() => {
    if (failed || ready) return;
    onStage("building");
    let stop = false;
    let timer = 0;

    async function poll() {
      try {
        const status = await signupApi.status(data.token);
        if (stop) return;
        if (status.status === "ready") {
          // The hand-off, else the school's login, else find it from kowe.app.
          const target =
            status.welcome_url ??
            (status.school_url ? `${status.school_url}/login` : `/login?school=${encodeURIComponent(status.slug)}`);
          // The link staff and parents will use: the school's own address.
          const shareUrl = status.school_url ?? `https://${status.slug}.${SCHOOL_DOMAIN}`;
          setReady({ target, shareUrl, at: Date.now() });
          requestAnimationFrame(() => heading.current?.focus());
          onStage("ready");
          // Next time on kowe.app/login: "Continue to {school}" (login playbook D5).
          if (status.school_url) {
            rememberSchool({
              slug: status.slug,
              schoolName: data.schoolName || status.slug,
              loginUrl: `${status.school_url}/login`,
            });
          }
          clear();
          return;
        }
        if (status.status === "failed") {
          // The stamp stays at BUILDING: the school isn't lost, it's paused.
          setFailed(status.error ?? "We couldn't finish creating your school. Try again.");
          track("signup_failed", { stage: "provisioning" });
          return;
        }
      } catch (err) {
        if (stop) return;
        if ((err as SignupError).status === 404) {
          setExpired(true);
          return;
        }
        /* a dropped connection: keep polling */
      }
      timer = window.setTimeout(poll, 2000);
    }
    poll();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, [data.token, data.schoolName, attempt, failed, ready, onStage, heading]);

  // Open the school. The hand-off link only lasts 2 minutes, so an owner who
  // stayed to share gets a fresh one (the status call mints it).
  const openSchool = useCallback(async () => {
    if (!ready) return;
    let target = ready.target;
    if (Date.now() - ready.at > HANDOFF_FRESH_MS) {
      try {
        const status = await signupApi.status(data.token);
        if (status.welcome_url) target = status.welcome_url;
      } catch {
        /* the old link still lands on the school's sign-in */
      }
    }
    window.location.assign(target);
  }, [ready, data.token]);

  async function retry() {
    setRetrying(true);
    try {
      await signupApi.retry(data.token);
      setFailed(null);
      setLine(0);
      setAttempt((n) => n + 1);
    } catch (err) {
      const e = err as SignupError;
      if (e.fields.slug) {
        setAddressTaken(true);
        setFailed(`${e.fields.slug} Start again to choose another address. Your answers are kept.`);
      } else {
        setFailed(e.message);
      }
    } finally {
      setRetrying(false);
    }
  }

  const primary =
    "nb-interactive mt-6 inline-flex w-full items-center justify-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg disabled:cursor-wait disabled:opacity-80";

  // A new outcome takes focus, so keyboard and screen-reader users land on it.
  useEffect(() => {
    if (failed || expired) requestAnimationFrame(() => heading.current?.focus());
  }, [failed, expired, heading]);

  if (expired) {
    // The sign-up link timed out (it lasts an hour), but the build may have
    // finished: send the owner to their school's sign-in before a fresh start.
    return (
      <div>
        <ScreenHeading heading={heading}>This page has timed out</ScreenHeading>
        <p className="mt-2 text-ink/80">
          {data.schoolName || "Your school"} may already be built. Try signing in to it first, with your email and the password you chose.
        </p>
        <a href={`/login?school=${encodeURIComponent(data.slug)}`} className={primary}>
          <span className="text-balance text-center">
            Sign in to {school}
            <span aria-hidden="true">&nbsp;→</span>
          </span>
        </a>
        <p className="mt-4 text-[15px] text-ink/80">
          Not built yet?{" "}
          <button type="button" onClick={onExpired} className={linkClass}>
            Start again
          </button>
          . Your answers are kept.
        </p>
        <ContactLine />
      </div>
    );
  }

  const longer = !failed && !ready && elapsed >= LONGER_MS;
  const slow = !failed && !ready && elapsed >= GIVE_UP_MS;

  return (
    <div>
      <ScreenHeading heading={heading}>
        {failed ? "We hit a snag" : ready ? "Your school is ready" : "Building your school"}
      </ScreenHeading>
      <p role="status" aria-live="polite" className="mt-2 text-lg">
        {failed ?? (ready ? `${school} is live.` : lines[line])}
      </p>
      {!failed && !ready ? (
        <p className="mt-4 text-ink/75">
          {longer ? (
            <>
              Taking longer than usual{" "}
              <span className="font-mono tabular-nums" aria-hidden="true">
                ({elapsedLabel(elapsed)})
              </span>
              . Keep this page open.
            </>
          ) : (
            "Keep this page open. It usually takes under a minute."
          )}
        </p>
      ) : null}
      {ready ? <ReadyPanel school={school} shareUrl={ready.shareUrl} onOpen={openSchool} primary={primary} /> : null}
      {failed && !addressTaken ? (
        <p className="mt-3 text-ink/80">Your answers and email are saved. Nothing is lost by trying again.</p>
      ) : null}
      {failed && addressTaken ? (
        <button type="button" onClick={onExpired} className={primary}>
          Start again
        </button>
      ) : failed ? (
        <button type="button" onClick={retry} disabled={retrying} className={primary}>
          {retrying ? "Trying again…" : "Try again"}
        </button>
      ) : null}
      {slow ? (
        <p className="mt-5 text-[15px]">
          Refreshing this page is safe: it picks up where it left off.
        </p>
      ) : null}
      {slow || failed ? <ContactLine /> : null}
    </div>
  );
}

/**
 * The end of sign-up: the school's link, large, to copy or send to staff on
 * WhatsApp, then Open. It opens by itself after a short countdown unless the
 * owner copies, shares or asks to stay.
 */
function ReadyPanel({
  school,
  shareUrl,
  onOpen,
  primary,
}: {
  school: string;
  shareUrl: string;
  onOpen: () => void;
  primary: string;
}) {
  const [left, setLeft] = useState(READY_COUNTDOWN_S);
  const [staying, setStaying] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const host = shareUrl.replace(/^https?:\/\//, "").replace(/\/$/, "");
  const [sub, ...rest] = host.split(".");
  const message = `${school} is now on Kowe: ${shareUrl}. You'll get an invite to sign in.`;

  useEffect(() => {
    if (staying) return;
    if (left <= 0) {
      onOpen();
      return;
    }
    const t = window.setTimeout(() => setLeft((n) => n - 1), 1000);
    return () => window.clearTimeout(t);
  }, [left, staying, onOpen]);

  async function copy() {
    setStaying(true);
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied("Link copied.");
    } catch {
      setCopied(`Copy this link: ${shareUrl}`);
    }
    track("signup_link_copied");
  }

  const secondary =
    "nb-interactive inline-flex flex-1 items-center justify-center gap-2 rounded-nb border-2 border-ink bg-paper-field px-4 py-2.5 font-heading text-[15px] font-bold shadow-nb-sm hover:bg-paper-tint";

  return (
    <div>
      <div className="mt-5 rounded-nb border-2 border-ink bg-kraft px-4 py-3">
        <p className="text-sm font-medium text-ink/80">Staff and parents will sign in at</p>
        <p className="mt-1 font-mono text-lg font-bold leading-snug [overflow-wrap:anywhere] sm:text-2xl">
          {/* Short addresses never split at their hyphen; long ones may wrap. */}
          <span className={sub.length <= 22 ? "whitespace-nowrap" : undefined}>{sub}</span>
          <wbr />
          <span className="whitespace-nowrap font-medium text-ink/75">.{rest.join(".")}</span>
        </p>
        <div className="mt-3 flex flex-wrap gap-2.5">
          <button type="button" onClick={copy} className={secondary}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <rect x="5" y="5" width="8.5" height="8.5" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
              <path d="M10.5 3.2V3a1 1 0 0 0-1-1H3a1 1 0 0 0-1 1v6.5a1 1 0 0 0 1 1h.2" fill="none" stroke="currentColor" strokeWidth="1.8" />
            </svg>
            Copy link
          </button>
          <a
            href={`https://wa.me/?text=${encodeURIComponent(message)}`}
            target="_blank"
            rel="noopener"
            onClick={() => {
              setStaying(true);
              track("signup_link_shared", { via: "whatsapp" });
            }}
            className={secondary}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M3 13.2 3.8 10.6A5.6 5.6 0 1 1 6 12.6Z" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
            </svg>
            Share on WhatsApp
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </div>
        <p aria-live="polite" className="mt-2 min-h-[1.25rem] text-sm font-medium text-success-ink [overflow-wrap:anywhere]">
          {copied}
        </p>
      </div>

      <button type="button" onClick={onOpen} className={primary}>
        {/* One text run, so the arrow wraps with the last word on a phone. */}
        <span className="text-balance text-center">
          Open {school}
          <span aria-hidden="true">&nbsp;→</span>
        </span>
      </button>
      <p className="mt-3 min-h-[1.5rem] text-center text-[15px] text-ink/80">
        {staying ? (
          "Open it when you're ready."
        ) : (
          <>
            Opening in <span className="font-mono tabular-nums">{left}</span> s.{" "}
            <button type="button" onClick={() => setStaying(true)} className={linkClass}>
              Stay on this page
            </button>
          </>
        )}
      </p>
    </div>
  );
}

function ContactLine() {
  const wa = whatsappHref();
  if (!wa && !CONTACT_EMAIL) return null;
  return (
    <p className="mt-5 text-[15px]">
      Still stuck?{" "}
      {wa ? (
        <a href={wa} target="_blank" rel="noopener" className={linkClass}>
          Message us on WhatsApp
        </a>
      ) : null}
      {wa && CONTACT_EMAIL ? " or " : null}
      {CONTACT_EMAIL ? (
        <a href={`mailto:${CONTACT_EMAIL}`} className={linkClass}>
          email {CONTACT_EMAIL}
        </a>
      ) : null}
      .
    </p>
  );
}
