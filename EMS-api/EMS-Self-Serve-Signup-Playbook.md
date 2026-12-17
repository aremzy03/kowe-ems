# Kowe Self-Serve School Signup — Coding Agent Prompt Playbook

**Purpose:** Let a school owner create their own school from the marketing site. They click **Get started** on kowe.app, confirm their email with a 6-digit code, name the school and pick its address, and arrive on `{slug}.kowe.app` signed in as its admin. From there they set up 2FA and land on the setup checklist (`/admin/setup`, built in the Onboarding playbook). Today only a platform admin can create a school (`POST /api/platform/tenants/`). That path stays as it is.

**Out of scope (later):** billing or plans, deleting abandoned schools automatically, letting one owner manage several schools from one screen, Terms and Privacy pages (the checkbox links to them; see D12).

**Written against the code as of 2026-12-16** (branch `development`, after the marketing role tour and the phone waitlist work). Every "existing" reference below was checked against the code; re-check if the code has moved on.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Provisioning | `platform_admin/services.py` → `provision_tenant(school_name, slug, admin_email, invited_by)` | `tenant.save()` creates the schema and runs **every tenant migration inline** (several seconds), then the primary `Domain` `{slug}.{TENANT_ROOT_DOMAIN}`, then an emailed admin `StaffInvite` (`_send_admin_invite`). On failure it drops the partial tenant. Writes `PlatformAuditLog.Action.PROVISIONED` and the PostHog `school_provisioned` event. |
| Address rules | `normalize_slug`, `_validate_slug_format`, `validate_new_slug`, `RESERVED_SLUGS` (same file) | 3–40 chars, lowercase letters/digits/hyphens, starts with a letter. Schema name = slug with `-` → `_`. Reuse these; don't copy the regex. |
| Tenant model | `platform_admin/models.py` → `Tenant(schema_name, school_name, is_active, created_at)`, `Domain` | Public schema. |
| Tenant routing | `platform_admin/middleware.py` | `_PUBLIC_PATH_PREFIXES` (`/api/platform/`, `/api/auth/`, `/api/webhooks/`) run on the public schema with no tenant signal. `_HEADER_ONLY_PATH_PREFIXES` pick the school from `X-Tenant-Slug` only (audit M-12). New paths must be added to the right list. |
| Sign-in after signup | `accounts/session.py` → `signup_session(request, user)`, `attach_refresh_cookie(response, refresh)` | Returns the login-shaped body. Admins get `requires_2fa` + `pre_auth_token` (+ `enrollment_required`), never an access token. **Rule in its docstring: only call it when the request itself checked a password.** |
| Tenant app session start | `apps/tenant` → `startSignupSession(session, setSession)` (used by `app/(auth)/accept-invite/page.tsx`) | Routes to 2FA enrollment for admins. Reuse it on the welcome page. |
| Setup checklist | `academics/setup.py` (`SetupView` etc.), page `/admin/setup`; first `/admin` visit of a browser session redirects there while unfinished | The new owner should end up here with no extra work. |
| Class preset | `academics/class_preset.py` → `apply_preset(groups, arms)`; groups `nursery`, `primary`, `jss`, `ss` | Idempotent. Call it inside the new school's schema at provisioning. |
| School profile | `academics.models.SchoolProfile.load()` (fields include `phone`, `email`, `address`) | Prefill `phone` and `email` from the signup. |
| Throttles | `accounts/throttles.py` → `AuthEndpointThrottle`, `AuthEmailThrottle`, `ClientIPMixin`; rates in `REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']` (`config/settings/base.py`) | Add new scopes there, env-overridable like the rest. |
| Celery | `config/settings/base.py` → `CELERY_TASK_ROUTES` (`documents.*` → `pdf`), `CELERY_BEAT_SCHEDULE`; tests use `memory://` | Provisioning runs on the `default` queue (`CELERY_TASK_DEFAULT_QUEUE`). |
| Analytics | `config/analytics.py` → `capture`, `capture_on_commit`, `capture_actor_on_commit`, `group_identify_school`, `capture_exception` | Follow `EMS-PostHog-Playbook.md` naming. |
| Marketing site | `EMS-frontend/apps/marketing` — static export (`output: "export"`) served by Cloudflare Workers; links in `src/lib/site.ts` (`SCHOOLS_LIVE`, `TALLY_FORM_URL`, `WHATSAPP_NUMBER`, `CONTACT_EMAIL`); waitlist in `src/components/WaitlistForm.tsx` and `Waitlist()` in `src/app/page.tsx`; `next.config.ts` stops a `main` build without a Tally URL | No server code: every call goes from the browser to the API. Has `posthog-js`. |

