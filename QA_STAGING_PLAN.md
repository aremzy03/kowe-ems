# Kowe — Staging QA Plan (E2E, performance, security)

**Started:** 2026-12-11 · **Targets:** `platform.kowe-staging.app`, `sgss.kowe-staging.app`, API `api.kowe-staging.app`
**Ground rules (agreed):** no prod yet, so load is unrestricted; all staging data is dummy; Paystack is in test mode; WhatsApp is not wired; **email is live**, so test recipients use addresses the owner controls (or `+qa` aliases); every QA session is tagged so PostHog can filter it out.

**QA tagging:** User-Agent `kowe-qa-claude/1.0` on scripted traffic; browser sessions set the PostHog person property `qa=true`.

---

## 0. Inventory (from code, 2026-12-11)

- **API:** ~200 routes across `auth`, `memberships`, `academics`, `assessment`, `attendance`, `finance`, `communications`, `platform`, `audit`, `webhooks/paystack`. Full dump: run the route dumper (see §5).
- **Tenant app roles:** admin (~45 pages), bursar (~16), teacher (8), parent (12), public (login, signup, invites, password reset, transcript `verify/[code]`).
- **Platform app:** tenants, tenant detail, bank accounts (payment-account approvals), webhooks log, account, 2FA.
- **Permission classes in play:** `IsSchoolAdmin`, `IsAdminOrBursar`, `IsAdminOrTeacher(OrParent|OrBursar)`, `IsTeacher`, `IsParent`, `IsAssignedTeacherOrAdmin`, `IsAssignedClassTeacherOrAdmin`, `HasLinkedStudentAccess`, `IsPlatformAdmin`, `AllowAny` (signup, invite accept, password reset, 2FA verify, transcript verify, CSRF, logout).
- **Throttles (affect load tests):** `anon` 120/min, `user` 600/min, `auth`, `payment_init` 10/min, `linking_code` 10/h, `report_card` 30/min, `report_card_regenerate` 5/h, `receipt` 60/min, `gateway_check` 20/min, `bank_resolve` 30/h, `transcript_verify` 30/min.

## 1. Findings so far (unauthenticated probe)

| # | Severity | Finding | Evidence |
|---|---|---|---|
| F-1 | Medium | Tenant and platform frontends send **no security headers**: no CSP, `X-Frame-Options`/`frame-ancestors`, `X-Content-Type-Options`, `Referrer-Policy` or HSTS. Login pages can be framed (clickjacking). | `curl -I https://sgss.kowe-staging.app/login`: only Cloudflare headers. `next.config.ts` in both apps has no `headers()`. |
| F-2 | Low | `/dev/api-ping` and `/dev/ui` are served from the deployed tenant app with no environment gate. | Both return 200 on `sgss.kowe-staging.app`. |
| F-3 | Info | API HSTS is `max-age=300` on staging. Confirm the production value is ≥ 1 year. | `/api/auth/csrf/` response. |
| F-4 | Info | `/api/health/ready/` is public and names its dependencies (database, cache, storage). Fine for an uptime probe; consider restricting it to Cloudflare or the internal network. | 200 with a checks body. |
| F-5 | Info | Any subdomain (e.g. `nonexistent-zz.kowe-staging.app`) serves the tenant login page; only the API rejects the unknown slug (400). Consider a "school not found" page. | 200 on the frontend, 400 from the API. |
| F-6 | Nit | Invite email reads "invited to join … as a Admin" (article not adjusted for the role). | qa2 admin invite, 2026-12-11. |
| ✓ | — | A TOTP code already used (enroll confirm) is refused when replayed in the same 30 s window. | `2fa/verify` → 400 "Invalid authentication code." |
| ✓ | — | The qa2 admin token is refused on sgss (`me`, students, members → 401). | 2026-12-11 |
| ✓ | — | CORS does not reflect an arbitrary `Origin`. | No `Access-Control-Allow-Origin` for `https://evil.example`. |
| ✓ | — | A pre-2FA admin token is refused on `me`, students, invoices, members, `2fa/status` and `2fa/reenroll` (H-4 holds live). | All 401. |
| ✓ | — | sgss teacher and parent tokens sent with `X-Tenant-Slug: qa2` → 401 on every endpoint tried; `public` and unknown slugs → 400 (M-12 holds live). | 2026-12-11 |
| ✓ | — | The CSRF cookie is `Secure; SameSite=Lax`. | `/api/auth/csrf/` |

