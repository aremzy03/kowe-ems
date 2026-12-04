import type { HTMLAttributes, TdHTMLAttributes, ThHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

/**
 * Phone layout for `stack`: the header row hides and each row becomes a small
 * card with its cells stacked, so action buttons wrap instead of being cut off.
 */
const STACK_ON_PHONE = cn(
  "max-sm:[&_thead]:hidden max-sm:[&_tbody]:block max-sm:[&_tr]:block",
  "max-sm:[&_tr]:px-1 max-sm:[&_tr]:py-2 max-sm:[&_td]:block max-sm:[&_td]:py-1",
);

export function Table({
  className,
  bare = false,
  stack = false,
  ...props
}: HTMLAttributes<HTMLTableElement> & {
  /** Inside a Card that already draws the border: no second frame. */
  bare?: boolean;
  /** Stack each row as a card on phones instead of scrolling sideways. */
  stack?: boolean;
}) {
  return (
    <div
      className={cn(
        "w-full overflow-x-auto",
        !bare && "rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card",
      )}
    >
      <table
        className={cn("w-full border-collapse text-left text-sm", stack && STACK_ON_PHONE, className)}
        {...props}
      />
    </div>
  );
}

export function THead({
  className,
  ...props
}: HTMLAttributes<HTMLTableSectionElement>) {
  return (
    <thead
      className={cn(
        "bg-kraft [&_th]:border-b-[1.5px] [&_th]:border-solid [&_th]:border-ink",
        className,
      )}
      {...props}
    />
  );
}

export function TBody({
  className,
  ...props
}: HTMLAttributes<HTMLTableSectionElement>) {
  return (
    <tbody
      className={cn(
        "[&_tr]:border-b [&_tr]:border-rule [&_tr:last-child]:border-b-0 [&_tr:hover]:bg-ink/[0.03]",
        className,
      )}
      {...props}
    />
  );
}

export function TR({
  className,
  ...props
}: HTMLAttributes<HTMLTableRowElement>) {
  return (
    <tr className={className} {...props} />
  );
}

export function TH({
  className,
  ...props
}: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th
      className={cn("px-3 py-2 font-semibold text-ink", className)}
      style={{ fontFamily: "var(--font-heading)" }}
      {...props}
    />
  );
}

export function TD({
  className,
  ...props
}: TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("px-3 py-2 text-ink", className)} {...props} />;
}
