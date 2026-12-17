import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type BaseProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children">;

export type IconButtonProps = BaseProps & {
  /** Accessible name, also shown as the hover title's context. */
  "aria-label": string;
  /** Short hover title, e.g. "Edit". */
  title: string;
  /** One SVG path on a 24×24 grid, drawn as a 2px stroke. */
  path: string;
  tone?: "ink" | "danger";
};

/** Icon-only row action in the sidebar icons' line style. */
export function IconButton({ path, tone = "ink", className, type = "button", ...props }: IconButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        "nb-interactive inline-flex size-8 shrink-0 items-center justify-center rounded-[var(--radius-nb-sm)] border-2 border-transparent",
        "hover:border-ink hover:shadow-nb-sm",
        "disabled:pointer-events-none disabled:opacity-50",
        tone === "danger" ? "text-danger-ink hover:bg-wash-danger" : "text-ink hover:bg-paper-card",
        className,
      )}
      {...props}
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
        <path d={path} />
      </svg>
    </button>
  );
}

export type RowActionProps = BaseProps & {
  /** What the action applies to: "Efe Abubakar" → "Edit Efe Abubakar". */
  label: string;
};

const PEN = "M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4";
const TRASH = "M4 7h16M10 7V4h4v3M6 7l1 13h10l1-13M10 11v6M14 11v6";

/** Pen icon for a row's edit action. */
export function EditButton({ label, ...props }: RowActionProps) {
  return <IconButton path={PEN} aria-label={`Edit ${label}`} title="Edit" {...props} />;
}

/** Red trash-can icon for a row's delete action. */
export function DeleteButton({ label, ...props }: RowActionProps) {
  return <IconButton path={TRASH} tone="danger" aria-label={`Delete ${label}`} title="Delete" {...props} />;
}
