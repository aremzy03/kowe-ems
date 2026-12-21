---
target: "localhost:3002/login find your school (name search)"
total_score: 23
max_score: 40
na_heuristics: 
p0_count: 2
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx"
target_fingerprint: "sha256:194db692344a72e23428297619014ad66b7b20aa45454853f92ad57f09ef933c"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx
timestamp: 2026-12-17T08-09-33Z
slug: keting-src-components-login-loginflow-tsx-057bc720
---
# Critique (3rd run, after name search): /login — 23/40, Acceptable
Method: dual-agent. Heuristics: 1=2, 2=3, 3=2, 4=2, 5=1, 6=3, 7=3, 8=3, 9=1, 10=3.
Specificity: specific (ruled paper, kraft suffix, mono hosts, indigo active row). Combobox ARIA solid; contrast all >= 5.09:1; options 58px.
Detector: CLI 0; overlay only brand rules. CLS: the in-flow list pushes Continue ~118px; scrollbar appearing shifts the page ~8px.
Priority issues
- [P0] Continue uses `shown` (list open) not `results`; single-word names are addressLike, so "Test" (2 matches) looks up test.kowe.app and says not found; "No school on Kowe matches 'Test Academy'" shows beside the list. -> harden
- [P0] Dead click: blur closes the in-flow list, Continue jumps ~120px under the pointer; click lost. Overlay the list or delay close. -> harden
- [P1] Failed/rate-limited search is silent, live region stale, then Continue blames spelling. Add searchFailed state + message; skip name->address fallback. -> harden
- [P1] Phone: keyboard hides suggestions (field at ~y345 of 667); .kowe.app chip squeezes single-word names. Scroll field to top on focus; show suffix only for address evidence. -> adapt
- [P2] Copy drift: "Use another address", "Keep typing", link-not-found says spelling, help hidden under saved card, no undo for forget. -> clarify
Also seen: first lookup once returned status 0 ("can't reach"); "Searching…" appears only after 900 ms.
