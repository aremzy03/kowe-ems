import { cn } from "@/lib/cn";

type KoweLockupProps = {
  className?: string;
  width?: number;
  reversed?: boolean;
};

const ASPECT = 861 / 256;

export function KoweLockup({
  className,
  width = 200,
  reversed = false,
}: KoweLockupProps) {
  const w = Math.max(width, 96);
  const h = Math.round(w / ASPECT);
  const cls = cn("mx-auto h-auto max-w-full", className);
  if (reversed) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src="/brand/kowe-horizontal-reversed.svg" alt="Kowe" width={w} height={h} className={cls} />;
  }
  // Full colour on paper, the reversed lockup (cream tile and wordmark) on the dark theme.
  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/brand/kowe-horizontal.svg" alt="Kowe" width={w} height={h} className={cn(cls, "dark:hidden")} />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src="/brand/kowe-horizontal-reversed.svg"
        alt="Kowe"
        width={w}
        height={h}
        className={cn(cls, "hidden dark:inline")}
      />
    </>
  );
}