---

## Decisions (settled in conversation; change here first, then everywhere below)

**D1 — Instant after an email check.** A school is created as soon as the owner has proved their email with a 6-digit code and chosen a password. No platform approval. Online fee collection still waits for the existing payout-account approval (`/api/platform/payment-accounts/…`), and a platform admin can deactivate a school as today.

**D2 — The form lives at `kowe.app/start`**, a page of the static marketing site that calls the API from the browser (CORS, no cookies). When the school is ready the browser goes to `{slug}.kowe.app/welcome?ticket=…` and the tenant app takes over.

**D3 — Five screens, one page.** The page keeps its place in `sessionStorage` so a refresh doesn't lose it. The stepper shows four labels (About you, Email, School, Building); screens 3 and 4 are both "School". (Corrected 2026-12-16 after the /impeccable critique: screen 3 used to hold all seven school decisions at once, with the permanent address among routine fields. It is now split so the address gets its own screen.)

| # | Screen | Fields | API |
|---|---|---|---|
| 1 | About you | first name, last name, email, phone (WhatsApp, Nigerian format), Turnstile | `POST /api/signup/start/` → 202 `{signup_id}`, emails the code |
| 2 | Check your email | 6-digit code; "Send a new code" after 60 s; "Wrong email?" goes back | `POST /api/signup/verify/` → `{signup_token, existing_account}` |
| 3 | Your school | school name; state (36 states + FCT); address (suggested from the name, checked as you type; shown large as staff and parents will see it); Continue | `GET /api/signup/address-check/?slug=` → `{slug, available, reason}` (no school is created yet) |
| 4 | Set up {school} | sections (Nursery / Primary / JSS / SS, at least one); password (new account) **or** current password (existing account); Terms checkbox; "Change the name or address" goes back to 3. If creating fails on the name, address or state, the owner is sent back to 3 with the error there | `POST /api/signup/create/` → 202 |
| 5 | Building your school | progress copy; after 30 s "Taking longer than usual (m:ss)"; after 90 s "Refreshing this page is safe" plus the contact line. Failure keeps the stamp at BUILDING with "Try again" and "Your answers and email are saved. Nothing is lost by trying again."; if the retry finds the address taken, "Start again". If the status call returns 404 (the one-hour sign-up token ran out mid-wait), the school may exist, so "This page has timed out" leads with "Sign in to {school}" (`/login?school={slug}`) and offers "Start again" second. Failed and timed-out screens move focus to their heading and always show the contact line (production builds require a contact email or WhatsApp number). Ready: focus moves to "Your school is ready", the stepper marks every step done, and the school's link shows large with **Copy link** and **Share on WhatsApp** (a short message for staff). "Open {school}" opens it (the hand-off, else its login, else `/login?school=`); it opens by itself after an 8 s countdown unless the owner copies, shares or presses "Stay on this page". The hand-off ticket lasts 2 minutes, so after 90 s Open asks the status endpoint for a fresh one. "Start again" anywhere keeps the owner's answers, never the token | `GET /api/signup/status/` (polls every 2 s) |

**D4 — Nothing is created until the email is proved.** Pending signups live in a new public-schema model, `SchoolSignup` (`platform_admin` app):