## 1b. Authorization results (2026-12-11)

**qa2 fixture** (all QA-controlled, creds + TOTP secrets in `qa/.env.staging`): admin and bursar (2FA enrolled by QA), teacher (form teacher of JSS1 A and Mathematics teacher, *not* English), `parent` linked to Ada Okafor, `parent2` with no links. Students Ada, Bayo and Chika; one session and term, a fee structure and 3 invoices; MTH and ENG components. Rebuild with `qa/seed/seed_qa2.py`.

**Matrix** (`qa/security/authz_matrix.py`, 291 route-methods × 9 personas, 2,314 requests). Personas: anon, admin, bursar, teacher, parent, platform-admin-into-tenant, pre-2FA admin, and the sgss teacher and parent sent with the qa2 slug.
- **0 cases of access where it should be refused. 0 server errors.**
- 14 refused where the permission class alone would allow. All intended: other-school and platform tokens are refused even on `AllowAny`/`IsAuthenticated` routes (stricter than needed); transcript requests are parent/admin only inside the view; parent + random student → 403.
- Pre-2FA admin token: refused everywhere except the two enroll endpoints, and those refuse when a device is already confirmed (no 2FA bypass by password alone).

**Object-level** (`qa/security/idor_checks.py`, 26 checks, all pass):
- Unlinked parent and linked-parent-other-child → results, report card, attendance summary, daily attendance, `my-students/<id>` and payment initialize are all refused; `my-invoices` shows only the linked child's invoices.
- Teacher can write Mathematics scores, cannot write English (single or bulk), and never sees English scores in lists.
- Cross-tenant object IDs (qa2 IDs from sgss, and the reverse) → 400/403/404 on results, attendance, student detail and payment initialize.

