"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/*
 * The relay: one exam mark travels across the four desks that touch it.
 *
 * step 0  teacher's cell is empty, caret waiting
 * step 1  "5" typed
 * step 2  "52" typed
 * step 3  saved; total and grade worked out
 * step 4  admin presses Publish
 * step 5  published
 * step 6  parent's first WhatsApp message lands
 * step 7  report card attachment lands
 * step 8  parent pays the balance online; bursar's ledger closes
 */
const FINAL = 8;

/*
 * Steps are grouped by the desk they happen on. A desk's steps start once
 * the visitor can see most of it, so on a phone, where the desks stack,
 * each desk plays as it scrolls up, and on a laptop, where they sit in one
 * row under the hero, nothing plays while only their tops show.
 * A desk already scrolled past finishes at once instead of holding the
 * rest of the story. Delays are milliseconds after the desk's segment starts.
 */
const SEGMENTS: { desk: number; steps: [number, number][] }[] = [
  { desk: 0, steps: [[700, 1], [950, 2], [1600, 3]] },
  { desk: 1, steps: [[900, 4], [1250, 5]] },
  { desk: 2, steps: [[800, 6], [1500, 7]] },
  { desk: 3, steps: [[1300, 8]] },
];

/** A desk counts as reached once nearly all of it is on screen (its last lines carry the payoff)... */
const SEEN = 0.85;
/** ...or, for a desk taller than the screen, once its top is above this share of it. */
const TALL_TOP = 0.35;

function isReached(el: HTMLElement) {
  const r = el.getBoundingClientRect();
  const vh = window.innerHeight;
  const visible = Math.min(r.bottom, vh) - Math.max(r.top, 0);
  return visible >= r.height * SEEN || r.top < vh * TALL_TOP;
}

const sleep = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));

const DEMO_ROWS = [
  { name: "Adaeze Nwosu", exam: "55" },
  { name: "Ibrahim Musa", exam: "53" },
  { name: "Tobi Adeyemi", exam: null },
  { name: "Chiamaka Eze", exam: "49" },
  { name: "Femi Ogunleye", exam: "47" },
];

