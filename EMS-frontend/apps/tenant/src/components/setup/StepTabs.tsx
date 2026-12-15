"use client";

import { Button } from "@/components/ui";
import { cn } from "@/lib/cn";

export function TabCheck() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className="size-4 shrink-0 text-success" fill="none">
      <path
        d="M5 12.5l4.5 4.5L19 7.5"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export type StepTab<K extends string> = { key: K; label: string };

/**
 * Numbered tabs for a page set up in order (academics, assignments).
 * Finished tabs get a tick; arrow keys, Home and End move between tabs.
 * Panels are ``tab-panel-<key>``, labelled by the tab ``tab-<key>``.
 */
export function StepTabs<K extends string>({
  items,
  tab,
  onChange,
  counts,
  done,
  label,
}: {
  items: StepTab<K>[];
  tab: K;
  onChange: (tab: K) => void;
  counts?: Partial<Record<K, number | undefined>>;
  /** Null while loading, so nothing is marked done or to-do too early. */
  done: Record<K, boolean> | null;
  label: string;
}) {
  function moveFrom(index: number, key: string) {
    const last = items.length - 1;
    const target =
      key === "ArrowRight" ? (index === last ? 0 : index + 1)
      : key === "ArrowLeft" ? (index === 0 ? last : index - 1)
      : key === "Home" ? 0
      : key === "End" ? last
      : null;
    if (target === null) return false;
    const next = items[target].key;
    onChange(next);
    document.getElementById(`tab-${next}`)?.focus();
    return true;
  }

  return (
    <div role="tablist" aria-label={label} className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1">
      {items.map((item, i) => {
        const active = item.key === tab;
        const count = counts?.[item.key];
        const finished = done?.[item.key];
        return (
          <button
            key={item.key}
            type="button"
            role="tab"
            id={`tab-${item.key}`}
            aria-selected={active}
            aria-controls={active ? `tab-panel-${item.key}` : undefined}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(item.key)}
            onKeyDown={(event) => {
              if (moveFrom(i, event.key)) event.preventDefault();
            }}
            className={cn(
              "inline-flex min-h-11 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[var(--radius-nb-sm)] border px-3 font-heading text-sm",
              active
                ? "border-ink bg-paper-card font-semibold text-ink shadow-nb-sm"
                : "border-transparent font-medium text-ink/75 hover:bg-paper-tint/70 hover:text-ink",
            )}
          >
            <span className="text-ink/70">{i + 1}.</span>
            {item.label}
            {count !== undefined ? <span className="font-mono text-xs text-ink/70">{count}</span> : null}
            {finished ? <TabCheck /> : null}
            {done ? <span className="sr-only">{finished ? ", done" : ", still to do"}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

/** The one thing to do next on a page, with a button that goes straight to it. */
export type NextAction<K extends string = string> = {
  tab: K;
  text: string;
  button: string;
  go: () => void;
};

export function NextStepLine({ action, doneText }: { action: NextAction | null; doneText: string }) {
  if (!action) {
    return (
      <div className="flex items-start gap-2 rounded-[var(--radius-nb)] border border-rule bg-wash-success px-4 py-3 text-sm text-ink">
        <TabCheck />
        <p>{doneText}</p>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-[var(--radius-nb)] border border-ink bg-paper-card px-4 py-3">
      <p className="min-w-0 max-w-prose text-sm text-ink">
        <span className="font-semibold">Next: </span>
        {action.text}
      </p>
      <Button size="sm" className="min-h-11" onClick={action.go}>
        {action.button}
      </Button>
    </div>
  );
}
