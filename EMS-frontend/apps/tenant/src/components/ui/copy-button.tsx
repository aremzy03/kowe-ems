"use client";

import { cn } from "@/lib/cn";

export type CopyButtonProps = {
  /** What gets copied, for the accessible name: "Copy linking code ABC123". */
  label: string;
  copied: boolean;
  onCopy: () => void;
  className?: string;
};

const COPY = "M9 9h10v11H9V9zM5 15V4h10";
const CHECK = "M5 12.5l4.5 4.5L19 7.5";

/** Icon-only copy button; turns into a tick once copied. */
export function CopyButton({ label, copied, onCopy, className }: CopyButtonProps) {
  return (
    <button
      type="button"
      onClick={onCopy}
      aria-label={copied ? `Copied ${label}` : `Copy ${label}`}
      title={copied ? "Copied" : "Copy"}
      className={cn(
        "nb-interactive inline-flex size-8 shrink-0 items-center justify-center rounded-[var(--radius-nb-sm)] border-2 border-transparent text-ink",
        "hover:border-ink hover:bg-paper-card hover:shadow-nb-sm",
        copied && "text-success-ink",
        className,
      )}
    >
      <svg
        viewBox="0 0 24 24"
        aria-hidden
        className="size-[18px]"
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d={copied ? CHECK : COPY} />
      </svg>
      <span className="sr-only" aria-live="polite">
        {copied ? "Copied" : ""}
      </span>
    </button>
  );
}
