---
target: marketing landing page
total_score: 22
max_score: 32
na_heuristics: 7,10
p0_count: 1
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/app/page.tsx"
target_fingerprint: "sha256:5c8c1ea7b11ebb718c2e1bfeaca2838391e58c0596a6c516e17a50f9a816ec45"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/app/page.tsx
timestamp: 2026-12-16T02-26-58Z
slug: ems-frontend-apps-marketing-src-app-page-tsx
closed: true
---
Method: dual-agent (A: design-review subagent · B: detector subagent)

## Design Health Score: 22/32 (Good, 69%; #7 and #10 n/a for a Persuade page)
1 Status 3 (relay snaps from finished to empty with no cue) · 2 Real world 3 (class codes JSS 2A / JSS2 A / SS1 B / SSS 1B) · 3 Control 2 (relay loops forever, no pause/replay; tour auto-rotates on touch) · 4 Consistency 3 (dead login controls, coral Go at 45%) · 5 Error prevention 3 · 6 Recognition 3 (no active nav state) · 7 n/a · 8 Aesthetic 3 (two perpetual motions; every H2 same 3.5rem) · 9 Error recovery 2 (CTA lands on "opens shortly" if env vars missing) · 10 n/a

## Specificity
Authored for Kowe: relay carries the thesis; Tobi Adeyemi / ₦30,000 / RCT-2025-0142 / "3rd of 34" recur across relay, fees ledger and parent screenshot; precise local vocabulary. Middle sections (Trust, Setup) flatten. Detector: CLI 0 findings; browser overlay 6 rules desktop (hard-offset-shadow, cream-palette, overused-font, repeating-stripes — brand false positives; nested-cards on relay bubbles — likely false positive; skipped-heading h1→h3 in Relay.tsx — real), phone adds 2 stragglers (fees lede "itself.", footer "schools"). Surface brief is stale: page deliberately switched pilot→waitlist in d584b9c.

## Priority issues
- [P0] Waitlist CTA has no destination: Tally/WhatsApp/email env vars empty; prod degrades to "Sign-ups open soon" with no link; WhatsApp is secondary. Fix: fail prod build when unset; WhatsApp co-primary with prefilled message; WhatsApp link by hero CTA. → harden, onboard
- [P1] Relay misfires: threshold 0.6 doesn't trigger at 711px laptop height; per-desk gating strands phone users with empty WhatsApp phone; loops forever (HOLD 4200, for(;;)) failing WCAG 2.2.2; Reveal shifts layout ~50px each loop. Fix: threshold ~0.35, play chain once on teacher desk, rest on finished state + Replay stamp, reserve Reveal height. → animate
- [P1] No reason to join now and trust gaps: "Not live yet" with no timeframe/benefit; Trust title "own database" contradicts body "own part of the database"; no person behind Kowe. Fix: one-line benefit of joining early, retitle "Each school's records are kept apart", named founder + city + WhatsApp. → clarify
- [P2] Disabled "Log in to your school" in nav (2.76:1) and footer finder with faded Go: "not yet" at top and bottom. Fix: remove until live. → distill
- [P2] Phones: role screenshots at ~0.19 scale (text ~4-5px), 7s dwell for ~60 words, no hold on touch, ~540KB JPEGs, no srcset. Fix: phone crops via srcset, no auto-rotate below md, preload next only. → adapt, optimize

## Personas
Jordan: headline doesn't say school software; CTA lands on empty box; no cost/when answer. Riley: relay stranded mid-sequence; class-code inconsistency; trust contradiction; H1 nowrap overflows at 320px. Casey: 1,550px of stacked desks; no thumb-zone CTA after hero; unreadable screenshots; pl-14 in What-changes table. Proprietor from WhatsApp: no WhatsApp path; "is it free?" unanswered; pays data for 4 font families + unreadable screenshots.

## Minor
"English / 75" wraps in PDF bubble; 52/60 chip covers "Highest total 90"; no mid-page CTA after Fees; role panel height 603→627 on Parent; stragglers; skipped heading.

## Questions
Final CTA as a WhatsApp bubble? What does a proprietor gain by joining now? Should the phone tell the story as one parent's WhatsApp thread instead of four stacked desks?
