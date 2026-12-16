"use client";

import { SCHOOL_DOMAIN } from "@/lib/site";
import type { Section } from "@/lib/signup-api";

export const SECTION_LABELS: Record<Section, string> = {
  nursery: "Nursery",
  primary: "Primary",
  jss: "JSS",
  ss: "SS",
};

export type SlipStage = "draft" | "building" | "ready";

const STAMP: Record<SlipStage, { label: string; className: string }> = {
  draft: { label: "Draft", className: "border-ink/60 text-ink/70" },
  building: { label: "Building", className: "border-accent-2-ink bg-accent-2/15 text-accent-2-ink" },
  ready: { label: "Ready", className: "border-success-ink bg-wash-success text-success-ink relay-pop" },
};

type SlipProps = {
  schoolName: string;
  slug: string;
  sections: Section[];
  state: string;
  owner: string;
  stage: SlipStage;
  className?: string;
};

/**
 * The school's record as the owner fills it in: the same sheet becomes the
 * school once it's built (the marketing page's one-record thesis).
 */
export function Slip({ schoolName, slug, sections, state, owner, stage, className = "" }: SlipProps) {
  const rows: [string, React.ReactNode, boolean][] = [
    ["Owner", owner || "—", !owner],
    [
      "Sections",
      sections.length ? (
        <span className="flex flex-wrap gap-1.5">
          {sections.map((s) => (
            <span key={s} className="stamp rounded-nb-sm border-[1.5px] border-ink bg-paper px-1.5 py-0.5">
              {SECTION_LABELS[s]}
            </span>
          ))}
        </span>
      ) : (
        "—"
      ),
      !sections.length,
    ],
    ["State", state || "—", !state],
  ];

  return (
    <figure
      aria-label="Your school's record"
      className={`relative overflow-hidden rounded-nb-lg border-[3px] border-ink bg-paper-field shadow-nb-lg ${className}`}
    >
      <div className="border-b-2 border-ink bg-kraft py-4 pl-5 pr-28">
        <p className={`font-heading text-2xl font-bold leading-tight text-balance ${schoolName ? "" : "text-ink/70"}`}>
          {schoolName || "Your school"}
        </p>
        <p className="mt-2 font-mono text-[15px] [overflow-wrap:anywhere]">
          <span className={slug ? "font-bold" : "text-ink/70"}>{slug || "your-school"}</span>
          <span className="text-ink/70">.{SCHOOL_DOMAIN}</span>
        </p>
      </div>
      <dl className="divide-y divide-rule px-5">
        {rows.map(([label, value, empty]) => (
          <div key={label} className="grid grid-cols-[6.5rem_1fr] items-baseline gap-3 py-3">
            <dt className="stamp text-ink/70">{label}</dt>
            <dd className={`text-[15px] ${empty ? "text-ink/70" : "font-medium"}`}>{value}</dd>
          </div>
        ))}
      </dl>
      <Stamp stage={stage} className="absolute right-4 top-4" />
    </figure>
  );
}

/** DRAFT, BUILDING or READY. Keyed by stage so READY pops in when it lands. */
function Stamp({ stage, className = "" }: { stage: SlipStage; className?: string }) {
  const stamp = STAMP[stage];
  return (
    <span
      key={stage}
      className={`stamp rotate-[4deg] rounded-nb-sm border-2 px-2 py-1 text-[12px] ${stamp.className} ${className}`}
    >
      {stamp.label}
    </span>
  );
}

/**
 * The record's head on phones, where the full Slip would sit below the
 * form: the name, the address and the stamp, so the owner sees the school
 * take shape and the READY stamp land.
 */
export function SlipStrip({ schoolName, slug, stage }: { schoolName: string; slug: string; stage: SlipStage }) {
  return (
    <figure
      aria-label="Your school's record"
      className="flex items-center justify-between gap-3 rounded-nb border-2 border-ink bg-kraft px-4 py-3"
    >
      <div className="min-w-0">
        <p className="truncate font-heading text-lg font-bold leading-tight">{schoolName || "Your school"}</p>
        <p className="mt-0.5 truncate font-mono text-[14px]">
          <span className="font-bold">{slug || "your-school"}</span>
          <span className="text-ink/70">.{SCHOOL_DOMAIN}</span>
        </p>
      </div>
      <Stamp key={stage} stage={stage} className="shrink-0" />
    </figure>
  );
}
