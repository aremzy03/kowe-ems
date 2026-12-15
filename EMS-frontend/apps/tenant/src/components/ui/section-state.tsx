import { cn } from "@/lib/cn";
import { Button } from "./button";

/**
 * Loading line for one dashboard section. Holds roughly the section's height
 * so the page doesn't jump when the data lands, and is announced politely.
 */
export function SectionLoading({
  label,
  className,
}: {
  label: string;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex min-h-40 items-center rounded-[var(--radius-nb-sm)] border border-dashed border-rule px-5 text-sm text-ink/70",
        className,
      )}
    >
      {label}
    </div>
  );
}

/** Failed section: what didn't load, the server's reason, and a retry. */
export function SectionError({
  what,
  error,
  onRetry,
  className,
}: {
  /** Lowercase noun: "collections", "attendance". */
  what: string;
  error?: Error | unknown | null;
  onRetry?: () => void;
  className?: string;
}) {
  const reason = error instanceof Error && error.message ? error.message : null;
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col gap-3 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-danger px-5 py-4 sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0 space-y-1">
        <p className="font-semibold">Couldn&apos;t load {what}.</p>
        {reason ? <p className="text-sm text-ink/80">{reason}</p> : null}
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry} className="self-start sm:self-center">
          Try again
        </Button>
      ) : null}
    </div>
  );
}