`id` (UUID), `email`, `first_name`, `last_name`, `phone` (E.164), `code_hash`, `code_expires_at` (15 min), `code_attempts` (max 5, then the code is dead and a new one must be sent), `code_sent_at`, `verified_at`, `status` (`pending` → `verified` → `provisioning` → `ready` | `failed`), `school_name`, `slug`, `sections` (JSON list), `state`, `terms_accepted_at`, `user` (FK, nullable), `tenant` (FK, nullable, `SET_NULL`), `error_message`, `handoff_hash`, `handoff_expires_at`, `handoff_used_at`, `ip_address`, `created_at`, `updated_at`.

- `start` always answers 202 with the same body whether or not the email has an account, and never creates a `User`. Starting again with the same email replaces any `pending` row for it.
- The code is 6 digits from `secrets`, stored as an HMAC-SHA256 of `{signup id}:{code}` keyed on `SECRET_KEY`, compared in constant time (`hmac.compare_digest`).
- `verify` returns a `signup_token`: `django.core.signing.dumps({'sid': id}, salt='kowe.school-signup')`, valid 1 hour. Every later call sends it in the body (status uses the `X-Signup-Token` header). `existing_account` is only revealed after the email is proved, which is fine.
- A Celery beat task deletes `pending`/`verified`/`failed` rows older than 24 hours. `ready` rows are kept as the record of who created which school.

**D5 — The owner's account and membership.** `create` checks the password in the request itself (D9 depends on this):
- **New email:** validate with Django's password validators, create the `User` (names from screen 1) in `create`, before queueing.
- **Existing email:** `check_password` against the current password; wrong → 400 on `password`. No new User. (Someone who is a teacher at one school can own another.)

The provisioning task then creates the owner's `SchoolMembership` with role `admin` directly inside the new schema. **No `StaffInvite`**: the email is already proved and the password already set.

**D6 — Provisioning runs in Celery, not in the request.** Split `provision_tenant` so both paths share one core:
- `create_school(*, school_name, slug, actor, created_via)` → schema, migrations, primary domain, audit (`PROVISIONED`, with `details.source`), analytics (`school_provisioned` with `source`). Cleans up the partial tenant on failure, as today.
- `provision_tenant(...)` (platform path) = `create_school(..., created_via='platform')` + `_send_admin_invite`. Its behaviour and tests stay the same.
- Task `platform_admin.provision_self_serve_school(signup_id)`: marks the row `provisioning`; calls `create_school(..., created_via='self_serve')`; then in `tenant_context`: creates the admin membership, `apply_preset(sections, ['A'])`, and sets `SchoolProfile` `phone` and `email` from the signup; marks `ready`. It is idempotent: running it again on a `ready` row does nothing, and on a row whose tenant already exists it finishes the in-tenant steps only. On any error it removes the partial tenant, sets `failed` + `error_message`, and calls `capture_exception`. "Try again" on screen 4 calls `POST /api/signup/retry/`, which re-queues only a `failed` row.
- New field `Tenant.created_via` (`platform` | `self_serve`, default `platform`). Data is pre-launch, so no backfill.

**D7 — Holding the address.** From the moment `create` accepts a slug until the row is `ready` or `failed`, no one else can take it. `validate_new_slug(slug, held_by=None)` also rejects a slug held by a `SchoolSignup` in `verified`/`provisioning` (the signup passed as `held_by` may use its own hold). The platform path gets the same check. A partial unique constraint (`uniq_schoolsignup_held_slug`) makes the database refuse a second hold, so two owners racing for one address can't both get it. A row still `provisioning` 15 minutes after its last update has lost its worker: the next status read marks it `failed`, which frees the address for a retry.

**D8 — Address check while typing.** `GET /api/signup/address-check/?slug=` (public, throttled) runs `normalize_slug` + `validate_new_slug` and returns `{slug, available, reason}`, where `reason` is the `ValidationError` message. The page suggests a slug from the school name (lowercase, spaces → hyphens, strip "the", "school(s)", "limited/ltd", punctuation; cut to 40). If it is taken, it offers `{slug}-{state}` from the state the owner picked (for example `bright-stars-lagos`), else `{slug}-2`. (Built this way in Prompt 6: parsing a town out of a free-text name guessed wrong too often.) The address is shown as `{slug}.kowe.app` the whole time.

