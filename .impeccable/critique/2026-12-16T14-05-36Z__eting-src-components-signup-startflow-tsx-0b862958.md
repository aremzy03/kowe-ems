---
target: "localhost:3002/start sign-up"
total_score: 25
max_score: 40
na_heuristics: 
p0_count: 1
p1_count: 3
target_identity: "file:/home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/signup/StartFlow.tsx"
target_fingerprint: "sha256:0a87b411faa7d014fc53b1ff4179184cdbfdfed732257f8ee9c112b04b225022"
target_path: /home/aremzy03/Document/cursor_projects/personal_projects/kowe-ems/EMS-frontend/apps/marketing/src/components/signup/StartFlow.tsx
timestamp: 2026-12-16T14-05-36Z
slug: eting-src-components-signup-startflow-tsx-0b862958
---
# Critique: /start (self-serve school sign-up) — 25/40, Acceptable
Method: dual-agent (A design review, B detector + browser).

Heuristics: 1=3, 2=3, 3=2, 4=3, 5=2, 6=3, 7=2, 8=3, 9=2, 10=2.

Specificity: authored (live Slip, DRAFT/BUILDING/READY stamp, local copy); Slip hidden on phones for steps 1-3 and static on step 1.
Detector: source clean; browser 8 findings — real: ink/45 & ink/55 contrast (stepper 3.6:1, Slip 2.6-3.3:1, placeholders 3.2:1); false positives: hard shadows, cream, stripes, Inter share.

Priority issues
- [P0] StartFlow.tsx:860 "You can change it later" on the address is false (no slug rename); Terms/Privacy href="#" (:817,:821) behind a required checkbox. Fix copy; keep SIGNUP_OPEN off until /terms and /privacy exist. -> clarify
- [P1] controls.tsx:7 fieldClass lacks focus-visible:outline (Tailwind v4) so text inputs show no focus ring; field errors not announced, focus not moved; build role=status speaks every 2.4s; ink/45-55 contrast. -> audit
- [P1] Step 3 holds 7 decisions incl. the permanent address; split into name+address (with large preview) and sections/state/password/terms, or move password after verification. -> distill
- [P1] Build wait/hand-off: lines stop at third message; slow help empty without contact env; failure resets stamp to DRAFT; slug clash offers only Try again; Ready redirects in 900ms with no Open link; stamp off-screen on phones. -> harden, delight

Personas: Jordan (permanent address presented as changeable; dead Terms link), Sam (no input focus ring, silent errors, chatty status), Casey (CTA ~2 screens down at 375px; Slip absent until step 4; expiry clears names).
Minor: code no auto-submit at 6 digits; existing-account password has no forgot link; stepper "Email" vs "Check your email".
Questions: choose the address later from /admin/setup? Compact sticky record strip on mobile instead of progress bars?
