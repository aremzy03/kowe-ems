"use client";

import { useEffect, useId, useRef, useState } from "react";

/** How long each role stays up before the tour moves on. */
const DWELL = 10000;

type Screen = {
  src: string;
  alt: string;
  caption: string;
  width: number;
  height: number;
  /** Size of the phone crop (public/screens/*-phone.webp), so its space is held before it loads. */
  phoneSize: [number, number];
  phone?: boolean;
};

type Role = {
  id: string;
  label: string;
  heading: string;
  summary: string;
  items: string[];
  screen: Screen;
};

const ROLES: Role[] = [
  {
    id: "teacher",
    label: "Teacher",
    heading: "Marks, registers and remarks for your own classes",
    summary: "Teachers only see the classes and subjects they teach.",
    items: [
      "Mark entry checks each score as it is typed and stops a score above the maximum",
      "The broadsheet for your class, with totals and positions worked out",
      "A daily attendance register",
      "Report-card remarks for your form class",
    ],
    screen: {
      src: "/screens/teacher-marks.jpg",
      alt: "Kowe mark entry screen: Mathematics for SS1 B, with 1st CA, 2nd CA and exam scores for each student.",
      caption: "Mark entry",
      width: 1548,
      height: 1104,
      phoneSize: [620, 679],
    },
  },
  {
    id: "admin",
    label: "Proprietor / admin",
    heading: "The whole school, and the say on what parents see",
    summary: "Results only reach parents when you publish them.",
    items: [
      "A setup checklist: sessions, terms, classes, arms and subjects",
      "Staff invites and roles",
      "Missing marks listed before you publish a class's results",
      "Fee collection and attendance for every class",
      "End-of-session rollover and student promotion",
    ],
    screen: {
      src: "/screens/admin-dashboard.jpg",
      alt: "Kowe admin dashboard: a to-do list asking to publish results for SS1 B and to finish the school profile.",
      caption: "Admin dashboard",
      width: 1548,
      height: 1104,
      phoneSize: [640, 402],
    },
  },
  {
    id: "bursar",
    label: "Bursar",
    heading: "Fees billed, paid and owed, in one place",
    summary: "Bursars handle money and cannot change marks.",
    items: [
      "Fee structures per class and term: tuition, PTA levy and the rest",
      "Invoices for a whole class or a single arm",
      "Cash and bank transfers recorded by hand, online payments confirmed automatically",
      "Numbered receipts as PDFs",
      "A fees-owed list with reminders by WhatsApp or email",
    ],
    screen: {
      src: "/screens/bursar-owed.jpg",
      alt: "Kowe fees owed screen: 47 students owing ₦2,508,750 this term.",
      caption: "Fees owed",
      width: 1548,
      height: 1104,
      phoneSize: [640, 360],
    },
  },
  {
    id: "parent",
    label: "Parent",
    heading: "Your child's results, attendance and fees on your phone",
    summary: "Parents link to their child with a code the school issues.",
    items: [
      "Sign up yourself, then add your child with the school's linking code",
      "Results and the report card PDF once the school publishes",
      "Attendance for the term",
      "Fee balance, receipts, and paying school fees online",
      "A WhatsApp or email message when results are out or a payment is confirmed",
    ],
    screen: {
      src: "/screens/parent-home.jpg",
      alt: "Kowe parent app on a phone: Tobi Adeyemi's fee balance of ₦30,000 with a Pay now button, and his first term average of 76.89, 3rd of 34.",
      caption: "Parent app",
      width: 780,
      height: 1520,
      phoneSize: [560, 1091],
      phone: true,
    },
  },
];