**D9 — The hand-off is a one-time ticket, not an emailed link.** When the task marks a row `ready`, the status call (made by the browser that holds the `signup_token`) returns `{status: 'ready', welcome_url}` once. The ticket is 32 random bytes (`secrets.token_urlsafe`), stored hashed in `handoff_hash`, valid 2 minutes, single use. `{slug}.kowe.app/welcome?ticket=…` posts it to `POST /api/auth/handoff/` with `X-Tenant-Slug`. The API checks the hash, expiry, that it is unused and that its tenant matches the header. It then marks it used and returns `signup_session(request, user)` + `attach_refresh_cookie`. The password was checked in `create` in the same browser flow minutes earlier, which meets `session.py`'s rule; add a line to that docstring saying so. An expired or used ticket sends the owner to `/login?email=…` with "Sign in to continue". Asking for the status again after `ready` mints a fresh ticket (replacing the last one) while `handoff_used_at` is empty, so a slow redirect isn't a dead end. A `ready` status always carries `school_url` too; once a ticket is used, `welcome_url` is left out and the page sends the owner to `{school_url}/login`.

**D10 — Abuse limits.**
- Cloudflare **Turnstile** on screen 1, checked server-side in `start` (`TURNSTILE_SECRET_KEY`). An empty secret skips the check (local, CI, tests). The marketing build reads `NEXT_PUBLIC_TURNSTILE_SITE_KEY`.
- Throttles: `start` uses `AuthEndpointThrottle` + `AuthEmailThrottle`. `verify` uses `AuthEndpointThrottle`, plus the 5-attempt cap per code. `address-check` gets a new `signup_check` scope (default `60/min` per IP). `create` gets a new `signup_create` scope (default `5/day` per IP).
- One owner may create at most `SIGNUP_MAX_SCHOOLS_PER_OWNER` (default 3) self-serve schools, counted from `ready` rows. Beyond that, `create` returns 400 with "Contact us to add more schools".

**D11 — The platform team hears about every new school.** After `ready`, email `PLATFORM_SIGNUP_NOTIFY_EMAIL` (comma-separated; empty = off): school, address, owner name/email/phone, state, sections. The platform school list (`GET /api/platform/tenants/`) gains `created_via` in each row and a `?created_via=` filter, and the platform app shows it as a column ("Self-serve" / "Platform").

**D12 — Terms.** Screen 4 has a required checkbox: "I agree to the Terms and the Privacy Policy" (links to `kowe.app/terms` and `kowe.app/privacy`). `terms_accepted_at` is stored. **Open item:** those two pages don't exist yet. The links come from `NEXT_PUBLIC_TERMS_URL` and `NEXT_PUBLIC_PRIVACY_URL` (a kowe.app path or an `https://` link; they open in a new tab so the form stays). Unset, the words show without links. `next.config.ts` fails a production build with sign-up open unless both are set, so sign-up can't go live agreeing to pages that don't exist. (Corrected 2026-12-16 after the /impeccable critique: the links used to be `href="#"`.)