**Minor notes**
| # | Severity | Note |
|---|---|---|
| F-7 | Info | `GET /api/assessment/scores/?assessment_component=` ignores the filter (returns all of the caller's visible scores). Functional only. |
| F-8 | Info | Public `transcripts/verify/<code>/` returns 401 when the request carries another school's token. Only matters if a browser sends a stale cross-school token; worth one E2E check of the verify page. |

## 1c. Security deep-dive (2026-12-11)

### Findings to fix

| # | Severity | Finding | Evidence | Fix |
|---|---|---|---|---|
| S-1 | **High** | **Next.js 15.5.24** (tenant + platform) is in the range of 7 advisories, including **critical GHSA-2464-fhr4-w9xw (unauthenticated RCE in the Image Optimization API involving SVG)** and a high Server Actions DoS. The optimizer is live on both apps (`/_next/image?url=/favicon.ico` → 200) though nothing uses `next/image`. Remote URLs and local SVGs are currently refused (400), so exploitability is unconfirmed. | `npm audit --omit=dev` | Bump to `next@15.5.29`. Also set `images: { unoptimized: true }` in both `next.config.ts` to remove the unused endpoint. |
| S-2 | Medium | **WeasyPrint 68.1**: PYSEC-2026-4311 (high), plus PYSEC-2026-3940 (`url_fetcher` bypass) and PYSEC-2026-3412 (CSS injection via presentational hints). Our templates are safe today (see below), but the PDF engine renders school-controlled text. | `pip-audit` | Upgrade to ≥ 70.0. Add a `url_fetcher` that allows only `data:` URIs (defence in depth: today a stray `<img src=file://…>` would be fetched if escaping ever slipped). |
| S-3 | Medium | **DRF 3.18.0**: CVE-2026-114136 (unauthenticated bypass of `DATA_UPLOAD_MAX_MEMORY_SIZE` → arbitrary worker memory) and CVE-2026-114138 (Accept-header parsing DoS). | `pip-audit` | Upgrade to ≥ 3.18.2. |
| S-4 | Medium | **Pillow 12.3.0**: 42 advisories, fixed in 13.0.0. Pillow decodes every logo/signature upload. | `pip-audit` | Upgrade to ≥ 13.0.0. |
| S-5 | Low | **Decompression bomb → 500.** A 48 KB PNG declaring 20000×20000 px crashes the logo upload with a 500, because `DecompressionBombError` isn't caught in `clean_image` (`academics/school_profile.py`). Images between ~89M and ~179M px only warn, and `image.load()` then allocates hundreds of MB. Admin-only. | `PUT /api/academics/school-profile/logo/` → 500 | Check `probe.size` (e.g. ≤ 25 M px) before `load()`, and add `Image.DecompressionBombError` to the `except`. |
| S-6 | Low | Frontend npm advisories: `sharp` (librsvg), `zod`, `source-map-js`, `postcss` (via next); `cross-spawn` is Windows-only (not exploitable on our Linux images). | `npm audit` | `npm audit fix`, then the Next bump (S-1). |
| S-7 | Action | **Confirm `NUM_PROXIES=2` in the staging and prod API env (Dokploy).** `production.py` defaults to 1, which makes every user behind the same Cloudflare edge share one throttle bucket, including the 5/min login limit. (The failed-login lockout is per email, so it isn't affected.) This can't be observed from outside. | `config/settings/production.py:91` | Done for staging: set in Dokploy (confirmed by the owner, 2026-12-14). Set it for production too. |
| S-8 | Info | **Lockout can be used to lock someone out.** Anyone who knows an email can send 10 wrong passwords and block that account's login for the rest of the 15-minute window, then repeat. Usual trade-off of per-account lockout. | `accounts/lockout.py`; seen live on `parent2` | Accept for now, or count failures per email + IP with a higher per-email cap. |

### Fix status (2026-12-14, merged to staging in PR #8; see the retest below)

| # | Status | What changed |
|---|---|---|
| S-1 | Fixed | `next@15.5.29` in all three apps; `images.unoptimized` on tenant and platform, so `/_next/image` is 404. |
| S-2 | Fixed | `weasyprint==70.0`. All five PDFs render through `documents/pdf.py`, which loads only `data:` URIs. Old and new output compared for 12 test documents: identical apart from the dash pattern of the cut-lines on parent slips. |
| S-3 | Fixed | `djangorestframework==3.18.2`. |
| S-4 | Fixed | `Pillow==13.0.0`. |
| S-5 | Fixed | Images over 25 megapixels get a 400 before they are decoded. |
| S-6 | Fixed, one left | `npm audit fix` applied. Left: the `postcss` copy bundled inside Next (high). It only processes our own CSS at build time; npm's only fix is Next 16. |
| S-7 | Done for staging | `NUM_PROXIES=2` is set in Dokploy (confirmed by the owner, 2026-12-14). Set it for production too. |
| S-8 | Accepted for now | |
| S-9 | Fixed | New since the first scan: Django 5.2.17 has 8+ published CVEs. Now `Django==5.2.20`; `pip-audit` reports none. |
| F-1 | Fixed | Both apps send CSP (`frame-ancestors`, `object-src`, `base-uri`, `form-action`), `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` and HSTS. Script sources are **not** restricted yet (needs nonces). HSTS is 300 s, matching the API; raise both to a year once the domain is settled. |
| F-2 | Fixed | `/dev/*` is 404 in production builds. |

### Staging retest (2026-12-14, after PR #8 merged as `704bb5b`)

| Check | Result |
|---|---|
| API release | `704bb5b` (new) |
| Platform app: headers, `/dev/*` 404, `/_next/image` 404 | **Pass** |
| Tenant app: same checks (sgss and qa2) | **Pass** at 08:44 UTC, once redeployed. At 08:09, 15 minutes after the merge, it was still serving the old build `0ba50d1`. |
| Browser (headless Chromium, qa2): parent and teacher sign-in plus 9 pages | **Pass**: no console errors or failed requests. Another site framing `/login` is blocked by the CSP. |
| 20000x20000 PNG upload; SVG uploads | **Pass** (400 with a clear message) |
| HTML injection into the slips PDF | **Pass** (literal text) |
| Report card, transcript preview, receipt, timetable, slips (`qa/security/pdf_live_checks.py`) | **Pass** (all WeasyPrint 70.0) |
| Authz matrix, 2,314 requests | **Pass** (same 14 intended refusals as before, no server errors) |
| Object-level checks | 25 of 26. The other one is the script's own setup: qa2 results are now published, which locks score entry. |

**Deploy gap:** the smoke test only checks that the frontends answer 200, so an old container passes. `/api/health` in the frontends should report the release, and the workflow should wait for it as it does for the API.

### Verified secure (live)

- **PDF injection:** a student named `<img src="file:///etc/passwd"><b>INJ</b><link href="http://169.254.169.254/…">` prints as literal text on the parent-slips PDF; nothing fetched or embedded. Templates autoescape, no `|safe`, and image `src` values are server-built data URIs.
- **Uploads:** SVG (honest or lying `image/png`) → 400; everything is re-encoded to PNG or JPEG by Pillow.
- **Paystack webhook:** no, empty or wrong `X-Paystack-Signature` → 401; GET → 405; 2 MB junk → 401. HMAC-SHA512, constant-time, fails closed without a secret. A valid event only triggers a server-side re-verify with Paystack, so its amount and currency can't be forged. *From code only, since checkout is blocked on staging (409, no settlement account):* that re-verify step, and initialize, which takes the amount from the invoice balance (a partial amount must be ≤ balance; currency and subaccount can't be overridden).
- **JWT:** forged `role`, `alg:none`, stripped signature, re-encoded `exp`, and HS256 signed with `''`/`secret`/`changeme`/both repo `SECRET_KEY`s → all 401. Refresh rotation with blacklist: an old rotated refresh → 401; refresh after logout → 401. The refresh cookie is `HttpOnly; Secure; SameSite=Strict`, host-only on the API, path `/api/auth/`. An sgss refresh cookie sent with the qa2 slug → 401.
- **2FA:** a pre-2FA token can't re-enroll an account with a confirmed device; a TOTP code can't be replayed in the same window.
- **Login lockout** (`qa/security/login_lockout.py`, 2026-12-14): 10 wrong passwords in 125 s, then the correct password → 429. An earlier run let the correct password in, but the machine had slept mid-run, so the 15-minute window had probably expired; disregard it.
- **Account enumeration:** login gives the same 401 body for real and unknown emails with no visible timing gap (10 vs 4 samples, so a small difference isn't ruled out); password reset gives the same 200. Failures are counted for any email, so lockout doesn't reveal accounts either.
- **Throttles:** anon limit enforced (30/min on transcript verify); spoofed `X-Forwarded-For` (1 and 3 hops), `X-Real-IP`, `True-Client-IP` and `Forwarded` don't escape it (retested 2026-12-14 with a throttled control before and after each spoofed request); a spoofed `CF-Connecting-IP` is blocked by Cloudflare (403).
- **CSV exports:** `=HYPERLINK(…)` and `+cmd|calc` in names come out prefixed with `'` (student and invoice exports).
- **Stored XSS:** no `dangerouslySetInnerHTML` in tenant or platform; email templates autoescape.
- **Exposure:** no `.env`, `.git`, API schema, docs or source maps; the Django admin isn't at `/admin/` on the API.

### Not yet tested

- **Live Paystack checkout** (verify-another-parent's-reference, double-verify, partial payments): neither sgss nor qa2 has an approved settlement account. Needs a test subaccount approved on the platform.

## 2. E2E (Playwright), by priority

**P0: money and access**
1. Login per role → role home; wrong password; lockout after 10 failures in 15 min.
2. 2FA: admin and bursar are forced through enroll/verify; a pre-2FA token is rejected on normal endpoints; teacher and parent are not prompted.
3. Password reset (email link) → old refresh tokens revoked.
4. Parent signup → confirmation email → confirm → redeem linking code → student appears; `?codes=` prefill.
5. Fees: fee structure → generate invoices → parent sees invoice → Paystack test checkout → verify → receipt PDF → staff sees payment; manual payment with idempotency key; overpayment → credit/refund; reversal request → admin approve.
6. Results: components/scheme → teacher enters scores → recompute → remarks → publish → parent sees result and report-card PDF → unpublish lock behaviour.

**P1: core operations**
7. Onboarding `/admin/setup` checklist end to end, including class preset, skip, finish and reopen.
8. Staff invite (single and CSV import) → accept → role lands correctly; resend; reset-2FA.
9. Student CRUD, CSV import, export, regenerate linking code, guardian links, enrollment, rollover.
10. Attendance: teacher bulk register → admin overview → parent daily view and term summary.
11. Timetable: bell schedules, cells, copy, teacher view, PDF.
12. Transcripts: request → issue/decline → PDF → public verify `/verify/[code]` → revoke → verify shows revoked.
13. Announcements → parent `my-announcements`; parent invites (email, printed slips PDF).
14. Platform: tenant list and detail, admin invite, change address, payment-account approve/reject/release, webhook log.

**P2: hygiene**
15. Pagination and URL list state on every table (50 rows, filters survive reload).
16. Empty states, 403 page, session expiry → refresh → logout clears cookies.

### Results (2026-12-14, staging release `704bb5b`, `qa/e2e`, 141 tests)

**137 passed, 3 failed, 1 not run** (it sat behind a failure; it passed later). The failures are two bugs, both fixed locally and **not deployed**. With the fixed school-app build served locally against the staging API, the 21 affected tests pass, including all 3 failures and the one not run.

| # | Severity | Finding | Status |
|---|---|---|---|
| E-1 | **High** | **A bursar can't find a student on Manual payment.** The search called the admin-only `/api/academics/students/` (403) and showed no matches. Only the "Record" link on an invoice worked. | Fixed: the field uses `/api/finance/students/` there. Live on staging (`8c42879`). |
| E-2 | Low | `/admin/timetable` scrolls sideways on phones (338 px too wide at 360 px). | Fixed; live on staging (`8c42879`). |
| E-3 | Medium | **Login, 2FA, signup and password reset share 5 requests a minute per IP.** A school on one connection, or parents behind a mobile carrier's shared IP, can block each other. From the code (`AuthEndpointThrottle`), not load tested. | Fixed, live on staging (`6a47dc3`): 60/min per IP, plus per-account, per-inbox and per-user limits. Each limit was checked live with `qa/security/limit_checks.py`. |
| E-4 | Low | Searching a student by full name ("Ada Okafor") matches nothing: each name field is compared with the whole text. From the code. | Fixed in all API searches and browser-side filters; live on staging (`8c42879`). |
| E-5 | Nit | The login error isn't announced to screen readers (no `role="alert"`), and "No active account found with the given credentials" is jargon. | Fixed: "Incorrect email or password.", announced, in both apps; live on staging (`8c42879`). |
| E-6 | Medium | **Stored PDFs could delete each other.** The PDF task and the receipt email both stored a new receipt as `v1.pdf`; the loser of the race deleted the shared file. Seen once (PostHog, 2026-12-14 10:26:46, payment `bdbbbc87…`, made by the E2E run). The download still worked through a live render. Transcripts and report cards had the same naming. | Fixed: each write has its own file name, and a missing file is written back on the next download. Live on staging (`8c42879`). |

Covered: items 1, 5 (cash only), 6, 10, 12, 14 (read-only) and parts of 2, 3, 4, 8, 9, 11, 13, 16, plus 26 screens at 360 px.
**Not covered:** Paystack checkout (no settlement account), the links inside emails (reset, invite and parent signup; only bad links were tried), CSV imports, rollover, onboarding steps, timetable editing, discounts, refunds, platform actions, and lists longer than one page.

### Rerun after PR #9 (2026-12-14, API on `8c42879`)

**137 passed, 4 failed. Both frontends were still on the old build `704bb5b`** 35 minutes after the merge (checked until 10:49 UTC). The 4 failures are the checks that need the new frontends: bursar student search (2), the login error's `role="alert"`, and the timetable on phones. With a local build of the new school app against the staging API, both search checks and the timetable pass; the login check was not run that way.

Live on the new API: full-name search, the new login message, and stored receipts (E-6): 6 payments downloaded immediately and 3 more times over about 6 s each, every reply the same PDF. All reversed; balance unchanged.

### Final rerun (2026-12-14, 11:30 to 11:40 UTC, all apps on `8c42879`)

**141 passed, 0 failed.** The frontends had to be redeployed by hand in Dokploy. The platform login error was also checked in a browser: "Incorrect email or password.", with `role="alert"`.

## 3. Performance (k6)

- **Smoke:** 1 VU per key endpoint → baseline p50/p95 (latency from Nigeria matters: measure from here *and* note the Cloudflare region).
- **Load:** a realistic school morning (teachers taking attendance at 08:00, parents opening results on publish day, bursar invoice generation).
- **Spike:** results-publish day, with N parents hitting `results/student` and `report-cards` at once.
- **Heavy jobs:** invoice generate for 1k+ students, report-card regenerate, CSV import of 2k students, broadsheet for a full level, exports. Watch the Celery `pdf` queue depth and the VPS CPU/RAM.
- **Soak:** 30–60 min at moderate load → memory growth and DB connections.
- **Precondition:** seed volume (`seed_list_volume --schema sgss` or equivalent) and decide on throttles: either many test users (the per-user limit is 600/min) or raise `USER_THROTTLE_RATE`/`ANON_THROTTLE_RATE` on staging for the run. Scripted traffic from one IP behind Cloudflare also exercises `NUM_PROXIES` handling.

### Results (2026-12-14, API `8c42879`, qa2 with 2,003 students)

Measured from here through Cloudflare London; about 130 to 145 ms of every time below is network. Scripts and raw numbers: `qa/perf/`. No server errors in k6 or PostHog during the runs.

| Test | Result |
|---|---|
| One user, 2,000 students | Most reads 155 to 280 ms (median). Slowest: fees owed 1.3 s (worst 9.9 s), admin to-dos 0.5 s, broadsheet 0.4 s |
| Parents opening results | Up to 40 requests/s: medians 156 to 182 ms (report cards about 420 ms). One 30/s run had p95 of 1.5 to 2.3 s. At 50/s the API falls behind (p95 about 2 s) |
| Register rush, 40 classes in 2 min plus 4 office requests/s | Works. Saving a 50-student register: 1.2 s median, 2.0 s worst |
| CSV import, 2,000 students | 14.9 s |
| Invoices, all classes (1,750) | 14.1 s |
| Exports, 2,000 rows | 1.3 to 1.7 s |
| Publish a class of 50 | 0.8 s; its 50 report cards were generated about 21 s later |

| # | Severity | Finding | Status |
|---|---|---|---|
| P-1 | **High** | **Recomputing one class (50 students, 10 subjects) takes 18 to 20 s inside the web request.** `recompute_class_term_summaries` runs at least 5 queries per student per subject. Two at once occupy both staging workers: every other request then waited up to 18 s. Three at once: the third took 35 s; gunicorn kills a request at 60 s. | Fixed, live on staging (`e9bad0d`): about 0.65 s. The old code also recomputed each subject once per component. |
| P-2 | Medium | Saving one subject's marks for 50 students (150 scores) takes 3.4 to 5.3 s: each score is looked up, validated and saved on its own. Same worker-blocking effect when several teachers save together (not load tested). | Fixed, live on staging (`e9bad0d`): 0.8 to 1.1 s; 10 saves at once, slowest 2.3 s. |
| P-3 | Medium | E-3 confirmed: 8 sign-in attempts by 8 different accounts from one IP gave five 401s, then 429 for the rest. A staff room on one connection gets 5 sign-ins a minute, and a 2FA sign-in uses two. | Fixed, live on staging (`6a47dc3`): 60/min per IP, plus per-account, per-inbox and per-user limits. Each limit was checked live with `qa/security/limit_checks.py`. |
| P-4 | Low | CSV import and bulk invoicing (about 15 s each) also run in the web request and hold a worker. Rare, admin only. | Open |
| P-5 | Low | Fees owed builds every row in Python: 1.3 s median at 2,000 invoices. | Open |

**Retest after PR #10 (`e9bad0d`, 2026-12-14).** Recomputing 3 classes whose results came from the old code gave the same totals, averages and positions for all 45 students compared. With 5 requests/s of normal traffic and repeated simultaneous recomputes, the slowest other request took 2.1 s (2 at once) and 0.8 s (3 at once); before, 17.8 s and 17.2 s. E2E: 140 of 141 passed; the enrolment test assumed the new student would be on page 1 of the list, was changed to search, and then passed. No exceptions in PostHog.

Not run: soak (30 to 60 min), the Next.js apps under load, server CPU/RAM/queue depth (no access from here), saving marks by many teachers at once. Staging was planned with 2 API workers and production with 5, so these ceilings are staging's.

Left on qa2: 2,000 `PERF-` students in classes Perf 1 to 8, 10 "Perf Subject" subjects, 8 fees, 2,000 invoices, marks for Perf 1. Perf 1 A and B are published.

## 4. Security (live, against the 2026-11-11 audit and beyond)

**Tenant isolation (highest value)**
- A token from tenant A plus `X-Tenant-Slug: B` → 401 (M-12). Repeat on every router, including exports, PDFs, R2 document links and the activity feed.
- Needs a **second tenant** (provision `qa2` on staging).
- Object IDs from tenant A used inside tenant B (invoices, payments, students, transcripts).

**Authorization matrix (IDOR / BFLA)**
- Every route × {anon, parent, teacher, bursar, admin, platform admin}: expected vs actual status. Automated from the route dump.
- Parent → an unlinked student's results, attendance, invoices and receipts (`HasLinkedStudentAccess`, L-8).
- Teacher → scores, attendance and remarks for a class or subject they are **not** assigned to.
- Bursar → admin-only finance actions (approve adjustment, reverse payment, cancel invoice, payment account).

**Auth and session**
- JWT: `alg:none`, a tampered `tenant_schema` claim, expired tokens, refresh reuse after logout and password change, cookie flags on the refresh cookie.
- 2FA: replay of a TOTP code, brute force on `2fa/verify`, whether a pre-2FA token can reach `reenroll`.
- Throttle bypass via spoofed `X-Forwarded-For` / `CF-Connecting-IP` (H-2, `NUM_PROXIES`).
- Account enumeration: login, signup, password reset and invite accept respond identically.

**Payments**
- Webhook with no signature or a bad one → rejected; replayed valid event → idempotent; amount, currency or subaccount tampering on initialize/verify (M-4).
- Verify a reference that belongs to another parent or tenant.

**Input and files**
- CSV import: formula injection (`=HYPERLINK…`) in exports, oversized files, malformed encodings.
- Logo and signature upload: SVG/HTML polyglots, oversized images, content-type spoofing.
- PDF generation (WeasyPrint): HTML/CSS injection through student names, remarks and the school profile → SSRF / local file read via `url()` or `<img src=file://>`.
- Stored XSS in announcements, remarks and names rendered in both frontends.

**Platform and infrastructure**
- Security headers (F-1), dev pages (F-2), Django admin path and OTP, exposed `.env`/source maps, `pip-audit` and `npm audit`, TLS config.

## 5. Tooling

- Tests live in a new `qa/` folder at the repo root: `qa/e2e` (Playwright), `qa/perf` (k6), `qa/security` (authz-matrix runner + notes).
- Credentials go in `qa/.env.staging`, which git ignores. Never commit it.
- Route dumper: `DJANGO_SETTINGS_MODULE=config.settings.local .venv/bin/python` + a walk of `get_resolver()`, which emits path, view and permission classes. It feeds the authz matrix.

## 6. Needed from the owner

- Credentials for: platform admin; sgss admin, bursar, teacher (with assigned classes) and parent (with a linked student). A **second parent with no links** is useful for IDOR tests.
- A second test tenant (`qa2`) for cross-tenant tests.
- TOTP codes on request, until 2FA is relaxed on staging.
- A mailbox the QA email flows can deliver to.
- Approval to raise throttles on staging during load runs (or the decision to keep them and test with them).