export function RoleTabs() {
  const [active, setActive] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const base = useId();
  const box = useRef<HTMLDivElement>(null);
  // The tour runs on its own until the visitor picks a role or presses
  // Pause. It only advances while on screen and not hovered or focused.
  const [auto, setAuto] = useState(true);
  const [held, setHeld] = useState(false);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    // No tour on touch screens or phones: nothing pauses it while a thumb
    // rests on the text, and a phone reader needs longer than one dwell.
    const tourFits = window.matchMedia("(hover: hover) and (min-width: 768px)").matches;
    if (!tourFits || window.matchMedia("(prefers-reduced-motion: reduce)").matches) setAuto(false);
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setInView(e.isIntersecting), { threshold: 0.4 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // Warm only the screenshot the tour shows next, so a rotation never lands
  // on a blank frame. No tour (phones, touch, reduced motion), no preloading:
  // a tapped tab loads its own image.
  useEffect(() => {
    if (!inView || !auto) return;
    const img = new Image();
    img.src = webp(ROLES[(active + 1) % ROLES.length].screen.src);
  }, [inView, auto, active]);

  const running = auto && inView && !held;
  const choose = (i: number) => {
    setAuto(false);
    setActive(i);
  };

  const onKey = (e: React.KeyboardEvent, i: number) => {
    let next = i;
    if (e.key === "ArrowRight") next = (i + 1) % ROLES.length;
    else if (e.key === "ArrowLeft") next = (i - 1 + ROLES.length) % ROLES.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = ROLES.length - 1;
    else return;
    e.preventDefault();
    choose(next);
    tabs.current[next]?.focus();
  };

  const role = ROLES[active];

  return (
    <div
      ref={box}
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setHeld(false);
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
      <div role="tablist" aria-label="Kowe by role" className="flex flex-wrap gap-2">
        {ROLES.map((r, i) => {
          const selected = i === active;
          return (
            <button
              key={r.id}
              ref={(el) => {
                tabs.current[i] = el;
              }}
              id={`${base}-tab-${r.id}`}
              role="tab"
              type="button"
              aria-selected={selected}
              aria-controls={`${base}-panel-${r.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => choose(i)}
              onKeyDown={(e) => onKey(e, i)}
              className={`relative shrink-0 overflow-hidden rounded-nb border-2 border-ink px-4 py-2 font-heading text-[15px] font-bold transition-[background-color,color,box-shadow,transform] duration-150 ${
                selected
                  ? "bg-ink text-paper"
                  : "nb-interactive bg-paper-field shadow-nb-sm hover:bg-paper-tint"
              }`}
            >
              {r.label}
              {selected && auto && (
                <span
                  key={`${r.id}-${active}`}
                  aria-hidden="true"
                  onAnimationEnd={() => setActive((a) => (a + 1) % ROLES.length)}
                  className="absolute inset-x-0 bottom-0 h-[3px] origin-left bg-accent-2"
                  style={{
                    animation: `role-dwell ${DWELL}ms linear forwards`,
                    animationPlayState: running ? "running" : "paused",
                  }}
                />
              )}
            </button>
          );
        })}
      </div>
      <button
        type="button"
        onClick={() => setAuto((a) => !a)}
        aria-pressed={!auto}
        className="inline-flex items-center gap-2 rounded-nb px-2 py-1.5 text-sm font-medium decoration-accent-1 hover:underline"
      >
        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
          {auto ? (
            <path d="M3.5 2.5v9M10.5 2.5v9" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
          ) : (
            <path d="M4 2.5v9l7.5-4.5z" fill="currentColor" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" />
          )}
        </svg>
        {auto ? "Pause the tour" : "Play the tour"}
      </button>
      </div>

      <div
        key={role.id}
        role="tabpanel"
        id={`${base}-panel-${role.id}`}
        aria-labelledby={`${base}-tab-${role.id}`}
        tabIndex={0}
        className="role-swap mt-4 grid gap-8 rounded-nb-lg border border-ink bg-paper-card p-5 sm:p-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)] lg:gap-12"
      >
        <div>
          <h3 className="text-balance font-heading text-2xl font-bold leading-tight sm:text-[2rem]">
            {role.heading}
          </h3>
          <p className="mt-2 text-ink/80">{role.summary}</p>
          <ul className="mt-6 max-w-[62ch]">
            {role.items.map((item) => (
              <li key={item} className="flex gap-3 border-t border-rule py-3 first:border-t-0 first:pt-0">
                <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="mt-[3px] shrink-0">
                  <rect x="1" y="1" width="16" height="16" rx="3" fill="#FFFDF9" stroke="#211F26" strokeWidth="1.5" />
                  <path d="M4.5 9.5 7.5 12.5 13.5 5.5" fill="none" stroke="#5B3DE8" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span className="text-pretty">{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <Screenshot screen={role.screen} />
      </div>
    </div>
  );
}

const webp = (src: string) => src.replace(/\.jpg$/, ".webp");
const phoneCrop = (src: string) => src.replace(/\.jpg$/, "-phone.webp");

function Screenshot({ screen }: { screen: Screen }) {
  return (
    <figure
      className={`self-start ${
        // On desktop the parent's phone is sized to the same height as the
        // other screens, so the panel doesn't grow when the tour reaches it.
        screen.phone ? "mx-auto w-full max-w-[280px] lg:max-w-[256px]" : ""
      }`}
    >
      <div
        className={`overflow-hidden border-2 border-ink bg-paper shadow-nb-lg ${
          screen.phone ? "rounded-[22px] border-[3px] p-1.5" : "rounded-nb-lg"
        }`}
      >
        {/* Phones get a crop of one region at about half scale, so the app's
            text stays readable; wider screens get the whole screen. WebP
            first, the JPEG for anything that can't read it. */}
        <picture>
          <source
            media="(max-width: 767px)"
            type="image/webp"
            srcSet={phoneCrop(screen.src)}
            width={screen.phoneSize[0]}
            height={screen.phoneSize[1]}
          />
          <source type="image/webp" srcSet={webp(screen.src)} />
          {/* eslint-disable-next-line @next/next/no-img-element -- static export */}
          <img
          src={screen.src}
          alt={screen.alt}
          width={screen.width}
          height={screen.height}
          loading="lazy"
          decoding="async"
          className={`block h-auto w-full ${screen.phone ? "rounded-[16px]" : ""}`}
          />
        </picture>
      </div>
      <figcaption className="mt-3 flex items-center justify-between gap-3 text-sm">
        <span className="font-medium">{screen.caption}</span>
        <span className="font-mono text-xs text-ink/70">Kowe Academy, a demo school</span>
      </figcaption>
    </figure>
  );
}
