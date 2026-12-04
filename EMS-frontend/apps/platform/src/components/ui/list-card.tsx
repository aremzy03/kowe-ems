import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type ListCardField = {
  label: string;
  value: ReactNode;
  /** Render the value in the mono face (IDs, codes, references). */
  mono?: boolean;
};

export type ListCardProps = {
  title: ReactNode;
  /** Small line under the title (e.g. a date). */
  meta?: ReactNode;
  /** Status badge(s), top right. */
  badge?: ReactNode;
  fields: ListCardField[];
  actions?: ReactNode;
  className?: string;
};

/**
 * One row of a list, laid out as a card. Used in place of table rows on
 * narrow screens, where a wide table would hide its right-hand columns.
 */
export function ListCard({ title, meta, badge, fields, actions, className }: ListCardProps) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card p-4",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p
            className="break-words font-semibold text-ink"
            style={{ fontFamily: "var(--font-heading)" }}
          >
            {title}
          </p>
          {meta ? <p className="mt-0.5 text-xs text-ink/65">{meta}</p> : null}
        </div>
        {badge ? <div className="flex shrink-0 flex-wrap justify-end gap-1">{badge}</div> : null}
      </div>
      {fields.length ? (
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          {fields.map((field) => (
            <div key={field.label} className="contents">
              <dt className="text-ink/65">{field.label}</dt>
              <dd
                className="min-w-0 break-words text-ink"
                style={field.mono ? { fontFamily: "var(--font-mono)" } : undefined}
              >
                {field.value}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      {actions ? <div className="mt-4 flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}
