/* eslint-disable @next/next/no-img-element -- static export serves the brand SVGs as files */
import { AnalyticsChoicesButton } from "@/components/AnalyticsConsent";
import { Relay } from "@/components/Relay";
import { RoleTabs } from "@/components/RoleTabs";
import { WaitlistForm, WhatsAppButton } from "@/components/WaitlistForm";
import { ScrollReveal } from "@/components/ScrollReveal";
import { CONTACT_EMAIL, LOGIN_OPEN, PRIVACY_URL, SIGNUP_OPEN, TALLY_FORM_URL, WHATSAPP_NUMBER, whatsappHref } from "@/lib/site";

/*
 * The one call to action. With sign-up open (NEXT_PUBLIC_SIGNUP_OPEN) every
 * button goes to /start; otherwise to the waitlist below. Flag off, the page
 * renders exactly as before.
 */
const CTA = SIGNUP_OPEN
  ? { href: "/start", event: "get_started_clicked", label: "Get started" }
  : { href: "#waitlist", event: "waitlist_cta_clicked", label: "Join the waitlist" };

const NAV = [
  { href: "#what-changes", label: "What changes" },
  { href: "#roles", label: "Roles" },
  { href: "#fees", label: "Fees" },
  { href: "#trust", label: "Your data" },
];

export default function Home() {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-nb focus:border-2 focus:border-ink focus:bg-paper-field focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <SiteNav />
      <main id="main">
        <Hero />
        <WhatChanges />
        <Roles />
        <Fees />
        <Trust />
        <Setup />
        <Waitlist />
      </main>
      <SiteFooter />
      <ScrollReveal />
    </>
  );
}

/* ── Chrome ───────────────────────────────────────────────────────── */