function prefersReducedMotion() {
  return (
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function Relay() {
  // The finished state renders on the server, so without JavaScript (and
  // under reduced motion) the visitor still sees the whole story.
  const [step, setStep] = useState(FINAL);
  // "playing" while the sequence runs; "done" once it has played through,
  // which is when the Replay stamp appears.
  const [phase, setPhase] = useState<"idle" | "playing" | "done">("idle");
  const run = useRef(0);
  const root = useRef<HTMLElement>(null);
  const desks = useRef<(HTMLElement | null)[]>([]);
  const cell = useRef<HTMLSpanElement>(null);
  const publish = useRef<HTMLDivElement>(null);
  const phone = useRef<HTMLDivElement>(null);
  const [chip, setChip] = useState<{ x: number; y: number; show: boolean }>({ x: 0, y: 0, show: false });

  /** Resolves once the desk is reached; "passed" if it is already above the screen. */
  const reach = (desk: number, id: number) =>
    new Promise<"here" | "passed" | "cancelled">((resolve) => {
      const check = () => {
        if (id !== run.current) return finish("cancelled");
        const el = desks.current[desk];
        if (!el) return finish("here");
        if (el.getBoundingClientRect().bottom <= 0) return finish("passed");
        if (isReached(el)) return finish("here");
      };
      const finish = (v: "here" | "passed" | "cancelled") => {
        window.removeEventListener("scroll", check);
        window.removeEventListener("resize", check);
        window.clearInterval(poll);
        resolve(v);
      };
      window.addEventListener("scroll", check, { passive: true });
      window.addEventListener("resize", check);
      // Catches a cancelled run and layout settling without a scroll event.
      const poll = window.setInterval(check, 400);
      check();
    });

  // Plays once. A replay (or unmount) bumps run, which stops the old pass.
  const play = useCallback(async () => {
    const id = ++run.current;
    if (prefersReducedMotion()) {
      setStep(FINAL);
      setPhase("idle");
      return;
    }
    setStep(0);
    setPhase("playing");
    for (const seg of SEGMENTS) {
      const where = await reach(seg.desk, id);
      if (where === "cancelled" || id !== run.current) return;
      if (where === "passed") {
        setStep(seg.steps[seg.steps.length - 1][1]);
        continue;
      }
      let last = 0;
      for (const [at, s] of seg.steps) {
        await sleep(at - last);
        last = at;
        if (id !== run.current) return;
        setStep(s);
      }
    }
    setPhase("done");
    // reach() only reads refs; play stays stable across renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Rewind before the first paint after hydration, so the relay never
  // blanks out later, mid-scroll, in front of the visitor.
  useLayoutEffect(() => {
    if (!prefersReducedMotion()) setStep(0);
  }, []);

  useEffect(() => {
    play();
    return () => {
      // Cancels the playing sequence; run is a counter, not a DOM node.
      // eslint-disable-next-line react-hooks/exhaustive-deps
      run.current++;
    };
  }, [play]);

  const replay = () => {
    const first = desks.current[0];
    const top = first?.getBoundingClientRect().top ?? 0;
    // The sticky header covers the top of the page by scroll-padding-top.
    const header = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    // On a phone the teacher's desk is far above the caption: bring it back
    // into view first, so the replay starts where the visitor is looking.
    if (top < header || (first && !isReached(first))) {
      root.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    play();
  };

  // The 52/60 chip flies from the teacher's cell to the Publish button to
  // the parent's phone, then lands as "Mathematics 82" on the report card.
  const target = step === 3 ? cell : step === 4 ? publish : step === 6 ? phone : null;
  const place = useCallback(() => {
    const el = target?.current;
    const box = root.current?.getBoundingClientRect();
    if (!el || !box) {
      setChip((c) => ({ ...c, show: false }));
      return;
    }
    const r = el.getBoundingClientRect();
    // On the Publish button the chip sits on its top-right corner like a
    // sticker, clear of the "Highest total" row above it.
    const onButton = target === publish;
    setChip({
      x: (onButton ? r.right - 6 : r.left + r.width / 2) - box.left,
      y: (onButton ? r.top + 14 : r.top + r.height / 2) - box.top,
      show: true,
    });
  }, [target]);
  useLayoutEffect(() => {
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [place]);

  const typed = step >= 2 ? "52" : step === 1 ? "5" : "";
  const saved = step >= 3;
  const pressing = step === 4;
  const published = step >= 5;
  const paid = step >= FINAL;

  return (
    <figure ref={root} className="relative" aria-labelledby="relay-caption">
      <span
        aria-hidden="true"
        className="pointer-events-none absolute left-0 top-0 z-10 rounded-nb-sm border-2 border-ink bg-accent-1 px-2.5 py-1 font-mono text-[15px] font-bold text-white shadow-nb transition-[transform,opacity] duration-700 ease-[cubic-bezier(0.16,1,0.3,1)]"
        style={{
          transform: `translate(${chip.x}px, ${chip.y}px) translate(-50%, -150%) rotate(${step === 4 ? -4 : 2}deg)`,
          opacity: chip.show ? 1 : 0,
        }}
      >
        52/60
      </span>
      <div
        className="grid gap-px overflow-hidden rounded-nb-lg border-[3px] border-ink bg-ink shadow-nb-lg md:grid-cols-2 xl:grid-cols-4"
        data-step={step}
      >
        {/* ── Teacher ─────────────────────────────── */}
        <Desk ref={(el) => { desks.current[0] = el; }} role="Teacher" task="Mark entry" active={step >= 1}>
          <DeskTitle>JSS 2A · Mathematics · Exam</DeskTitle>
          <p className="stamp mb-1 text-ink/70">Out of 60</p>
          <ul className="text-[15px]">
            {DEMO_ROWS.map((row) => (
              <li
                key={row.name}
                className="flex items-center justify-between border-b border-rule py-[7px] last:border-b-0"
              >
                <span className={row.exam === null ? "font-semibold" : undefined}>
                  {row.name}
                </span>
                {row.exam !== null ? (
                  <span className="font-mono">{row.exam}</span>
                ) : (
                  <span
                    ref={cell}
                    className={`inline-flex h-8 w-14 items-center justify-end rounded-nb-sm border-2 bg-paper-field px-2 font-mono text-base font-bold transition-colors duration-300 ${
                      saved ? "border-success-ink" : "border-accent-1"
                    }`}
                  >
                    {typed}
                    {!saved && <span className="relay-caret ml-px h-5 w-[2px] bg-accent-1" />}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <Reveal show={saved}>
            <p className="mt-3 rounded-nb-sm border border-ink bg-paper-field px-3 py-2 text-sm">
              <span className="font-semibold">Tobi:</span> CA 30/40 + exam 52/60 ={" "}
              <span className="whitespace-nowrap font-mono font-bold text-success-ink">82 · A1</span>
            </p>
          </Reveal>
        </Desk>

        {/* ── Admin ───────────────────────────────── */}
        <Desk ref={(el) => { desks.current[1] = el; }} role="Admin" task="Results" active={step >= 4}>
          <DeskTitle>First term results, JSS 2A</DeskTitle>
          <dl className="text-[15px]">
            <Row label="Subjects marked" value={saved ? "9 of 9" : "8 of 9"} strong={saved} />
            <Row label="Report cards ready" value={saved ? "34" : "0"} />
            <Row label="Highest total" value="90" />
          </dl>
          <div className="mt-4 h-[52px]">
            <div ref={publish} className="inline-block">
            {published ? (
              <p className="relay-pop inline-flex items-center gap-2 rounded-nb-sm border-2 border-ink bg-wash-success px-3 py-2 shadow-nb-sm">
                <Tick />
                <span className="stamp whitespace-nowrap">Published · parents told</span>
              </p>
            ) : (
              <span
                aria-hidden="true"
                className={`inline-flex rounded-nb border-2 border-ink px-4 py-2.5 font-heading text-[15px] font-bold transition-all duration-150 ${
                  saved ? "bg-accent-1 text-white" : "bg-kraft text-ink/75"
                } ${pressing ? "translate-x-[2px] translate-y-[2px] shadow-none" : "shadow-nb"}`}
              >
                Publish results
              </span>
            )}
            </div>
          </div>
        </Desk>

        {/* ── Parent ──────────────────────────────── */}
        <Desk ref={(el) => { desks.current[2] = el; }} role="Parent" task="WhatsApp" active={step >= 6}>
          <div ref={phone} className="mx-auto -mb-5 flex min-h-[236px] max-w-[260px] flex-col gap-2 rounded-t-[18px] border-2 border-b-0 border-ink bg-paper-field px-3 pb-6 pt-3">
            <p className="stamp border-b border-rule pb-2 text-center text-ink/70">Kowe Academy</p>
            {/* Messages hold their space before they land, so the phone never grows. */}
            <p aria-hidden={step < 6} className={`${arrive(step >= 6)} rounded-[8px_8px_8px_2px] border-[1.5px] border-ink bg-paper-card px-3 py-2 text-sm leading-snug`}>
              Tobi&apos;s first term results are out.
              <span className={`${step >= 6 ? "relay-pop" : ""} mt-1.5 block w-fit rounded-nb-sm border-2 border-ink bg-accent-2 px-2 py-0.5 font-mono text-[13px] font-bold shadow-nb-sm [animation-delay:350ms]`}>
                3rd of 34
              </span>
            </p>
            <p aria-hidden={step < 7} className={`${arrive(step >= 7)} flex items-center gap-2 rounded-[8px_8px_8px_2px] border-[1.5px] border-ink bg-paper-card px-3 py-2 text-sm`}>
              <PdfIcon />
              <span className="leading-tight">
                Report card.pdf
                <span className="block font-mono text-xs text-ink/70">
                  <span className="whitespace-nowrap">Mathematics 82</span> · <span className="whitespace-nowrap">English 75</span>
                </span>
              </span>
            </p>
            <p aria-hidden={!paid} className={`${arrive(paid)} self-end rounded-[8px_8px_2px_8px] border-[1.5px] border-ink bg-accent-1 px-3 py-2 text-sm text-white`}>
              Paid the balance. Thank you!
            </p>
          </div>
        </Desk>

        {/* ── Bursar ──────────────────────────────── */}
        <Desk ref={(el) => { desks.current[3] = el; }} role="Bursar" task="Fees" active={paid}>
          <DeskTitle>Tobi Adeyemi · first term fees</DeskTitle>
          <dl className="text-[15px]">
            <Row label="Tuition" value="₦85,000" />
            <Row label="PTA levy" value="₦5,000" />
            <Row
              label="Paid"
              value={paid ? "₦90,000" : "₦60,000"}
              tone="ok"
              strong={paid}
            />
            <Row label="Outstanding" value={paid ? "₦0" : "₦30,000"} tone={paid ? undefined : "due"} />
          </dl>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`stamp rounded-nb-sm border-2 border-ink px-2 py-0.5 shadow-nb-sm ${
                paid ? "bg-wash-success" : "bg-warning"
              }`}
            >
              {paid ? "Paid" : "Part paid"}
            </span>
            <span aria-hidden={!paid} className={`${arrive(paid)} font-mono text-xs text-ink/75`}>
              Paid online · RCT-2025-0142
            </span>
          </div>
        </Desk>
      </div>

      <figcaption
        id="relay-caption"
        className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
      >
        <span className="font-accent text-lg leading-snug">
          Entered once by the teacher. Nobody copies it onto a broadsheet again.
        </span>
        <span className="flex items-center gap-4">
          <span className="font-mono text-xs text-ink/70">Demo school. Names and figures are examples.</span>
          {/* Space is always held, so the caption never moves when it appears. */}
          <button
            type="button"
            onClick={replay}
            tabIndex={phase === "done" ? 0 : -1}
            aria-hidden={phase !== "done"}
            className={`nb-interactive stamp inline-flex shrink-0 items-center gap-1.5 rounded-nb-sm border-2 border-ink bg-paper-field px-2.5 py-1.5 shadow-nb-sm transition-opacity duration-300 ${
              phase === "done" ? "opacity-100" : "pointer-events-none opacity-0"
            }`}
          >
            <ReplayIcon />
            Replay
          </button>
        </span>
      </figcaption>
    </figure>
  );
}

function Desk({
  ref,
  role,
  task,
  active,
  children,
}: {
  ref?: React.Ref<HTMLElement>;
  role: string;
  task: string;
  active: boolean;
  children: React.ReactNode;
}) {
  return (
    <section
      ref={ref}
      aria-label={`${role} desk`}
      className="relative flex flex-col bg-paper-card"
    >
      <span
        aria-hidden="true"
        className="absolute inset-x-0 top-0 h-1 origin-left bg-accent-1 transition-transform duration-700 ease-[cubic-bezier(0.16,1,0.3,1)]"
        style={{ transform: `scaleX(${active ? 1 : 0})` }}
      />
      <header className="flex items-center justify-between border-b-[1.5px] border-dashed border-rule px-4 pb-3 pt-4">
        <span
          className={`stamp rounded-nb-sm border-2 border-ink px-2 py-0.5 shadow-nb-sm transition-colors duration-500 ${
            active ? "bg-accent-1 text-white" : "bg-kraft"
          }`}
        >
          {role}
        </span>
        <span className="stamp text-ink/70">{task}</span>
      </header>
      <div className="flex-1 px-4 pb-5 pt-4">{children}</div>
    </section>
  );
}

/** Screen titles inside the demo; not headings of this page. */
function DeskTitle({ children }: { children: React.ReactNode }) {
  return <p className="mb-2 font-heading text-lg font-bold leading-tight">{children}</p>;
}

function Row({
  label,
  value,
  tone,
  strong,
}: {
  label: string;
  value: string;
  tone?: "ok" | "due";
  strong?: boolean;
}) {
  const color = tone === "ok" ? "text-success-ink" : tone === "due" ? "text-accent-2-ink" : "";
  return (
    <div className="flex items-center justify-between border-b border-rule py-[7px] last:border-b-0">
      <dt>{label}</dt>
      <dd className={`font-mono ${strong ? "font-bold" : ""} ${color}`}>{value}</dd>
    </div>
  );
}

/** Fades in over space that is always held, so nothing below it moves. */
function Reveal({ show, children }: { show: boolean; children: React.ReactNode }) {
  return (
    <div
      aria-hidden={!show}
      className="transition-[opacity,transform] duration-500 ease-[cubic-bezier(0.16,1,0.3,1)]"
      style={{ opacity: show ? 1 : 0, transform: show ? "none" : "translateY(6px)" }}
    >
      {children}
    </div>
  );
}

function Tick() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3 8.5 6.5 12 13 4.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** Landed: plays the arrival. Not yet: invisible, but holding its space. */
function arrive(landed: boolean) {
  return landed ? "relay-in" : "invisible";
}

function ReplayIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3.5 8a4.5 4.5 0 1 0 1.3-3.2" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <path d="M3 2.5v3h3" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function PdfIcon() {
  return (
    <svg width="26" height="30" viewBox="0 0 26 30" fill="none" aria-hidden="true" className="shrink-0">
      <path d="M2 2h15l7 7v19H2z" fill="#FFFDF9" stroke="#211F26" strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M17 2v7h7" stroke="#211F26" strokeWidth="1.5" strokeLinejoin="round" />
      <rect x="5" y="16" width="16" height="8" rx="1.5" fill="#FF7A45" stroke="#211F26" strokeWidth="1.2" />
    </svg>
  );
}
