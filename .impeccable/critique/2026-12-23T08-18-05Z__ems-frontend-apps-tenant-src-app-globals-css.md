---
target: dark theme (tenant + platform)
total_score: 27
max_score: 36
na_heuristics: 10
p0_count: 0
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/tenant/src/app/globals.css"
target_fingerprint: "sha256:f9e5b296a30a715285ddc60ce9d8639c4336e439f0524faace1eb0975a78e563"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/tenant/src/app/globals.css
timestamp: 2026-12-23T08-18-05Z
slug: ems-frontend-apps-tenant-src-app-globals-css
---
Method: dual-agent (A: design-review subagent · B: detector subagent). Scope: dark theme ("ink sheet") of tenant + platform apps.

## Design Health Score: 27/36 (Good, 75%; #10 n/a, not theme-dependent)
1 Status 3 (teacher progress bar 1.74:1; parent active tab 1.21:1) · 2 Real world 3 (signature/logo preview on charcoal) · 3 Control 4 · 4 Consistency 3 (native checkboxes; danger turns salmon) · 5 Error prevention 3 (pastel destructive button) · 6 Recognition 3 (row hover 1.085:1) · 7 Flexibility 3 · 8 Aesthetic 2 (cream badge shadows + cream hatching invert the intensity dial in tables) · 9 Error recovery 3 · 10 n/a

## Identity verdict
Faithful ink sheet, not generic dark SaaS: disciplined token flip, cream hairlines and offset shadows, indigo block + cream shadow, reversed logo, black scrims, color-scheme follows. Drift: cream shadow-nb-sm on every badge and cream PencilBars hatch are louder on charcoal than their light counterparts; danger-ink fill reads soft; inverted cream button outshouts primary.

## Detector
CLI 0 findings both apps (regex-only on TSX). Overlay dark: brand rules only, plus low-contrast 4.3:1 "Back to checklist" (#A898FF on wash-success), skipped headings (student detail, results), nested-cards on table wrappers (false positive). Sweep: no enabled body/heading text fails; placeholders 5.2+; focus rings 6–7.6:1; icons currentColor; reversed logos everywhere. Platform globals.css lacks tenant's :focus-visible and ::selection rules ("Forgot password?" gets UA ring).

## Priority issues
- [P1] Uploaded signature/logo invisible: /admin/school preview well is bg-paper (charcoal); dark signature ~1:1 (admin/school/page.tsx:117). Fix: fixed bg-cream paper well in both themes. → harden
- [P1] Print from dark is near-blank: no @media print; CollectionsReport.tsx:98 window.print() prints cream on white. Fix: @media print resets light tokens + color-scheme light in both globals.css. → harden
- [P2] Indigo fills without edge: accent-accent-1 checkboxes 2.32:1 on card, 1.95:1 on kraft (10 sites); teacher progress bar 1.74:1 (teacher/page.tsx:70-72). Fix: dark:accent-accent-1-ink; bordered kraft track. → colorize
- [P2] Intensity dial inverted in dense data: badge.tsx:35 cream shadow-nb-sm, pencil-bars.tsx:79-86 cream hatch. Fix: no shadow on table badges / softer dark -sm shadow; softer dark hatch. → quieter
- [P2] Contrast at the edges: accent-1-ink on wash-success 4.35, wash-warning 3.90; danger-ink on wash-warning 4.34; ink/30–45 glyphs (timetable +, register ·, notifications —); table row hover 1.085 (table.tsx:61); border-ink/25 chips/tiles 2.15; rule 1.36. Fix: accent-1-ink ≈#B4A6FF, /55 floor for informational glyphs, hover /[0.07], interactive outlines /50, rule ≈#4A4553. → audit, polish
- [P3] Danger button pastel (bg-danger-ink); inverted button brightest object. → colorize

## Personas
Jordan: signature upload looks failed; disabled plum buttons ambiguous. Riley: invisible row hover, 1.36 dividers, unmarked register days look blank. Casey: phone bottom bar active tab 1.21:1. Late bursar on Android: blank collections printout, faint checkboxes, noisy badge shadows, safe-looking Delete. Parent outdoors on Auto: low-luminance charcoal in sun; ink/40 "₦ —" on fees/pay vanishes.

## Minor
themeColor follows OS not kowe-theme (layout.tsx:46-47); AnalyticsPreferenceCard bg-white knob; admin/setup bg-success text-paper-card breaks §12 rule; no small reversed mark cut; platform focus/selection rules missing; teacher marks read-only bg-ink/5 unverified.

## Questions
Should "paper stays paper" (signatures, crests, previews, print) be a §12 rule? Should dark shadows step down so the intensity dial means the same in both themes? Should parent pages default to Light or offer an outdoor high-contrast mode?
