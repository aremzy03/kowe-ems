---
target: kowe.app/login school finder
total_score: 29
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx"
target_fingerprint: "sha256:8b2e0241946a78aa66c9410726810bdcbfc1c0eb47aea3b7f6e87dbe0f5604c8"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx
timestamp: 2026-12-17T13-06-32Z
slug: keting-src-components-login-loginflow-tsx-057bc720
---
Method: dual-agent (A: design review · B: detector + browser)

## Design Health Score
| # | Heuristic | Score | Key Issue |
|---|---|---|---|
| 1 | Visibility of System Status | 3 | "Choose yours from the list" exists only for screen readers |
| 2 | Match System / Real World | 3 | "address, the part before .kowe.app" is a technical idea for parents |
| 3 | User Control and Freedom | 3 | "Find another" forgets the school before a new one is chosen |
| 4 | Consistency and Standards | 2 | Typing the exact name "test academy" doesn't open it; exact match checks the slug only |
| 5 | Error Prevention | 3 | After an ambiguous Continue, row 1 is preselected, so Enter opens an arbitrary school |
| 6 | Recognition Rather Than Recall | 3 | A pasted link gets no "found" preview before Continue |
| 7 | Flexibility and Efficiency | 3 | Name, address and link in one field; no typo tolerance |
| 8 | Aesthetic and Minimalist Design | 3 | Calm, but the right 60% of the desktop page is empty |
| 9 | Error Recovery | 3 | A misspelt one-word name shows a .kowe.app suffix instead of "no match" |
| 10 | Help and Documentation | 3 | Help line hidden while the remembered card shows |
| **Total** | | **29/40** | **Good** |

## Design Specificity
Mostly specific: the remembered-school card, mono addresses, the conditional suffix and the admin/bursar/WhatsApp help line belong to Kowe. The composition (H1 + one card, empty right side) is generic. Detector: CLI 0 findings; overlay flags hard-offset-shadow, cream-palette, repeating-stripes-gradient, all deliberate Paper Brutalism (false positives). Contrast all AA (5.5–11.9:1), no console errors, search debounced.

## Priority Issues
1. [P1] The exact name doesn't win: "test academy" + Continue reopens a 2-row list (LoginFlow.tsx:304 compares slug only). Fix: also treat a normalised school_name === query as exact. /impeccable harden
2. [P1] The ambiguous-match prompt is invisible and row 1 is preselected: setActive(0) at :308 fills Kowe Academy/Test Academy in indigo, the prompt is sr-only, and Enter opens it. Fix: show "2 schools match. Pick yours." in the hint line; keep nothing preselected. /impeccable clarify
3. [P2] A misspelt one-word name silently becomes an address ("acadmy" → .kowe.app suffix, no no-match line). Fix: show the no-match line for one-word queries too, with "If that's your school's address, press Continue." /impeccable clarify
4. [P2] Undo drops focus to <body>; "Find another" forgets before a replacement is chosen. Fix: focus the Continue link after Undo; forget only when a new school is opened. /impeccable harden
5. [P2] Small tap targets on phones: "Find another" 23px, "Undo" 38×23, "Back to kowe.app" 23px tall. Fix: min-h-11 tap areas. /impeccable adapt

## Persona Red Flags
- Jordan (first-timer): types the full name, Continue bounces back to the same list with no visible reason.
- Sam (screen reader): focus lost after Undo; the Undo notice is not announced; lookup errors not tied to the field (no aria-invalid/aria-describedby).
- Casey (375px): with 3 results open, Continue falls below the fold; 23px links.
- Nigerian parent: common words ("Royal", "Kings") hit the 3-result cap with no "add a word" hint; "St." vs "Saint" fails strict matching; one remembered school per shared phone.

## Minor Observations
- Silent 3-result cap: add "Showing 3. Add a word to narrow it down."
- Local suffix reads .kowe.app while rows read testacademy.localhost:3000 (NEXT_PUBLIC_SCHOOL_DOMAIN unset locally).
- Kowe Academy's address is demo.localhost:3000 (seed data).
- Hover changes the active row, so a resting pointer changes what Enter picks.
- ~4px layout shift when the list adds a scrollbar.
- Focus ring on the indigo "Continue to …" button reads weakly.

## Questions
- Should a single exact match or a pasted school link skip Continue and open straight away?
- Should the hint lead with "paste the link your school sent you" and drop "address" for parents?
- Should the device remember more than one school?
