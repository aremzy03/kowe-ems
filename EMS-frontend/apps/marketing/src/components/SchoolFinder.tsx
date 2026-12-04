"use client";

import { useId, useState } from "react";
import { SCHOOL_DOMAIN, isValidSlug, normaliseSlug, schoolLoginUrl } from "@/lib/site";

/**
 * Staff and parents type their school's web address and go to its login page.
 * Shown but switched off until schools are live: pass `live` to turn it on.
 */
export function SchoolFinder({ live = false }: { live?: boolean }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!live) return;
    const slug = normaliseSlug(value);
    if (!slug) {
      setError("Type your school's web name, the part before ." + SCHOOL_DOMAIN + ".");
      return;
    }
    if (!isValidSlug(slug)) {
      setError("Use only letters, numbers and hyphens, as in greenfield-college.");
      return;
    }
    setError(null);
    window.location.assign(schoolLoginUrl(slug));
  };

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md">
      <fieldset disabled={!live} className="min-w-0">
        <label htmlFor={`${id}-slug`} className="flex items-center gap-2 font-heading text-lg font-bold">
          Log in to your school
          {!live && (
            <span className="rounded-nb-sm border border-paper/40 px-1.5 py-px font-mono text-[11px] font-normal uppercase tracking-wide text-paper/75">
              Soon
            </span>
          )}
        </label>
        <p id={`${id}-hint`} className="mt-1 text-sm text-paper/80">
          {live ? "For staff and parents of schools already on Kowe." : "School logins open here when Kowe launches."}
        </p>
        <div className="mt-3 flex items-stretch overflow-hidden rounded-nb border-2 border-paper bg-paper-field text-ink focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-[3px] focus-within:outline-accent-2 has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-45">
          <input
            id={`${id}-slug`}
            name="school"
            type="text"
            inputMode="url"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            autoComplete="off"
            placeholder="your-school"
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              if (error) setError(null);
            }}
            aria-describedby={`${id}-hint${error ? ` ${id}-error` : ""}`}
            aria-invalid={error ? true : undefined}
            size={1}
            className="w-full min-w-0 flex-1 bg-transparent disabled:cursor-not-allowed px-3 py-2.5 font-mono text-[15px] outline-none placeholder:text-ink/55"
          />
          <span className="flex shrink-0 items-center border-l border-rule bg-kraft px-2.5 font-mono text-[15px] text-ink/80">
            .{SCHOOL_DOMAIN}
          </span>
          <button
            type="submit"
            className="shrink-0 border-l-2 border-ink bg-accent-2 px-4 font-heading text-[15px] font-bold text-ink transition-colors hover:bg-[#ff8f63] disabled:cursor-not-allowed disabled:hover:bg-accent-2"
          >
            Go
          </button>
        </div>
        {error && (
          <p id={`${id}-error`} role="alert" className="mt-2 text-sm font-medium text-[#FFB59A]">
            {error}
          </p>
        )}
      </fieldset>
    </form>
  );
}
