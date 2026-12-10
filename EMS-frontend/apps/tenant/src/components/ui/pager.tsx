import { Button } from "./button";
import { cn } from "@/lib/cn";

export type PagerProps = {
  /** Names the list for screen readers: "Invoices" → "Invoices pages". */
  label: string;
  page: number;
  pageSize: number;
  /** Total rows across every page. */
  count: number;
  onPage: (page: number) => void;
  /** True while a page is loading: buttons wait. */
  busy?: boolean;
  /** Row noun, singular and plural. Default ["row", "rows"]. */
  noun?: [string, string];
  className?: string;
};

const fmt = (n: number) => n.toLocaleString("en-NG");

/** "Showing 51–100 of 1,240", or "12 rows" / "No rows" when one page holds everything. */
export function pagerSummary(page: number, pageSize: number, count: number, noun: [string, string]) {
  if (count <= 0) return `No ${noun[1]}`;
  if (count <= pageSize) return `${fmt(count)} ${count === 1 ? noun[0] : noun[1]}`;
  const first = (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, count);
  return `Showing ${fmt(first)}–${fmt(last)} of ${fmt(count)}`;
}

/**
 * Previous / "Page n of m" / Next for a server-paged table (pagination D1).
 * Quiet end of the intensity dial: secondary buttons, no flourish. The
 * controls hide when one page holds everything; the count line stays.
 */
export function Pager({
  label,
  page,
  pageSize,
  count,
  onPage,
  busy = false,
  noun = ["row", "rows"],
  className,
}: PagerProps) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  const current = Math.min(Math.max(1, page), pages);
  return (
    <nav
      aria-label={`${label} pages`}
      className={cn("flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm", className)}
    >
      <p className="text-ink/70 tabular-nums" aria-live="polite">
        {pagerSummary(current, pageSize, count, noun)}
      </p>
      {pages > 1 ? (
        <div className="flex w-full items-center justify-between gap-3 sm:w-auto sm:justify-end">
          <Button
            variant="secondary"
            size="sm"
            className="min-h-11 sm:min-h-0"
            disabled={busy || current <= 1}
            onClick={() => onPage(current - 1)}
          >
            Previous
          </Button>
          <span className="tabular-nums">
            Page {fmt(current)} of {fmt(pages)}
          </span>
          <Button
            variant="secondary"
            size="sm"
            className="min-h-11 sm:min-h-0"
            disabled={busy || current >= pages}
            onClick={() => onPage(current + 1)}
          >
            Next
          </Button>
        </div>
      ) : null}
    </nav>
  );
}
