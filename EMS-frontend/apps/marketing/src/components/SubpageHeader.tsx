/* eslint-disable @next/next/no-img-element -- static export serves the brand SVGs as files */
import Link from "next/link";

/** The slim header on kowe.app's task pages (/start, /login): logo home, and a way back. */
export function SubpageHeader() {
  return (
    <header className="border-b border-ink bg-paper">
      <div className="mx-auto flex h-[68px] max-w-[72rem] items-center justify-between gap-6 px-5 sm:px-8">
        <Link href="/" aria-label="Kowe home" className="shrink-0">
          <img src="/brand/kowe-horizontal.svg" alt="Kowe" width={108} height={32} className="h-8 w-auto" />
        </Link>
        <Link href="/" className="py-3 text-[15px] font-medium underline decoration-accent-1 decoration-2 underline-offset-[3px]">
          Back to kowe.app
        </Link>
      </div>
    </header>
  );
}
