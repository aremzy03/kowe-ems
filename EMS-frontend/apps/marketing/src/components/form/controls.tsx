"use client";

import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";

/** Shared look for the /start and /login fields: paper field, 2px ink edge, indigo focus. */
export const fieldClass =
  "block w-full rounded-nb border-2 border-ink bg-paper-field px-3 py-2.5 text-[16px] text-ink placeholder:text-ink/65 outline-none transition-shadow focus-visible:outline-solid focus-visible:outline-[3px] focus-visible:outline-offset-2 focus-visible:outline-accent-1 aria-[invalid=true]:border-accent-2-ink aria-[invalid=true]:shadow-[inset_0_0_0_1px_var(--color-accent-2-ink)]";

/**
 * After a failed submit, move focus to the first field marked invalid, so
 * keyboard and screen-reader users land on the problem (its error is read
 * through aria-describedby). Waits a frame for React to mark the fields.
 */
export function focusFirstInvalid(form: HTMLFormElement | null) {
  requestAnimationFrame(() => {
    form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  });
}

/**
 * A field's error. `announce` makes it a live alert, for errors that arrive
 * while focus is already on the field (an async lookup), where moving focus
 * would announce nothing.
 */
export function FieldError({ id, announce, children }: { id: string; announce?: boolean; children?: ReactNode }) {
  if (!children) return null;
  return (
    <p id={id} role={announce ? "alert" : undefined} className="mt-1.5 flex items-start gap-1.5 text-sm font-medium text-accent-2-ink">
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="mt-0.5 shrink-0">
        <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <path d="M8 4.6v4.2M8 11.2v.2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
      <span>{children}</span>
    </p>
  );
}

type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  hint?: ReactNode;
  error?: string;
};

export function TextField({ id, label, hint, error, className = "", ...input }: TextFieldProps) {
  const describedBy = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block font-heading text-[15px] font-bold">
        {label}
      </label>
      <input id={id} aria-invalid={error ? true : undefined} aria-describedby={describedBy} className={fieldClass} {...input} />
      {hint ? (
        <p id={`${id}-hint`} className="mt-1.5 text-sm text-ink/75">
          {hint}
        </p>
      ) : null}
      <FieldError id={`${id}-error`}>{error}</FieldError>
    </div>
  );
}

type SelectFieldProps = SelectHTMLAttributes<HTMLSelectElement> & {
  id: string;
  label: string;
  error?: string;
  children: ReactNode;
};

export function SelectField({ id, label, error, children, className = "", ...select }: SelectFieldProps) {
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block font-heading text-[15px] font-bold">
        {label}
      </label>
      <div className="relative">
        <select
          id={id}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          className={`${fieldClass} appearance-none pr-10`}
          {...select}
        >
          {children}
        </select>
        <svg
          width="14"
          height="14"
          viewBox="0 0 14 14"
          aria-hidden="true"
          className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2"
        >
          <path d="M2.5 5 7 9.5 11.5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      <FieldError id={`${id}-error`}>{error}</FieldError>
    </div>
  );
}

export function PrimaryButton({ busy, children, busyLabel }: { busy: boolean; children: ReactNode; busyLabel: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="nb-interactive inline-flex w-full items-center justify-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg disabled:cursor-wait disabled:opacity-80 disabled:hover:translate-x-0 disabled:hover:translate-y-0 disabled:hover:shadow-nb"
    >
      {busy ? busyLabel : children}
      {!busy && (
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <path d="M3 9h11M10 4.5 14.5 9 10 13.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </button>
  );
}

/** A line above the form for errors that belong to no one field. */
export function FormAlert({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <div role="alert" className="mb-5 rounded-nb-sm border-2 border-ink bg-wash-danger px-3 py-2.5 text-[15px] font-medium">
      {children}
    </div>
  );
}

export const linkClass =
  "font-medium underline decoration-accent-1 decoration-2 underline-offset-[3px] hover:decoration-ink disabled:cursor-not-allowed disabled:no-underline disabled:text-ink/55";
