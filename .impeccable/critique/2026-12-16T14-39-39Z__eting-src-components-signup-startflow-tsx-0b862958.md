---
target: "localhost:3002/start sign-up"
total_score: 30
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 2
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/signup/StartFlow.tsx"
target_fingerprint: "sha256:cd659328fdb61af40eebb2c196f7f7d17681cb15c5e39896f380afd588d16322"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/signup/StartFlow.tsx
timestamp: 2026-12-16T14-39-39Z
slug: eting-src-components-signup-startflow-tsx-0b862958
---
# Critique (2nd run): /start — 30/40, Good
Method: dual-agent. Heuristics: 1=3, 2=4, 3=3, 4=3, 5=3, 6=4, 7=3, 8=3, 9=2, 10=2.
Specificity: authored (Slip/stamps; SlipStrip on phones). Weakest: the Building/Ready peak.
Detector: CLI 0; overlay real findings on screen 3 — straggler ("address." alone), nested-cards (AddressPreview in form card); rest is brand. All text >= 4.5:1 except resend countdown (linkClass disabled:text-ink/55, ~3.6:1). Focus rings solid.
Priority issues
- [P1] Ready auto-opens after 2.5 s; no copy/share of the new link; stepper never "done"; build lines timed, not real. -> delight
- [P1] Failure lacks reassurance; ContactLine empty without env (require CONTACT_EMAIL when SIGNUP_OPEN); mid-build 404 treated as expired though school may exist; focus not moved on Failed/Ready/Expired. -> harden
- [P2] "Pick carefully" caution in success green; taken reason printed twice; address shown 3x on phone screen 3; coral section chips (coral = fee-due in DESIGN.md); countdown contrast. -> clarify, polish
- [P2] Phone: H1+lede+stepper ~330px on every screen; "Wrong email?" below fold on screen 2. -> adapt
Personas: Jordan ("Web address" jargon, no spam hint), Sam (countdown contrast, focus on state change, "Checking…" chatter), Casey (sessionStorage per tab; 2.5 s auto-open).
Note: the reviewer's "build status re-announces every 2.4 s" is wrong (line index clamps; 2 changes).
