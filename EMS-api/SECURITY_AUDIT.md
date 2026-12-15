# Kowe EMS API — Security Audit

**Date:** 2026-11-11
**Scope:** `EMS-api/` at commit `c3a43f9` — every app's URLs, views, serializers, permissions, services, the tenant middleware, settings, and the Paystack integration.
**Method:** Manual code review, plus proof-of-concept tests for the five findings marked **PoC-confirmed** (run against the project's own SQLite test harness; the PoC file was kept outside the repo).

**Not covered:** the frontend apps, live Paystack behaviour (all gateway calls were read or mocked, never exercised), the deployed CapRover/Traefik configuration, and a dependency CVE scan (`pip-audit` was not run).

No code was changed during the audit itself.

> **Status (2026-11-30): all findings fixed** on branch `security/audit-fixes`. See [Resolution](#resolution) at the end for what changed per finding and what still needs work outside the API.

---

## Summary

| ID | Severity | Area | Finding |
|----|----------|------|---------|
| [C-1](#c-1) | Critical | Auth | Account pre-hijacking: unverified parent signup + password-less invite accept gives an attacker a staff role |
| [C-2](#c-2) | Critical | Finance | A bursar (or admin) alone can set the school's settlement bank account, once, with no second check |
| [H-1](#h-1) | High | Auth | 2FA for admin/bursar is off by default; platform admins have no 2FA at all |
| [H-2](#h-2) | High | Auth | Login throttle is bypassed with a spoofed `X-Forwarded-For` header |
| [H-3](#h-3) | High | Auth | Parent signup is an unthrottled password-guessing oracle and reveals which emails have accounts |
| [H-4](#h-4) | High | Auth | A pre-2FA token (password only) can read student results, report cards and attendance |
| [H-5](#h-5) | High | Finance | Two open checkouts on one invoice both apply; overpayments are silently absorbed |
| [M-1](#m-1) | Medium | Auth | Invite token is returned to the inviting admin in `accept_url` |
| [M-2](#m-2) | Medium | Auth | No password reset or change endpoint; tokens survive a password change |
| [M-3](#m-3) | Medium | Finance | Webhook writes up to 16 KB to the database for every unsigned request |
| [M-4](#m-4) | Medium | Finance | Verify does not check currency or subaccount; non-final gateway states are marked failed |
| [M-5](#m-5) | Medium | Finance | Webhook returns 500/400 for references it will never be able to apply, so Paystack retries for days |
| [M-6](#m-6) | Medium | Finance | Parents see staff emails, user IDs and internal bursar notes on their invoices |
| [M-7](#m-7) | Medium | Finance | Manual payments have no reversal, no idempotency key and no dedicated audit log |
| [M-8](#m-8) | Medium | Authz | Linking-code redemption has no rate limit and codes never expire |
| [M-9](#m-9) | Medium | Authz | Scores and recomputed ranks can change after results are published |
| [M-10](#m-10) | Medium | Platform | No pagination or request throttling on any list or write endpoint |
| [M-11](#m-11) | Medium | Platform | Django admin is on the public API host with password-only login |
| [M-12](#m-12) | Medium | Tenancy | A stale refresh cookie overrides `X-Tenant-Slug` on login |
| [L-1 … L-10](#low-severity-and-hardening) | Low | Various | Hardening items |

**What held up:** tenant isolation (schema from a signed JWT claim, membership re-checked per request in that schema), role gating on every finance endpoint, webhook HMAC order of operations (raw bytes, constant-time compare, fail closed, before any parse), webhook/verify idempotency under concurrent delivery, amount matching in integer kobo, masked account numbers, refresh-token rotation with blacklist, CSRF on the cookie endpoints, and parent access being limited to linked students everywhere I checked.

---

## Critical

### C-1
**Account pre-hijacking through unverified signup and password-less invite accept** — PoC-confirmed

- `memberships/serializers.py:239` (`ParentSignupSerializer`) creates a shared `User` for any email with no proof the caller owns it.
- `memberships/serializers.py:117` (`StaffInviteAcceptSerializer`) attaches the staff membership to an existing `User` with the token alone. The password field is ignored when the user already exists.

**Attack:**
1. The attacker posts to `/api/memberships/parents/signup/` at any school with `victim@school.ng` and a password of their choosing. Tenant slugs are public.
2. Later, any school invites `victim@school.ng` as admin, bursar or teacher. The victim clicks the emailed link and the invite is accepted.
3. The attacker logs in at that school with the victim's email and the password from step 1, and holds the staff role.

The PoC ended with `login 200, role: bursar` for the attacker. The victim cannot recover, because there is no password reset ([M-2](#m-2)). If 2FA is enabled and the victim has not enrolled yet, the attacker enrolls their own authenticator first.

A rogue admin at one school can do the same through [M-1](#m-1): invite the victim's email, take the token from `accept_url`, and accept it with their own password.

**Fix:**
- Verify email ownership before a `User` becomes usable (emailed confirmation link or code on signup).
- On invite accept for an existing user, require that user to be authenticated (or to supply their current password), and never attach a staff membership to an unverified account.
- Add password reset so a hijacked or orphaned account can be recovered.

### C-2
**Settlement bank account can be set by one bursar with no second check**

- `finance/views.py:90` — `SchoolPaymentAccountView` allows `IsAdminOrBursar`.
- `finance/services.py:87` — `onboard_school_payment_account` stores the account as `is_verified=True, is_active=True` immediately.

Whoever posts first decides where every online fee payment for the school settles. Paystack's `/bank/resolve` only proves the account exists. `account_name` is an optional value the caller supplies, so it is not a check against the school's name. A bursar, or anyone holding a bursar or admin password while 2FA is off ([H-1](#h-1)), can register a personal account, and the "one account per gateway" constraint then blocks the school from correcting it.

**Fix:**
- Restrict onboarding to the school admin and require a fresh TOTP code on that request regardless of `REQUIRE_ADMIN_2FA`.
- Create the account as unverified/inactive and have a platform admin approve it after comparing the resolved account name to the school.
- Email every school admin when a settlement account is submitted or activated.

Smaller issue in the same function: the "already exists" check and the insert are not atomic. Two concurrent posts each create a Paystack subaccount; the second insert then fails on the unique constraint with a 500, leaving an orphaned subaccount.

---

## High

### H-1
**2FA is off by default; platform admins have none**

- `config/settings/base.py:286` — `REQUIRE_ADMIN_2FA` defaults to `False`, and `.env.example` does not mention it. `CLAUDE.md` lists mandatory TOTP for admin and bursar as a locked decision.
- `accounts/serializers.py` — the platform-admin login branch returns `requires_2fa: False` unconditionally. That role reads cross-tenant revenue and webhook payloads.

With the default, one phished admin or bursar password is enough to record fake manual payments, set the settlement account ([C-2](#c-2)) and edit grades.

**Fix:** default to `True` in `production.py` (fail startup if it is off), and put platform admins through the same TOTP flow.

### H-2
**Login throttle bypass with `X-Forwarded-For`** — PoC-confirmed

`accounts/throttles.py:21` keys on DRF's `get_ident`. `NUM_PROXIES` is not set, so DRF uses the whole `X-Forwarded-For` string as the identity. A client that sends a different fake first hop on each request gets a new bucket every time. PoC: 12 bad logins with rotating XFF values returned twelve 401s; the same 12 without the header hit 429 after five.

Two further weaknesses in the same control:
- No `CACHES` setting, so counters live in per-process memory. With two gunicorn workers the real limit is about 10/min, and it resets on restart.
- There is no per-account lockout, so a distributed guess against one email is never slowed.

**Fix:** set `REST_FRAMEWORK['NUM_PROXIES']` to the real proxy depth, point `CACHES` at the Redis instance already deployed, and add a per-email failure counter alongside the per-IP one.

### H-3
**Parent signup is an unthrottled password oracle and account enumerator** — PoC-confirmed

`memberships/serializers.py:278` calls `existing.check_password(password)` on a public endpoint that has no throttle class. Thirty consecutive guesses returned thirty 400s and no 429. The response also separates three cases: unknown email (201), existing account with wrong password ("Incorrect password for an existing account"), and existing member ("already has a membership at this school").

This sidesteps the login throttle entirely, for any user on the platform including admins and platform operators.

**Fix:** apply `AuthEndpointThrottle` (after fixing [H-2](#h-2)) to signup and invite-accept, and replace the existing-user branch with "log in first, then join this school" so the endpoint never tests a password.

### H-4
**Pre-2FA token reads student data** — PoC-confirmed (with `REQUIRE_ADMIN_2FA=True`)

The pre-2FA token is an ordinary access token with an extra claim (`accounts/two_factor.py:90`). Only `_HasMembershipRole` rejects it. Three views use `IsAuthenticated` and check the role by hand, so they accept it:

- `assessment/views.py:443` — `StudentTermResultsView`
- `assessment/views.py:584` — `ReportCardPDFView`
- `attendance/views.py:158` — `StudentTermAttendanceSummaryView`

PoC: an admin's password-only token got 200 on results and attendance for an arbitrary student, while `/api/academics/students/` correctly returned 403.

**Fix:** reject `ems_purpose=pre_2fa` tokens in a custom authentication class for everything except the two enroll endpoints, so no view can forget. Then move these three views onto `IsSchoolMember`-style permission classes. They also return 400 for permission failures where 403 is correct.

### H-5
**Double checkout applies twice; overpayments are not tracked** — PoC-confirmed

`finance/services.py:531` (`_supersede_pending_online_payments`) marks an earlier pending payment `failed` when the parent starts a new checkout, but the earlier Paystack page stays payable. `verify_and_apply_payment` (`:640`) then accepts a `failed` row and flips it to `success`. PoC: two checkouts on a ₦1,000 invoice, both paid, left the invoice with ₦2,000 in successful payments, status `paid`, and no record of the extra ₦1,000.

The same result happens when a bursar records cash while an online checkout is open, or when a combined checkout and a single checkout overlap. `invoice_outstanding` floors at zero, so the excess disappears from every total the school sees while the platform still logs commission on it.

Crediting the late payment is right, since the money did move. The gap is that nothing flags it.

**Fix:** when applying a payment, compare the new successful total to `total_amount`. Record the excess as an explicit overpayment/credit row, surface it on the bursar dashboard, and notify the school. Consider calling Paystack to refund automatically when the invoice was already fully paid.

---

## Medium

### M-1
**Invite token returned to the admin.** `memberships/views.py:153` adds `accept_url` (which contains the token) to the create response, with a comment calling it harmless in production. `StaffInviteSerializer` deliberately omits the token, so this undoes that. It lets an admin accept an invite as someone else and feeds [C-1](#c-1). Return it only when `DEBUG` is on.

### M-2
**No password reset or change.** `accounts/urls.py` has neither. Locked-out users need a superuser, and a compromised password cannot be rotated by its owner. When this is added, also invalidate outstanding refresh tokens on password change; at the moment they stay valid for seven days.

### M-3
**Webhook log flooding.** `finance/webhooks.py:131` stores up to 16 KB of the body for every request that fails the HMAC, on an unauthenticated, unthrottled URL. An attacker can grow `WebhookLog` without limit. Store a short hash and length for unsigned requests, rate-limit the path at Traefik, and consider allow-listing Paystack's published webhook IPs.

### M-4
**Verify trusts status and amount only.** `verify_and_apply_payment` does not check `data.currency == 'NGN'` or that the transaction's subaccount equals the school's `subaccount_code`. Combined-checkout child payments carry references that were never sent to Paystack and are visible to parents ([M-6](#m-6)), so a transaction created elsewhere under the platform key with a matching reference and amount would be accepted even though it settled to a different account. Add both checks.

Also, any gateway status other than `success` (`abandoned`, `ongoing`, `pending`) marks the payment `failed`. A parent who returns before a bank transfer completes sees a failure that later turns into success. Leave non-final states as `pending`.

### M-5
**Webhook answers that cause endless retries.** An unknown reference raises `Payment.DoesNotExist`, which the generic handler turns into a 500. A `charge.success` with no known subaccount returns 400, and an amount mismatch returns 500. Paystack retries all of these for up to 72 hours, and none can ever succeed. Log them and return 200.

### M-6
**Parent-facing invoice leaks staff data.** `InvoiceNestedPaymentSerializer` (`finance/serializers.py:355`) is used by `/api/finance/my-invoices/` and exposes `initiated_by`, `initiated_by_email`, `recorded_by`, `recorded_by_email` and `notes`. A parent sees the bursar's email and user ID, internal notes, and the other parent's email. Use a reduced serializer for parents.

### M-7
**Manual payment controls.** `record_manual_payment` is final: there is no void or reversal, so a mistake can only be fixed in the database. There is no idempotency key, so a double-click records two receipts (capped by the outstanding balance). Grades and attendance have audit-log tables; money does not. In Django admin, `Payment.status` and `paid_at` are editable and bypass `recompute_invoice_payment_status`.

### M-8
**Linking codes.** `academics/views.py:381` has no throttle, codes never expire, and anyone can self-register as a parent to reach the endpoint. The code space is 32⁸ (about 10¹²), so a single guess is unlikely to hit, but a sustained unthrottled run against a school with a few thousand unused codes becomes plausible over days, and a hit exposes a child's name, results, attendance and invoices. Add a per-user and per-IP attempt limit, and an expiry.

### M-9
**Published results are not frozen.** After `publish`, an assigned teacher can still change scores and trigger a recompute, and parents see the new numbers and positions with no notice. Score changes are audit-logged, but nothing blocks or flags a post-publication edit, and there is no unpublish step. Require an admin action to reopen a published class.

### M-10
**No pagination, no general throttling.** No `DEFAULT_PAGINATION_CLASS`, and the hand-written list views return every row. Only login, refresh and 2FA-verify are throttled. `payments/initialize/` makes a Paystack API call per request and combined checkouts accept an unbounded invoice list; bulk score/attendance upserts accept unbounded arrays; report-card PDF rendering is CPU-heavy. Add default pagination, a default user throttle, and list-length caps.

### M-11
**Django admin exposure.** `/admin/` is served from the same public host as the API, with password-only session login and no throttle. A superuser there controls users, tenants, TOTP devices and memberships in every school. Move it to a non-guessable path or restrict it by IP at Traefik, and wrap it with `django_otp`'s `OTPAdminSite`.

### M-12
**Stale cookie picks the tenant.** `platform_admin/middleware.py:110` prefers a JWT's `tenant_schema` over `X-Tenant-Slug`, and it reads the refresh cookie when there is no bearer token. The cookie is sent to `/api/auth/login/`, so someone with a leftover session for school A who logs in on school B's subdomain is authenticated against school A (or rejected). The same applies between the platform app and a school. For `/api/auth/login/` and the public signup/accept endpoints, resolve the tenant from the header only, and return an error when a bearer token's claim and the header disagree.

---

## Low severity and hardening

- **L-1 Unhandled 500s on bad filter values.** `attendance/views.py:86` and the `subject`/`class_level`/`term`/`student` filters in `assessment/views.py` pass raw query strings to the ORM. A non-UUID or malformed date raises an uncaught `ValidationError`.
- **L-2 Production settings gaps.** No `SECURE_HSTS_SECONDS`, no `LOGGING`, no `CACHES`. `wsgi.py`, `asgi.py` and `celery.py` default to `config.settings.local` (`DEBUG=True`, CORS open, Paystack stub allowed) if `DJANGO_SETTINGS_MODULE` is ever missing; the Dockerfile sets it, but a worker started another way would not. Default these to production.
- **L-3 JWT signing key is `SECRET_KEY`.** Give SimpleJWT its own `SIGNING_KEY` so the two can be rotated separately.
- **L-4 Bank account number stored in plaintext** in `SchoolPaymentAccount.account_number`. Masked in the API, but readable in a database dump. Only the last four digits are needed after onboarding.
- **L-5 Commission ledger is an estimate.** `PlatformTransactionLog` computes commission from the stored percentage rather than Paystack's reported split, so it can drift from actual settlements.
- **L-6 Parent email written to logs** by `initialize_transaction`.
- **L-7 Membership rules.** The last-admin guard is a read-then-write with no lock, so two concurrent demotions can leave a school with no admin. A deactivated member cannot be re-invited because accept rejects any existing membership row. An admin can change a parent membership straight to a staff role, skipping the invite flow.
- **L-8 Existence oracles.** Results, report-card and attendance endpoints answer differently for "no such student" and "not permitted". UUIDs make this hard to exploit.
- **L-9 `Content-Disposition` filename** in `ReportCardPDFView` is built from the admission number and term name without sanitising quotes.
- **L-10 Committed test artefacts.** `bruno/environments/Local.bru` contains local JWTs, a TOTP secret and test passwords. They are expired local values, but the file should hold placeholders so real ones are never committed by habit. `.env.example` lists `.ems.incelgroup.com` in `ALLOWED_HOSTS`, which does not match this project.

---

## Suggested order of work

1. **C-1, H-3, M-1, M-2** together: email verification, authenticated invite accept, throttled signup, password reset. They share one flow.
2. **H-1, H-4**: turn 2FA on in production, add platform-admin 2FA, reject pre-2FA tokens centrally.
3. **C-2**: settlement-account approval and step-up TOTP.
4. **H-2, M-10**: `NUM_PROXIES`, Redis cache, default throttles and pagination.
5. **H-5, M-4, M-5, M-7**: overpayment tracking, verify checks, webhook responses, payment reversal and audit log.
6. Remaining medium and low items.

---

## Resolution

Fixed on branch `security/audit-fixes` (2026-11-30). Regression tests for each finding live in `platform_admin/test_security_audit.py`; the full suite is 345 passing.

| ID | Fix |
|----|-----|
| C-1 | Parent signup only emails a signed, school-bound confirmation link; the account is created at `parents/signup/confirm/`. Invite accept for an existing account requires its current password. The audit PoC is now a test that fails to log in as the attacker. |
| C-2 | Onboarding is school-admin only with a fresh TOTP code. The account is stored inactive until a platform admin approves it (API or `manage.py approve_payment_account`); the webhook map is written on approval. School admins are emailed on submit, approve and reject. The tenant row is locked during onboarding so two submits cannot both create subaccounts. Since 2026-12-14 a replacement goes through the same approval while the old account stays active. |
| H-1 | `production.py` forces `REQUIRE_ADMIN_2FA=True`. Platform admins use the same pre-2FA flow and `IsPlatformAdmin` checks a confirmed device. |
| H-2 | Throttles read the client IP from `X-Forwarded-For` only through `NUM_PROXIES` trusted hops (DRF's default trusted the whole header even with `NUM_PROXIES` unset). Production uses Redis for counters. Per-email lockout after `LOGIN_MAX_FAILURES` (10 in 15 min). |
| H-3 | Signup never checks a password and returns the same 202 for every email; signup, confirm and invite accept use the auth throttle. |
| H-4 | `EMSJWTAuthentication` rejects pre-2FA tokens unless the view sets `allow_pre_2fa_token`. Results, report cards and attendance summary use a role permission class. |
| H-5 | Any amount above the invoice total is recorded on `Payment.overpayment_amount`, written to `FinanceAuditLog`, emailed to admins and bursars, and shown as `overpaid_amount` / `overpaid_total`. Automatic refunds are not implemented. |
| M-1 | `accept_url` only when `DEBUG`. |
| M-2 | `/api/auth/password/reset/`, `…/reset/confirm/`, `/api/auth/password/change/`; each revokes all refresh tokens. |
| M-3 | Unsigned webhook bodies are stored as a hash and length only, at most 60 log rows a minute. |
| M-4 | Verify checks currency is NGN and the subaccount matches the one stored at initialize. `abandoned` / `ongoing` / `pending` leave the payment pending. |
| M-5 | Unknown reference, unknown subaccount, missing reference and mismatches are logged and answered 200; Paystack outages answer 502. |
| M-6 | Parents get `ParentPaymentSerializer` (no staff IDs, emails or notes). |
| M-7 | `idempotency_key` on manual payments, admin-only reversal (`status=reversed`), `FinanceAuditLog` with a read API, money rows read-only in Django admin. |
| M-8 | Linking codes expire (`LINKING_CODE_EXPIRY_DAYS`, 30) and redeem is throttled per parent and per IP (10/hour). |
| M-9 | Published results block score writes, recompute and teacher remarks until an admin calls `results/unpublish/`. |
| M-10 | Default pagination (200, max 1000), default anon/user throttles, per-user throttles on payment initialize and report-card PDFs, combined checkout capped at 20 invoices, bulk score/attendance capped at 500 entries. |
| M-11 | Admin path set by `DJANGO_ADMIN_PATH`; production wraps it in `OTPAdminSite`. |
| M-12 | Login, signup and invite accept resolve the school from the header only; a token for a different school than the header is 401. |
| L-1 | Malformed UUID / date filters return an empty list instead of 500. |
| L-2 | HSTS, `LOGGING`, and `wsgi` / `asgi` / `celery` default to production settings. |
| L-3 | `JWT_SIGNING_KEY`, required in production. |
| L-4 | Only `account_number_last4` is stored. |
| L-5 | Commission uses Paystack's `fees_split` when present; `PlatformTransactionLog.is_estimated` marks fallback rows. |
| L-6 | Parent email removed from the initialize log line. |
| L-7 | Last-admin check locks admin rows; deactivated members can be re-invited; parent ↔ staff role edits are refused. |
| L-8 | Parents get the same 400 "Student not found." for unlinked and nonexistent students. |
| L-9 | Report-card filename restricted to `[A-Za-z0-9._-]`. |
| L-10 | `bruno/environments/Local.bru` scrubbed of tokens and the TOTP secret; `.env.example` cleaned up and documents the new settings. |

### Still open outside the API

- **Infrastructure:** rate-limit `/api/webhooks/paystack/` and the admin path at Traefik, optionally allow-list Paystack's webhook IPs, set `NUM_PROXIES` to the real proxy depth (add one if Cloudflare proxies), and set `JWT_SIGNING_KEY`, `CACHE_URL` and `DJANGO_ADMIN_PATH` before deploying.
- **Frontend:** the tenant app has the new two-step parent signup, the confirm page, and the TOTP / pending state on the payment-account panel. It does not yet have password reset / change screens, a reversal button, the audit-log view, or an unpublish button. The platform app has no settlement-approval screen yet (use the API or the management command). List screens read only the first page (200 rows) and should follow `next`.
- **Refunds** for overpayments are manual.
- **Dependency scan** (`pip-audit`) was not part of this work.
