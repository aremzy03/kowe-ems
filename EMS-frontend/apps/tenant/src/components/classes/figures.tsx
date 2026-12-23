import { Badge, type BadgeVariant } from "@/components/ui";
import type { ResultsStatus } from "@/lib/api/classes";

/** "92.5%" from the API's "92.50"; null when nothing is marked. */
export function percent(value: string | null): string | null {
  return value === null ? null : `${score(value)}%`;
}

/** "64.3" from "64.30": one decimal is enough to compare arms. */
export function score(value: string | null): string | null {
  if (value === null) return null;
  const number = Number(value);
  return Number.isFinite(number) ? String(Math.round(number * 10) / 10) : value;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en-NG")} ${count === 1 ? one : many}`;
}

/** "A", "A and B", "A, B and C". */
export function joinNames(names: string[]): string {
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * A figure, or why there isn't one: in words, or with ``dash`` as a dash that
 * screen readers hear as words. Long tables use the dash under a ``DashNote``.
 */
export function Figure({ value, empty, dash = false }: { value: string | null; empty: string; dash?: boolean }) {
  if (value !== null) return <>{value}</>;
  if (!dash) return <span className="font-body text-xs text-ink/70">{empty}</span>;
  return (
    <span className="text-ink/70">
      <span aria-hidden>—</span>
      <span className="sr-only">{empty}</span>
    </span>
  );
}

/** Says what the dashes in a long table mean. */
export function DashNote({ children }: { children: string }) {
  return (
    <p className="border-t border-rule px-4 py-2 text-xs text-ink/70 sm:px-3">
      <span aria-hidden>—</span> means {children}.
    </p>
  );
}

const RESULTS: Record<ResultsStatus, { label: string; variant: BadgeVariant }> = {
  not_computed: { label: "Not computed", variant: "default" },
  computed: { label: "Computed", variant: "info" },
  part_published: { label: "Part published", variant: "warning" },
  published: { label: "Published", variant: "success" },
};

export function ResultsStatusBadge({ status }: { status: ResultsStatus }) {
  const meta = RESULTS[status];
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}
