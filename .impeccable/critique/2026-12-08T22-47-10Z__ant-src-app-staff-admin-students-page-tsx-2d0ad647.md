---
target: /admin/students (guardians panel off-screen)
total_score: 20
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/tenant/src/app/(staff)/admin/students/page.tsx"
target_fingerprint: "sha256:bdc46f2cd5b4867a26f4b048e6b05d3e37eb0c7e7f6780f205d3f4c6326e70c2"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/tenant/src/app/(staff)/admin/students/page.tsx
timestamp: 2026-12-08T22-47-10Z
slug: ant-src-app-staff-admin-students-page-tsx-2d0ad647
---
Method: dual-agent (A: design review · B: detector + browser)

## Design Health Score
| # | Heuristic | Score | Key Issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 1 | Guardians opens a panel 3.7 screens (desktop) / 11 screens (phone) below the viewport; no scroll, focus move, aria-expanded or announcement |
| 2 | Match System / Real World | 3 | Good domain words; "Reissue" doesn't say the old code dies; "Used" unexplained |
| 3 | User Control and Freedom | 2 | Reissue and Unlink act instantly, no confirm or undo |
| 4 | Consistency and Standards | 2 | Edit/Delete open modals, Guardians opens a bottom panel, guardian Edit is inline: three patterns; detail page is read-only and sends users back to the list |
| 5 | Error Prevention | 2 | One-click Reissue invalidates a code parents may hold; "Guardians"→"Close" label swap shifts Edit/Delete ~32px under the cursor |
| 6 | Recognition Rather Than Recall | 2 | Panel title is the name only (two "Gbolahan Abubakar"s in data); user must remember which row they opened |
| 7 | Flexibility and Efficiency | 2 | Good search/filters/URL state; ~300 tab stops before the pager |
| 8 | Aesthetic and Minimalist Design | 2 | Six equal-weight text actions per row; Delete looks like Copy; table frame nested in card frame |
| 9 | Error Recovery | 2 | Row-action errors render at the page top, far from the row |
| 10 | Help and Documentation | 2 | Helpful header and modal notes; nothing on Reissue or "Used" |
| **Total** | | **20/40** | **Acceptable (bottom edge)** |

## Design Specificity Verdict
LLM: moderately specific. Linking codes in mono, admission numbers, JSS/SS arms, "Class this term", paper ruling are Kowe's. The structure is generic CRUD: a wall of row actions and a detail panel dumped at the bottom. The page's real job (getting parents linked) has no visible status in the list.
Deterministic scan: CLI clean (0 findings, exit 0) on page.tsx, ExportButton.tsx and components/ui. Browser overlay injected and ran: 10 anti-patterns before the click, 16 after. Agreed with review: nested cards (table frame inside Card; guardian table inside panel card); low-contrast grey "Not placed"/"Used" text. Design-system choices, not defects: hard offset shadows, cream palette, Space Grotesk (Paper Brutalism) — though shadows on the Pager and disabled panel buttons go against the "quiet on dense tables" intensity rule. False positives: 2 "text occluded" labels caused by the detector's own banner; duplicates from a second injection.

## Priority Issues
1. [P1] Guardians panel renders off-screen below the table and pager (page.tsx:660, button :514). Fix: open guardians in a drawer/sheet built on the existing dialog Modal (title = name + admission no., focus to title, return focus on close); keep the "Guardians" label; or move guardian management onto /admin/students/[id]. Stopgap: render first + scrollIntoView + focus heading. → /impeccable layout, /impeccable harden
2. [P1] Reissue and Unlink run with no confirmation and no feedback. Fix: confirm step stating the old code stops working / the parent loses access; success toast (Toast exists, unused here). → /impeccable harden
3. [P2] Row-action wall (6 actions/row, Delete looks like Copy, label swap shifts layout). Fix: Copy + Guardians visible, Reissue/Edit/Delete in an overflow menu, Delete distinct. → /impeccable distill
4. [P2] Feedback lands where the user isn't (page-top error and "Linking code for…" banner). Fix: toast or inline-in-row feedback. → /impeccable clarify
5. [P2] Phone layout: table scrolls sideways, rows ~185px tall, 50 rows ≈ 9,750px. Fix: Table stack + overflow menu; pass bare to drop the double frame. → /impeccable adapt

## Persona Red Flags
Alex: ~300 tab stops; click Guardians, scroll 3,300px, act, scroll back; misclick risk from the shifting buttons.
Sam: focus stays on a button now labelled "Close"; no aria-expanded/controls or announcement; the panel opens ~50 rows later in DOM order; Copied/Reissued not announced.
Jordan: clicks Guardians, sees "Close" and nothing else, decides the app is broken (the reported complaint); "Reissue" and "Used" unexplained; detail page sends them back to the same flow.

## Minor Observations
Header's four buttons wrap into a 2×2 block at 1280px; disabled primary buttons keep the stamped shadow and look pressable; add-student form pre-fills a hard-coded DOB (2015-04-12) an admin can save by accident; "Issue new" rows wrap Delete onto a second line.

## Questions to Consider
Should the list answer "who still has no parent linked?" with a status column and filter, instead of hosting a guardian editor? Why is the student detail page read-only? Is Reissue common enough to sit on every row?
