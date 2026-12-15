import { ApiRequestError } from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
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

/** A next step people can act on; never "API error 500" or "Failed to fetch". */
function reasonFor(error: unknown): string | null {
  if (!error) return null;
  const offline =
    error instanceof TypeError || (error instanceof ApiRequestError && error.status === 0 && !error.detail);
  if (offline) return "Check your internet connection, then try again.";
  if (error instanceof ApiRequestError && error.status >= 500) {
    return "Something went wrong on our side. Try again in a moment.";
  }
  const text = formatApiError(error, "").replace(/^[.\s]+$/, "");
  return text || null;
}

/** Failed section: what didn't load, a reason people can act on, and a retry. */
export function SectionError({
  what,
  error,
  onRetry,
  compact = false,
  className,
}: {
  /** Lowercase noun: "collections", "attendance". */
  what: string;
  error?: Error | unknown | null;
  onRetry?: () => void;
  /** Always stacked, for narrow cards. */
  compact?: boolean;
  className?: string;
}) {
  const reason = reasonFor(error);
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col gap-3 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-danger",
        compact ? "px-3 py-3" : "px-5 py-4 sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0 space-y-1">
        <p className="font-semibold">Couldn&apos;t load {what}.</p>
        {reason ? <p className="text-sm text-ink/80">{reason}</p> : null}
      </div>
      {onRetry ? (
        <Button
          variant="secondary"
          size="sm"
          onClick={onRetry}
          className={compact ? "self-start" : "self-start sm:self-center"}
        >
          Try again
        </Button>
      ) : null}
    </div>
  );
}