function SiteNav() {
  return (
    <header className="sticky top-0 z-40 border-b border-ink bg-paper">
      <nav aria-label="Main" className="mx-auto flex h-[68px] max-w-[88rem] items-center justify-between gap-6 px-5 sm:px-8">
        <a href="#main" aria-label="Kowe, back to top" className="shrink-0">
          <img src="/brand/kowe-horizontal.svg" alt="Kowe" width={108} height={32} className="h-8 w-auto" />
        </a>
        <ul className="hidden items-center gap-7 font-medium lg:flex">
          {NAV.map((n) => (
            <li key={n.href}>
              <a href={n.href} className="decoration-accent-1 hover:underline">
                {n.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-3 sm:gap-4">
          {LOGIN_OPEN && (
            <a href="/login" className="text-[15px] font-medium decoration-accent-1 hover:underline">
              Log in<span className="hidden sm:inline"> to your school</span>
            </a>
          )}
          <PrimaryCta
            location="nav"
            className="shrink-0 whitespace-nowrap rounded-nb border-2 border-ink bg-accent-1 px-3 py-2 font-heading text-[15px] font-bold text-white shadow-nb hover:shadow-nb-lg min-[360px]:px-3.5 sm:px-4"
          />
        </div>
      </nav>
    </header>
  );
}

function SiteFooter() {
  return (
    <footer className="bg-ink text-paper">
      <div
        className={`mx-auto grid max-w-[88rem] gap-12 px-5 py-14 sm:px-8 md:py-20 ${LOGIN_OPEN ? "md:grid-cols-[1.2fr_1fr]" : ""}`}
      >
        {LOGIN_OPEN && (
          <div id="school-login" className="scroll-mt-24">
            <p className="font-heading text-lg font-bold">Log in to your school</p>
            <p className="mt-1 max-w-sm text-paper/85">For staff, parents and owners of schools already on Kowe.</p>
            <a
              href="/login"
              className="mt-4 inline-flex items-center gap-2 rounded-nb border-2 border-paper bg-accent-2 px-4 py-2.5 font-heading text-[15px] font-bold text-ink transition-colors hover:bg-[#ff8f63]"
            >
              Find your school
              <svg width="16" height="16" viewBox="0 0 18 18" aria-hidden="true">
                <path d="M3 9h11M10 4.5 14.5 9 10 13.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </a>
          </div>
        )}
        <div className={LOGIN_OPEN ? "md:justify-self-end md:text-right" : ""}>
          <img
            src="/brand/kowe-horizontal-reversed.svg"
            alt="Kowe"
            width={135}
            height={40}
            className={`h-10 w-auto ${LOGIN_OPEN ? "md:ml-auto" : ""}`}
          />
          <p className={`mt-4 max-w-sm text-paper/85 ${LOGIN_OPEN ? "md:ml-auto" : ""}`}>
            Kowe takes its name from the Yoruba <span lang="yo">kọ́ wé</span>: to write, to record.
          </p>
          <ContactLinks dark alignEnd={LOGIN_OPEN} />
          <p className="mt-8 text-pretty font-mono text-xs text-paper/70">© 2026 Kowe · Built in Nigeria for Nigerian schools</p>
          <div className={`mt-2 flex flex-wrap gap-x-5 text-sm text-paper/85 ${LOGIN_OPEN ? "md:justify-end" : ""}`}>
            {PRIVACY_URL && (
              <a href={PRIVACY_URL} className="py-2 underline underline-offset-[3px]">
                Privacy policy
              </a>
            )}
            <AnalyticsChoicesButton />
          </div>
        </div>
      </div>
    </footer>
  );
}

function ContactLinks({ dark = false, alignEnd = false }: { dark?: boolean; alignEnd?: boolean }) {
  const wa = whatsappHref();
  if (!wa && !CONTACT_EMAIL) return null;
  const link = dark ? "text-paper decoration-accent-2" : "text-ink decoration-accent-1";
  return (
    <ul className={`mt-4 flex flex-col gap-1.5 ${alignEnd ? "md:items-end" : ""}`}>
      {wa && (
        <li>
          <a
            href={wa}
            data-ph-event="whatsapp_cta_clicked"
            data-ph-location="footer"
            className={`font-medium underline ${link}`}
            rel="noopener"
            target="_blank"
          >
            WhatsApp: +{WHATSAPP_NUMBER}
          </a>
        </li>
      )}
      {CONTACT_EMAIL && (
        <li>
          <a href={`mailto:${CONTACT_EMAIL}`} className={`font-medium underline ${link}`}>
            {CONTACT_EMAIL}
          </a>
        </li>
      )}
    </ul>
  );
}

/* ── Sections ─────────────────────────────────────────────────────── */

function Section({
  id,
  className = "",
  children,
}: {
  id?: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className={className}>
      <div className="mx-auto max-w-[88rem] px-5 sm:px-8">{children}</div>
    </section>
  );
}

function H2({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <h2
      data-reveal="ink"
      className={`text-balance font-heading text-[2.25rem] font-bold leading-[1.02] tracking-[-0.03em] sm:text-5xl lg:text-[3.5rem] ${className}`}
    >
      {children}
    </h2>
  );
}

/** Get started (→ /start) or Join the waitlist (→ #waitlist), per CTA. Each place brings its own look. */
function PrimaryCta({
  location,
  className,
  arrow,
}: {
  location: string;
  className: string;
  arrow?: number;
}) {
  return (
    <a href={CTA.href} data-ph-event={CTA.event} data-ph-location={location} className={`nb-interactive ${className}`}>
      {CTA.label}
      {arrow ? (
        <svg width={arrow} height={arrow} viewBox="0 0 18 18" aria-hidden="true">
          <path d="M3 9h11M10 4.5 14.5 9 10 13.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      ) : null}
    </a>
  );
}

const BIG_CTA =
  "inline-flex items-center gap-2 rounded-nb border-2 border-ink bg-accent-1 px-6 py-3.5 font-heading text-lg font-bold text-white shadow-nb hover:shadow-nb-lg";

/** A quiet second way in, for visitors who arrived from a WhatsApp link. */
function HeroWhatsApp() {
  const wa = whatsappHref();
  if (!wa) return null;
  return (
    <p className="mt-4 text-[15px]">
      Or{" "}
      <a
        href={wa}
        data-ph-event="whatsapp_cta_clicked"
        data-ph-location="hero"
        target="_blank"
        rel="noopener"
        className="font-medium underline decoration-accent-1 decoration-2 underline-offset-[3px]"
      >
        message us on WhatsApp
      </a>{" "}
      {SIGNUP_OPEN ? "if you'd like to talk first." : "to join."}
    </p>
  );
}

function Hero() {
  return (
    <Section className="pb-12 pt-10 sm:pt-14 lg:pb-16">
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_400px] lg:items-end lg:gap-16">
        <h1 className="text-balance font-heading text-[2.6rem] font-bold min-[360px]:text-[3.1rem] leading-[0.95] tracking-[-0.035em] sm:text-7xl xl:text-[6rem]">
          One mark. Four desks.{" "}
          <span className="mt-2 inline-block whitespace-nowrap rounded-nb border-2 border-ink bg-accent-2 px-2 pb-1 leading-[1.02] sm:mt-3 sm:px-3">
            No re-typing.
          </span>
        </h1>
        <div className="lg:pb-2">
          <p className="text-pretty text-lg leading-relaxed">
            Results, attendance and school fees for Nigerian primary and secondary schools. Teachers enter a mark
            once; Kowe does the totals, report cards, parent messages and fees.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-3">
            <PrimaryCta location="hero" className={BIG_CTA} arrow={18} />
            <span className="text-[15px] font-medium">
              {SIGNUP_OPEN ? "Set up your school in an afternoon." : "Not live yet. Waitlist schools get in first."}
            </span>
          </div>
          <HeroWhatsApp />
        </div>
      </div>
      <div className="mt-10 lg:mt-14">
        <Relay />
      </div>
    </Section>
  );
}

const CHANGES = [
  {
    area: "Results",
    today:
      "Teachers add up CA and exam scores by hand, copy them onto the broadsheet, then copy them again onto every report card.",
    kowe: "Teachers type each score once. Kowe applies your CA and exam weighting, ranks the class and produces the report cards as PDFs.",
  },
  {
    area: "Attendance",
    today: "Paper registers, counted up at the end of term so the days can go on the report card.",
    kowe: "A daily register for each class. Days present go straight onto the report card.",
  },
  {
    area: "School fees",
    today: "Cash, transfers and receipts spread over several notebooks. Hard to say who still owes, and how much.",
    kowe: "Invoices per class, online and cash payments on one ledger, numbered receipts, and a list of who still owes.",
  },
  {
    area: "Parents",
    today: "Results day means queues, phone calls and slips that never make it home.",
    kowe: "A WhatsApp or email message when results are published or a payment is confirmed, and an app with results, attendance and fees.",
  },
];

function WhatChanges() {
  return (
    <Section id="what-changes" className="border-t border-ink py-20 lg:py-28">
      <div className="max-w-3xl">
        <H2>The copying stops at the teacher&apos;s desk.</H2>
        <p className="mt-5 max-w-[60ch] text-lg leading-relaxed text-ink/85">
          Most of the work in a school term is writing the same thing down twice. Here is what that looks like today,
          and what it looks like in Kowe.
        </p>
      </div>

      <div className="relative mt-12 overflow-hidden rounded-nb-sm border border-ink bg-paper-card">
        {/* The one coral margin on the page */}
        <span aria-hidden="true" className="absolute inset-y-0 left-8 w-[1.5px] bg-accent-2/45 sm:left-12" />
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">What changes in your school with Kowe</caption>
          <thead className="hidden md:table-header-group">
            <tr>
              <th scope="col" className="stamp w-[18%] border-b-[1.5px] border-ink bg-kraft py-3 pl-16 pr-4">
                Area
              </th>
              <th scope="col" className="stamp w-[41%] border-b-[1.5px] border-ink bg-kraft px-6 py-3">
                Today
              </th>
              <th scope="col" className="stamp border-b-[1.5px] border-ink bg-kraft px-6 py-3">
                With Kowe
              </th>
            </tr>
          </thead>
          <tbody data-reveal="rows">
            {CHANGES.map((c) => (
              <tr key={c.area} className="block border-b border-rule last:border-b-0 md:table-row">
                <th
                  scope="row"
                  className="block pb-1 pl-11 pr-5 pt-6 align-top font-heading text-xl font-bold sm:pl-20 md:table-cell md:py-6 md:pl-16 md:text-2xl"
                >
                  {c.area}
                </th>
                <td className="block pb-2 pl-11 pr-5 align-top text-ink/80 sm:pl-20 md:table-cell md:px-6 md:py-6">
                  <span className="stamp mb-1 block text-ink/70 md:hidden">Today</span>
                  {c.today}
                </td>
                <td className="block pb-6 pl-11 pr-5 align-top font-medium sm:pl-20 md:table-cell md:px-6 md:py-6">
                  <span className="stamp mb-1 block text-accent-1 md:hidden">With Kowe</span>
                  {c.kowe}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function Roles() {
  return (
    <Section id="roles" className="border-t border-ink bg-paper-tint/60 py-20 lg:py-28">
      <div className="mb-10 grid gap-5 lg:grid-cols-[1fr_380px] lg:items-end">
        <H2>Each desk sees its own work, and nothing more.</H2>
        <p className="text-pretty text-lg leading-relaxed text-ink/85">
          A teacher never sees the fees ledger. A bursar cannot change a mark. Parents only see their own children.
        </p>
      </div>
      <div data-reveal="sheet">
        <RoleTabs />
      </div>
    </Section>
  );
}

const LEDGER = [
  { time: "08:14", who: "Tobi Adeyemi", cls: "JSS 2A", how: "Paid online", amount: "₦30,000", rct: "RCT-2025-0142" },
  { time: "09:02", who: "Zainab Bello", cls: "SS 1B", how: "Cash", amount: "₦45,000", rct: "RCT-2025-0143" },
  { time: "10:37", who: "Grace Okon", cls: "JSS 1A", how: "Bank transfer", amount: "₦50,000", rct: "RCT-2025-0144" },
  { time: "11:20", who: "Ibrahim Musa", cls: "JSS 2A", how: "Paid online", amount: "₦90,000", rct: "RCT-2025-0145" },
];

function Fees() {
  return (
    <section id="fees" className="border-y border-ink bg-accent-1 text-white">
      <div className="mx-auto grid max-w-[88rem] gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_minmax(0,600px)] lg:gap-16 lg:py-28">
        <div>
          <H2>Every naira lands on one ledger.</H2>
          <p className="mt-5 max-w-[52ch] text-pretty text-lg leading-relaxed text-white/90">
            Online payments, cash at the bursary and bank transfers all end up in the same place, each with a numbered
            receipt. The list of who still owes keeps itself.
          </p>
          <ul data-reveal="rows" className="mt-8 max-w-[56ch] border-t border-white/40">
            {[
              "Parents can pay school fees online from their phone, and the money goes straight to your school's own account.",
              "The bursar records cash and transfers; every entry and reversal is in the finance log.",
              "Send fee reminders by WhatsApp or email to the parents who still owe, with a preview first.",
            ].map((t) => (
              <li key={t} className="border-b border-white/40 py-4 text-pretty">
                {t}
              </li>
            ))}
          </ul>
          {/* The page's high point, and the longest way from either other button. */}
          <PrimaryCta
            location="fees"
            arrow={16}
            className="mt-8 inline-flex items-center gap-2 rounded-nb border-2 border-ink bg-paper-field px-5 py-3 font-heading font-bold text-ink shadow-nb hover:shadow-nb-lg"
          />
        </div>

        <figure
          data-reveal="sheet"
          className="self-center overflow-hidden rounded-nb-lg border-[3px] border-ink bg-paper-card text-ink shadow-nb-xl"
        >
          <figcaption className="flex items-center justify-between border-b-[1.5px] border-dashed border-rule px-5 py-4">
            <span className="font-heading text-lg font-bold">Payments today</span>
            <span className="stamp text-ink/70">Demo · First term</span>
          </figcaption>
          <ol data-reveal="rows">
            {LEDGER.map((l) => (
              <li
                key={l.rct}
                className="grid grid-cols-[auto_1fr_auto] items-baseline gap-x-4 gap-y-0.5 border-b border-rule px-5 py-3.5 last:border-b-0"
              >
                <span className="font-mono text-sm text-ink/70">{l.time}</span>
                <span className="min-w-0 font-medium">{l.who}</span>
                <span className="text-right font-mono font-bold text-success-ink">{l.amount}</span>
                <span />
                <span className="text-sm text-ink/75">
                  {l.cls} · {l.how}
                </span>
                <span className="text-right font-mono text-xs text-ink/70">{l.rct}</span>
              </li>
            ))}
          </ol>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-ink bg-paper-field px-5 py-3.5">
            <span className="font-medium">Still owed, JSS 2A</span>
            <span className="font-mono font-bold text-accent-2-ink">
              ₦420,000 <span className="font-normal">· 11 students</span>
            </span>
          </div>
        </figure>
      </div>
    </section>
  );
}

const TRUST = [
  {
    title: "Each school's records are kept apart",
    body: "Your records sit in their own part of the database, never mixed with another school's.",
  },
  {
    title: "Parents see only their own children",
    body: "A parent can only open a child's record after entering the linking code your school issued.",
  },
  {
    title: "Staff see only their own work",
    body: "Teachers see their classes, bursars see fees, and only the admin publishes results.",
  },
  {
    title: "Changes leave a trail",
    body: "Staff invites, role changes, payments and reversals are all recorded.",
  },
];

function Trust() {
  return (
    <Section id="trust" className="py-20 lg:py-28">
      <div className="grid gap-12 lg:grid-cols-[minmax(0,420px)_1fr] lg:gap-20">
        <div>
          <H2>Your school&apos;s records stay your school&apos;s.</H2>
          <p className="mt-5 text-lg leading-relaxed text-ink/85">
            Results and fees are sensitive. Kowe is built so that every school, every parent and every member of
            staff sees only what is theirs.
          </p>
        </div>
        <dl data-reveal="rows" className="border-t-[1.5px] border-ink">
          {TRUST.map((t) => (
            <div key={t.title} className="border-b border-rule py-6">
              <dt className="font-heading text-xl font-bold">{t.title}</dt>
              <dd className="mt-1 max-w-[58ch] text-ink/85">{t.body}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Section>
  );
}

const STEPS = [
  { label: "School profile: logo, motto and the principal's signature", done: true },
  { label: "Session and term: 2025/2026, first term", done: true },
  { label: "Classes and arms, starting from a ready-made JSS and SSS list", done: true },
  { label: "Students imported from a spreadsheet", done: false },
  { label: "Staff invited and given their roles", done: false },
  { label: "Parents invited by WhatsApp, email or printed slips", done: false },
];

function Setup() {
  return (
    <Section className="border-t border-ink bg-paper-tint/60 py-20 lg:py-28">
      <div className="grid gap-12 lg:grid-cols-[1fr_minmax(0,560px)] lg:items-center lg:gap-20">
        <div>
          <H2>Setting up is a checklist, not a project.</H2>
          <p className="mt-5 max-w-[54ch] text-lg leading-relaxed text-ink/85">
            Kowe walks the school admin through setup one step at a time. Bring the student list you already keep in a
            spreadsheet; parents get an invite with their child&apos;s linking code.
          </p>
        </div>
        <figure data-reveal="sheet" className="rounded-nb-lg border border-ink bg-paper-card">
          <figcaption className="flex items-center justify-between border-b-[1.5px] border-dashed border-rule px-5 py-4">
            <span className="font-heading text-lg font-bold">Get your school ready</span>
            <span className="font-mono text-sm">3 of 6 done</span>
          </figcaption>
          <ol data-reveal="ticks" className="px-5 py-2">
            {STEPS.map((s) => (
              <li key={s.label} className="flex items-start gap-3 border-b border-rule py-3.5 last:border-b-0">
                <span
                  aria-hidden="true"
                  className={`tick-box mt-0.5 grid size-5 shrink-0 place-items-center rounded-nb-sm border-2 border-ink ${
                    s.done ? "is-done bg-success text-white" : "bg-paper-field"
                  }`}
                >
                  {s.done && (
                    <svg width="12" height="12" viewBox="0 0 12 12">
                      <path className="tick-path" pathLength={1} d="M2 6.5 4.8 9 10 3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </span>
                <span className={s.done ? "text-ink/75" : "font-medium"}>
                  <span className="sr-only">{s.done ? "Done: " : "To do: "}</span>
                  {s.label}
                </span>
              </li>
            ))}
          </ol>
        </figure>
      </div>
    </Section>
  );
}

function Waitlist() {
  if (SIGNUP_OPEN) return <GetStarted />;
  const wa = whatsappHref();
  return (
    // Every "Join the waitlist" button lands here. On a phone the form comes
    // straight after the heading and one line, so it's on screen when the
    // visitor lands; the rest of the copy and the other ways in follow it.
    <Section id="waitlist" className="pb-20 pt-6 sm:pt-12 lg:py-28">
      <div data-reveal="sheet" className="overflow-hidden rounded-nb-lg border-[3px] border-ink bg-paper-card shadow-nb-xl">
        <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_minmax(0,560px)] lg:grid-rows-[auto_1fr]">
          <div className="border-b border-ink p-6 pb-5 sm:p-10 sm:pb-8 lg:border-b-0 lg:pb-0">
            <H2>Join the waitlist.</H2>
            <p className="mt-4 max-w-[48ch] text-pretty text-xl leading-relaxed sm:mt-5">
              Kowe isn&apos;t open to schools yet. Waitlist schools are the first we open to, and we&apos;ll help
              you set up your classes, students and fees.
            </p>
          </div>
          <div className="border-b border-ink bg-paper-field p-4 sm:p-8 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:border-b-0 lg:border-l">
            <WaitlistForm />
          </div>
          <div className="p-6 sm:p-10 lg:pt-4">
            <p className="max-w-[52ch] leading-relaxed text-ink/85">
              Tell us about your school: its name, where it is, and roughly how many pupils you have. We&apos;ll get in
              touch when Kowe opens.
            </p>
            {/* WhatsApp is a way to join, not a fallback: most visitors arrive from it.
                Without a form it takes the form's place instead (WaitlistForm). */}
            {wa && TALLY_FORM_URL && (
              <div className="mt-8 border-t border-rule pt-6">
                <p className="font-medium">Prefer WhatsApp? One message is enough to join.</p>
                <WhatsAppButton href={wa} location="waitlist" className="mt-3" />
              </div>
            )}
            {CONTACT_EMAIL && (
              <p className={`${wa && TALLY_FORM_URL ? "mt-4" : "mt-8 border-t border-rule pt-6"} text-ink/85`}>
                Or email{" "}
                <a href={`mailto:${CONTACT_EMAIL}`} className="font-medium underline decoration-accent-1 underline-offset-2">
                  {CONTACT_EMAIL}
                </a>
                .
              </p>
            )}
          </div>
        </div>
      </div>
    </Section>
  );
}

/** Sign-up open: the closing band sends owners to /start. Keeps the #waitlist anchor for old links. */
function GetStarted() {
  const wa = whatsappHref();
  return (
    <Section id="waitlist" className="pb-20 pt-6 sm:pt-12 lg:py-28">
      <div data-reveal="sheet" className="overflow-hidden rounded-nb-lg border-[3px] border-ink bg-paper-card shadow-nb-xl">
        <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
          <div className="p-6 sm:p-10 lg:py-14">
            <H2>Ready when you are.</H2>
            <p className="mt-4 max-w-[48ch] text-pretty text-xl leading-relaxed sm:mt-5">
              Create your school in about three minutes: confirm your email, name the school and choose its web
              address. Classes, staff and fees come after, at your own pace.
            </p>
            <PrimaryCta location="get_started" className={`mt-8 ${BIG_CTA}`} arrow={18} />
          </div>
          {(wa || CONTACT_EMAIL) && (
            <div className="border-t border-ink bg-paper-field p-6 sm:p-10 lg:border-l lg:border-t-0 lg:py-14">
              <p className="font-heading text-xl font-bold">Prefer to talk first?</p>
              <p className="mt-2 max-w-[40ch] leading-relaxed text-ink/85">
                Ask us anything about Kowe before you start. We&apos;ll answer on WhatsApp or by email.
              </p>
              {wa && <WhatsAppButton href={wa} location="get_started" className="mt-5" />}
              {CONTACT_EMAIL && (
                <p className="mt-4 text-ink/85">
                  {wa ? "Or email " : "Email "}
                  <a href={`mailto:${CONTACT_EMAIL}`} className="font-medium underline decoration-accent-1 underline-offset-2">
                    {CONTACT_EMAIL}
                  </a>
                  .
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}
