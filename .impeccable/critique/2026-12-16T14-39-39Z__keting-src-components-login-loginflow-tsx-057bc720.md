---
target: "localhost:3002/login find your school"
total_score: 28
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 1
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx"
target_fingerprint: "sha256:07e619a23c60a7c11af01e14ec5a08abf25c716582fc8c6bb8098e4d8cb4b9ea"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/login/LoginFlow.tsx
timestamp: 2026-12-16T14-39-39Z
slug: keting-src-components-login-loginflow-tsx-057bc720
---
# Critique (2nd run): /login — 28/40, Good (borderline)
Method: dual-agent. Heuristics: 1=3, 2=2, 3=3, 4=3, 5=2, 6=3, 7=4, 8=3, 9=3, 10=2.
Specificity: on-brand but thin; the remembered-school card is the strong moment.
Detector: CLI 0; overlay only brand rules; contrast passes; error is role=alert; focus visible via wrapper.
Priority issues
- [P1] Invites a name but only slugifies it; a typed name sits beside .kowe.app. Hide suffix on spaces, label "School name or address"; backend name search (top 3 cards with state); else soften hint. -> clarify (+ backend)
- [P3] "Don't know the address?" shows under the remembered card; card shifts with scrollbar (scrollbar-gutter: stable); no contact for the truly stuck. -> polish
Personas: Jordan (types the name, dead end), Casey (fine), Sam (fine).
