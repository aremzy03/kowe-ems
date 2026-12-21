---
target: "localhost:3002/login find your school"
total_score: 27
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 1
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx"
target_fingerprint: "sha256:701efe8f422da73cd1b00b03f9480e58346caffee8c61a6326d30fc72dab1b10"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx
timestamp: 2026-12-16T14-05-36Z
slug: keting-src-components-login-loginflow-tsx-057bc720
---
# Critique: /login (find your school) — 27/40, Acceptable
Method: dual-agent (A design review, B detector + browser).

Heuristics: 1=3, 2=2, 3=3, 4=2, 5=2, 6=3, 7=3, 8=3, 9=3, 10=3.

Specificity: competent but category-generic "find your workspace" card; remembered-school card is the authored moment; desktop right two-thirds empty.
Detector: source clean; browser 3 findings, all deliberate brand (hard shadows, cream, stripes); contrast passes.

Priority issues
- [P1] The "couldn't find" error (p#...-error) has no role=alert/aria-live, so screen readers don't hear it. -> audit
- [P2] Assumes users know a slug: "Bright Stars Academy!" is rejected instead of converted; pasted link sits before a fixed .kowe.app suffix; lede "Type your school's Kowe address" shows on the remembered card too. Slugify spaced input, hide suffix on :// or dot, show lede only on finder; later a name search. -> clarify

Personas: Jordan (doesn't know a "Kowe address"; types the name and is told off), Sam (unannounced error), Casey ("Continue to Test Academy" wraps with a floating arrow at 375px).
Minor: "Kowe remembered this school on this device." passive; error border hidden under focus outline; "Not your school?" forgets immediately with no undo.
Questions: name search with state as the tie-breaker instead of slug entry? Use the empty desktop side for a preview of the school's sign-in?