**D12a — The school address is permanent for now.** Nothing can rename a school's address yet (only its name). Screen 3's "address is free" line says so: "Pick carefully: changing it later means asking Kowe." (It used to say "You can change it later", which wasn't true.) **Open item:** an address rename, run by the platform team on request, is planned as its own playbook: it changes the schema and subdomain and breaks links already sent to staff and parents. Until it exists, a request means a manual move.

**D13 — The waitlist swaps out behind a flag.** New build flag `NEXT_PUBLIC_SIGNUP_OPEN` (`src/lib/site.ts`, `SIGNUP_OPEN`).
- **Off (default):** the site is exactly as today. `/start` is still built (static export) but only says "Kowe isn't open for sign-up yet" and links back to `/#waitlist`.
- **On:** every "Join the waitlist" button becomes **Get started** → `/start` (header, hero, the button after Fees). The `Waitlist()` section becomes a "Get started" band with the same CTA plus the WhatsApp/email contact lines ("Prefer to talk first?"). `WaitlistForm` isn't rendered. The `next.config.ts` Tally guard applies only when the flag is off.
- `SCHOOLS_LIVE` (school login + finder) stays a separate flag.
- The marketing build also needs `NEXT_PUBLIC_API_URL`. The API needs `https://kowe.app` (and `http://localhost:3002` locally) in `CORS_ALLOWED_ORIGINS`. Calls send no credentials.

**D14 — Look and words.** Paper Brutalism at **high intensity** (onboarding/marketing per `DESIGN.md`): thick ink borders, offset shadows, a numbered stepper (1 About you · 2 Email · 3 School · 4 Building). Mobile first: most owners will do this on a phone. Codes and the address in JetBrains Mono. One column, ≤ 480 px wide, big tap targets, `inputmode="numeric"` and `autocomplete="one-time-code"` on the code field. Copy:
- Screen 1 heading: "Create your school on Kowe". Sub: "Takes about three minutes. You'll set up classes, staff and fees after."
- Screen 2: "We sent a 6-digit code to {email}". Wrong code: "That code isn't right. {n} tries left."
- Screen 2 code field (2026-12-17 polish): six cells in two groups of three, drawn over one real input (so paste, autofill and the keyboard's one-time-code suggestion work as in any field). The cell that takes the next digit has an indigo ring and caret; empty cells show a dot; filled cells lift with a small shadow; a wrong code tints them red. Cells are fluid so six fit a 320 px phone. All six arriving at once (a paste or the one-time-code suggestion) confirms straight away; typed digits wait for the button, so a typo doesn't spend one of the tries. Spaces and hyphens in a pasted code are dropped.
- Screen 3 address helper: a green "It's free." then, in ink (a caution isn't good news): "Staff and parents will sign in here. Pick carefully: changing it later means asking Kowe." No separate preview card: the field and the Slip already show the address (corrected 2026-12-17 after the second /start critique).
- A taken address says why once, in the status line; Continue focuses the field without repeating it as an error.
- Screen 4 section chips turn indigo when chosen, not coral (coral means fee due in DESIGN.md). The resend countdown is ink at 75%, not 55%.
- Phones (under 640 px), screens 2 to 5: the page title shrinks to 1.75rem, the lede hides and the stepper and card sit closer, so each screen's heading starts about 250 px down instead of 370 px, and "Wrong email? Change it" fits on a 667 px screen. Screen 1 keeps the full title and lede.
- Screen 5 lines, rotating while waiting (they settle on the last; the 30 s clock shows it is still working): "Creating {school}…", "Setting up classes…", "Getting your admin account ready…".
- Welcome page (tenant app): "Welcome to {school}. First, protect your admin account with an authenticator app."

**D15 — Analytics funnel** (PostHog, marketing `posthog-js` + API events): `signup_started` (screen 1 sent), `signup_email_verified`, `signup_school_submitted`, `school_provisioned` (`source: self_serve`), `signup_failed` (with `stage`), `signup_handoff_completed`. Never send the email, phone or school name as properties; slug and sections are fine. `group_identify_school` after `ready`.

---

## Primer — paste this once at the start of the session

```
You are working on Kowe (EMS), a multi-tenant school management SaaS for Nigerian
K-12 schools. Monorepo: EMS-api/ (Django, DRF, django-tenants, Celery) and
EMS-frontend/ (npm workspaces: apps/tenant, apps/platform, apps/marketing).

We are adding self-serve school signup. Read EMS-api/EMS-Self-Serve-Signup-Playbook.md
in full first: the "What already exists" table and Decisions D1–D15 are binding.
If the code disagrees with the playbook, stop and tell me; don't guess.

Rules:
- Tenant is resolved from X-Tenant-Slug or the JWT claim, never from Host (Option B).
  New public endpoints go under /api/signup/ and must be added to
  _PUBLIC_PATH_PREFIXES; /api/auth/handoff/ goes in _HEADER_ONLY_PATH_PREFIXES.
- Reuse existing helpers named in the playbook (slug validation, signup_session,
  startSignupSession, apply_preset, throttles, analytics). Don't copy their logic.
- The platform-admin provisioning path must behave exactly as before.
- Tests: pytest, Celery on memory://. Every prompt ends with its tests passing and
  the existing suite still green (pytest -q in EMS-api; npm run lint and build
  for any frontend app you touched).
- Design system: EMS-frontend/DESIGN.md and globals.css (Paper Brutalism).
- Commit on the development branch only, one commit per prompt.
```

---

## Prompt 1 — Share the provisioning core and record how a school was created

1. Add `Tenant.created_via` (`TextChoices`: `platform`, `self_serve`; default `platform`) with a migration.
2. In `platform_admin/services.py`, extract `create_school(*, school_name, slug, actor, created_via)` from `provision_tenant` (D6). It returns the tenant. The audit row gets `details.source = created_via`; the `school_provisioned` event gets `source`.
3. `provision_tenant` keeps its signature and return value and calls `create_school(..., created_via='platform')`, then sends the invite.
4. Add `created_via` to `_tenant_row` and a `?created_via=` filter to `PlatformTenantListView.get`.

**Verify:** the existing `test_tenant_management.py` passes unchanged. New tests: `create_school` with `self_serve` stores it and audits `source`; the list filter returns only matching schools.

---

## Prompt 2 — `SchoolSignup`, start and verify

1. Model `SchoolSignup` exactly as D4, in `platform_admin` (public schema), with a migration and an admin registration (read-only fields for hashes).
2. Module `platform_admin/signup.py` with the service functions. Views go in `platform_admin/signup_views.py`, URLs in `platform_admin/signup_urls.py`, mounted at `/api/signup/`. Add `/api/signup/` to `_PUBLIC_PATH_PREFIXES`.
3. `POST /api/signup/start/` `{first_name, last_name, email, phone, turnstile_token}`: Turnstile check (D10), normalise the phone to E.164 (reuse `communications.whatsapp_service.normalize_phone_e164`; Nigerian numbers only), replace any `pending` row for the email, create the row, email the code (plain + HTML email, subject "Your Kowe code: 123456", body says it expires in 15 minutes and to ignore it if they didn't ask). Always 202 `{signup_id}`.
4. `POST /api/signup/resend/` `{signup_id}`: a new code if `code_sent_at` is over 60 s ago, resets `code_attempts`. Same 202 either way.
5. `POST /api/signup/verify/` `{signup_id, code}`: D4 rules. Success → `status=verified`, `verified_at`, returns `{signup_token, existing_account, first_name}`. Errors: `code` "That code isn't right." with `attempts_left`; "That code has expired. Send a new one."
6. Settings: `TURNSTILE_SECRET_KEY` (empty = skip), the throttle scopes from D10, `SIGNUP_MAX_SCHOOLS_PER_OWNER`, `PLATFORM_SIGNUP_NOTIFY_EMAIL`.
7. Beat task `platform_admin.purge_stale_signups` (hourly) per D4.

**Verify:** tests for same-body 202 on known/unknown emails, no `User` created by start/verify, code hash not plaintext, 5-attempt cap, expiry, resend cooldown, Turnstile skipped when the secret is empty and enforced (mocked) when set, purge leaves `ready` rows.

---

## Prompt 3 — Address check, create, the provisioning task and status

1. `GET /api/signup/address-check/?slug=` per D8. Extend `validate_new_slug` with the hold rule from D7.
2. `POST /api/signup/create/` `{signup_token, school_name, slug, sections, state, password, terms_accepted}`: row must be `verified`; D5 password handling; D10 per-owner cap; re-validate the slug; save the fields, `terms_accepted_at`, `user`; `status=provisioning`; queue `provision_self_serve_school.delay(id)` with `transaction.on_commit`. 202 `{status}`.
3. Task `provision_self_serve_school(signup_id)` per D6, including the in-tenant steps and idempotency.
4. `GET /api/signup/status/` (header `X-Signup-Token`) → `{status, error?}`; when `ready`, also `welcome_url` per D9 (minting the ticket lives in Prompt 4; for now return `{status:'ready', slug}`).
5. `POST /api/signup/retry/` `{signup_token}` per D6.
6. After `ready`: send the D11 platform email (don't fail the signup if mail fails; log it).

**Verify:** tests (task run eagerly in the test) — new owner gets a User, an active admin membership in the new schema, the chosen class levels with arm A, `SchoolProfile.phone/email` set, `created_via='self_serve'`; existing account with the wrong password → 400, nothing queued; slug held while provisioning blocks a second signup and the platform path; a forced migration failure leaves no schema and the row `failed`; retry succeeds; running the task twice is harmless; owner cap enforced.

---

## Prompt 4 — The hand-off ticket and `/api/auth/handoff/`

1. In `signup.py`: `mint_handoff_ticket(signup)` and `redeem_handoff_ticket(raw, tenant)` per D9 (hash with `hashlib.sha256`, constant-time compare, 2-minute expiry, single use).
2. Status (Prompt 3) now returns `welcome_url = https://{primary domain}/welcome?ticket=…` when `ready` and `handoff_used_at` is empty. Locally the tenant origin comes from `frontend_origin_for_tenant(tenant)` (`platform_admin/tenancy.py`), so `http://{slug}.localhost:3000` works.
3. `POST /api/auth/handoff/` `{ticket}` in `accounts/urls.py`, `AllowAny`, `authentication_classes = []`, `AuthEndpointThrottle`. Add the path to `_HEADER_ONLY_PATH_PREFIXES`. Success → `signup_session` + `attach_refresh_cookie`, event `signup_handoff_completed`. Any failure → 400 `{detail: 'This link has expired. Sign in to continue.', email}` (the email only when the ticket matched a row).
4. Add the D9 sentence to `accounts/session.py`'s docstring.

**Verify:** tests for success (admin gets `requires_2fa` + `pre_auth_token`, no access token), reuse refused, expiry refused, ticket for school A with `X-Tenant-Slug` of school B refused, new status call mints a fresh ticket until one is used.

---

## Prompt 5 — Tenant app `/welcome`

1. `apps/tenant/src/app/(auth)/welcome/page.tsx`: reads `ticket`, calls a new `handoff(ticket)` in `lib/api/auth.ts`, then `startSignupSession(result, setSession)` exactly like `accept-invite`. While it runs, show the D14 welcome line. On error, `router.replace('/login?email=…')`, and the login page shows "Sign in to continue" when that param is present (prefill the email field if it isn't already).
2. Strip `ticket` from the URL (`history.replaceState`) before the call so it isn't left in history.
3. After 2FA enrollment the admin lands on `/admin`, and the existing first-visit redirect takes them to `/admin/setup`. Confirm it does; don't add a second redirect.

**Verify:** lint + build. Manually, with a ticket minted from the Django shell: the welcome page goes to 2FA enrollment (or straight to `/admin` locally, where 2FA is off), and on to `/admin/setup`. A reused ticket lands on `/login` with the email filled in.

---

## Prompt 6 — Marketing `/start`

1. `src/lib/site.ts`: `API_URL` (`NEXT_PUBLIC_API_URL`), `SIGNUP_OPEN`, `TURNSTILE_SITE_KEY`. A small `src/lib/signup-api.ts` with typed calls for D3, `fetch` with no credentials, and field errors mapped from DRF 400s.
2. `src/app/start/page.tsx` + `src/components/signup/*`: the screens from D3 with the D14 design and copy, `sessionStorage` state (`kowe.signup`: step, signup_id, signup_token, form values; never the password), a back link on screens 2–3, Turnstile via its script tag (no npm package), the Nigerian states list in `src/lib/ng-states.ts`, and the address field with a debounced (400 ms) check plus suggestion per D8. On `ready`, `window.location.assign(welcome_url)` and clear the stored state.
3. `SIGNUP_OPEN` off → the page renders only the "not open yet" note from D13.
4. PostHog events from D15 (client side ones).
5. `<title>` "Create your school — Kowe", and `noindex` while `SIGNUP_OPEN` is off.

**Verify:** lint + static build (`out/start/index.html` exists). Locally, with the API on and a Celery worker running: the whole flow from screen 1 ends on `testschool2.localhost:3000/welcome` and then the admin area. Check at 360 px wide: no horizontal scroll, and the keyboard doesn't cover the code field.

---

## Prompt 7 — Swap the waitlist behind `NEXT_PUBLIC_SIGNUP_OPEN`

1. In `src/app/page.tsx`: a `PrimaryCta` that renders **Get started → /start** when `SIGNUP_OPEN`, else today's `WaitlistButton`. Use it in the header, the hero and after Fees. The hero sub-line becomes "Set up your school in an afternoon." when open (replacing "Not live yet. Waitlist schools get in first.").
2. `Waitlist()` → when open, a "Get started" band (heading "Ready when you are", the CTA, then "Prefer to talk first?" with the WhatsApp button / contact email as today). The `#waitlist` anchor stays, so old links still land on it.
3. `next.config.ts`: the Tally guard runs only when `NEXT_PUBLIC_SIGNUP_OPEN !== 'true'`; when it is on, a `main` build instead requires `NEXT_PUBLIC_API_URL` to be https and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` to be set.
4. Update the `.impeccable/surfaces/ems-frontend-apps-marketing.md` notes if they describe the waitlist CTA.

**Verify:** two builds, flag off and on. Off: identical output to before for `index.html` (diff it). On: no Tally iframe, every CTA goes to `/start`, and phone-width taps land on the form as before.

---

## Prompt 8 — Platform app, Bruno, docs

1. Platform app school list: a "Source" column showing "Self-serve" / "Platform" (the list already has a "Created" date column) and All / Self-serve / Platform filter tabs (uses Prompt 1's `?created_via=`).
2. Bruno: a `Signup/` folder with start, resend, verify, address-check (free and taken), create, status, retry, and `auth/handoff`. The emailed code is copied into the `signupCode` env var by hand.
3. `EMS-api/DEPLOYMENT.md`: the new env vars (API: `TURNSTILE_SECRET_KEY`, `SIGNUP_*` rates, `SIGNUP_MAX_SCHOOLS_PER_OWNER`, `PLATFORM_SIGNUP_NOTIFY_EMAIL`, the CORS origin; marketing: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SIGNUP_OPEN`, `NEXT_PUBLIC_TURNSTILE_SITE_KEY`), and a Turnstile setup step (Cloudflare dashboard → Turnstile → add `kowe.app` and `localhost`).
4. `CLAUDE.md` "Current state": one bullet for this playbook and its open items.

**Verify:** full `pytest -q`, lint + build for marketing, tenant and platform.

---

## After completing this playbook

- [ ] Flag off: kowe.app is byte-for-byte the waitlist site.
- [ ] Flag on (staging): a new email goes from kowe.app → code → school → `{slug}` → 2FA → `/admin/setup` in under three minutes on a phone.
- [ ] An existing teacher account can create a school with its current password and keeps its other membership.
- [ ] Two browsers racing for the same address: one wins, the other is told on submit.
- [ ] A forced provisioning failure leaves no schema, and "Try again" works.
- [ ] The platform team gets the new-school email; the platform list shows Source "Self-serve".
- [ ] PostHog funnel `signup_started → school_provisioned → signup_handoff_completed` shows the run.
- [ ] Open before production: Terms and Privacy pages and their `NEXT_PUBLIC_TERMS_URL` / `NEXT_PUBLIC_PRIVACY_URL` (D12), Turnstile keys, `NEXT_PUBLIC_SIGNUP_OPEN=true` on the production build.
- [ ] Later: an address rename for the platform team (D12a), so "changing it later means asking Kowe" has a real path.
