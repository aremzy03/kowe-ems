---
target: marketing landing page
total_score: 25
max_score: 32
na_heuristics: 7,10
p0_count: 0
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/app/page.tsx"
target_fingerprint: "sha256:526349fc2e081b8e31cd1ca6fe7c8eeb500ece608b68c46bf0e28eb69b869d77"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/app/page.tsx
timestamp: 2026-12-16T02-59-28Z
slug: ems-frontend-apps-marketing-src-app-page-tsx
---
Method: dual-agent (A: design-review subagent · B: detector subagent)

## Design Health Score: 25/32 (Good, 78%; #7 and #10 n/a for a Persuade page)
1 Status 3 (desktop: relay plays above the fold, unseen) · 2 Real world 4 · 3 Control 3 ("Play the tour" re-enables autoplay on touch) · 4 Consistency 3 (scroll-mt-20 stacked on 88px scroll-padding: anchors land 168px low) · 5 Error prevention 3 (no own form; Tally) · 6 Recognition 3 · 7 n/a · 8 Aesthetic 3 (10,000px on a 390px phone) · 9 Error recovery 3 (10s new-tab fallback) · 10 n/a

## Specificity
Authored for Kowe; relay is the thesis; Nigerian school vocabulary throughout. Generic stretches: Your data dl, Setup heading-beside-card; second half repeats H2+lede+artefact. Detector: CLI 0; overlay desktop 6 rules all brand false positives (hard-offset-shadow, cream, stripes, Inter, nested-cards = chat bubble); phone adds blinking-cursor (authored caret) and low-contrast 4.0:1 on the relay's unsaved "Publish results" (bg-kraft text-ink/60, Relay.tsx:254) — real. CLS 0.00004 desktop, 0.0002 phone. Phone loads 24 KB of screenshots; desktop ~182 KB WebP. Every keyframe has a reduced-motion path.

## Priority issues
- [P1] Phone waitlist CTA lands with the form below the fold: double scroll offset (scroll-mt-20 + scroll-padding-top 88px) plus intro copy push the form slot to y≈638 of 700. Fix: drop one offset; on phones put form/WhatsApp first or anchor the CTA at the form. → layout, adapt
- [P1] Desktop relay plays above the fold: xl 4-column desks share a top edge, all "reached" at load; whole relay finishes while only desk headers show. Fix: shorter hero so the strip fits at 1440x800, or trigger on ~60% of strip visible. → animate, layout
- [P2] Phone page ~10,000px, waitlist at ~8,750; What-changes 1,724px stacked. Fix: collapse What-changes on phones, trim Trust, fold Setup into waitlist card. → distill
- [P2] Phone screenshot crops still small (620px crop at 287px, text 7–9px). Fix: tighter crops (3 students × 2 columns) or a large labelled detail. → adapt
- [P3] Relay collisions: 52/60 chip covers "53" (step 3) and "Highest total" (step 4); "82 · A1" orphans A1 at 390px; "Published · parents told" wraps at 320px. → polish

## Personas
Jordan: H1 riddle unseen-relay on desktop; "desk" and "linking code" unexplained. Riley: "Play the tour" on touch re-enables 10s rotation; waitlist grid auto column overflows at 320px with long unbreakable strings (use minmax(0,1fr)). Casey: no anchors on phones; CTA lands short of form. Proprietor from WhatsApp: "is it free / no obligation?" unanswered; hero WhatsApp is a quiet text link though it's their channel.

## Minor
37 text nodes at 11–12px; nav anchors only ≥1024px; Setup heading centred leaves empty band; Trust dl max-w leaves 40% empty; Fees CTA visually weakest of the three; surface brief still says "free pilot".

## Questions
Waitlist form or WhatsApp button inside the hero on phones? Let the visitor type "52" themselves? Should fees lead and the relay come second?
