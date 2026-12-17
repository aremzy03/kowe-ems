import { cn } from "@/lib/cn";

type KoweMarkProps = {
  className?: string;
  size?: number;
};

export function KoweMark({ className, size = 32 }: KoweMarkProps) {
  const src =
    size < 24 ? "/brand/kowe-symbol-small.svg" : "/brand/kowe-symbol.svg";
  // On the dark theme the indigo tile's cut-out ring would show charcoal, so
  // swap to the reversed tile: cream tile, indigo ring, as on dark stock.
  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- kit SVG; keep sharp without Image optimizer */}
      <img src={src} alt="" width={size} height={size} className={cn("shrink-0 dark:hidden", className)} aria-hidden />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src="/brand/kowe-symbol-reversed.svg"
        alt=""
        width={size}
        height={size}
        className={cn("hidden shrink-0 dark:inline", className)}
        aria-hidden
      />
    </>
  );
}

/** @deprecated Use KoweMark */
export const EmsMark = KoweMark;
