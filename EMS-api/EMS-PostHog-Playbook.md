# EMS PostHog — Coding Agent Prompt Playbook (analytics, error tracking, session replay)

**Purpose:** Add PostHog to Kowe for three jobs: product analytics (what schools and parents actually do), error tracking (replacing Sentry on the API, new on the frontends), and session replay (fully masked). Every event is tied to a user and to a **school**, so "active schools" and per-school funnels work from day one.

**Two parts:**
- **Part A (Prompts 1–9):** code changes, run with Cursor / Claude Code.
- **Part B (Steps P1–P6):** PostHog project settings, GitHub variables, dashboards and alerts. P1 must be done **before** Prompt 1 is deployed anywhere; the rest after Part A is on staging.

**PostHog project:** "Default project" (id `388270`), **EU cloud** (`https://eu.i.posthog.com`, app at `https://eu.posthog.com`). It was empty when this playbook was written.

**Out of scope (later):** feature flags and experiments, surveys, LLM analytics, the data warehouse, PostHog logs.

**Written against the code as of 2026-12-07** (branch `deploy/r2-storage-foundation`, after Deployment Prompts 1–11). Every "existing" reference below was checked against the code; re-check if the code has moved on.

**Before Prompt 1:** merge `deploy/r2-storage-foundation` into `staging`. Do Part A on a branch `feat/posthog` cut from `staging`, and open its PR against `staging`.

**If a decision changes, change it here first, then everywhere below.**

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Sentry (API) | `config/settings/production.py:7-9, 137-150`; `SENTRY_DSN` in `config/settings/base.py:323`; `sentry-sdk==2.68.1` in `requirements.txt:17`; `.env.example:29, 156`; `.env.production.example:153-155`; `README.md:153` | Production only, skipped when the DSN is empty. Django + Celery integrations, `send_default_pii=False`, `release=KOWE_RELEASE`. **Removed in Prompt 2.** |
| Release id | `KOWE_RELEASE` (`base.py:326`, default `dev`), set from `GIT_SHA` in `EMS-api/Dockerfile:60` | Reuse for PostHog's release tag on the API. The frontends have no release value yet. |
| Celery | `config/celery.py` (default settings module is **production**); tasks take `(<id>, schema_name)` and use `schema_context` (`communications/tasks.py:202, 248`) | Two workers in production: `worker` (default queue) and `pdf-worker` (`pdf` queue). |
| CORS | `base.py:198-204`, `CORS_ALLOW_HEADERS = (*default_headers, 'x-tenant-slug')` | Schools run on `{slug}.kowe.app`, the API on `api.kowe.app`: **cross-origin**. Any new request header (PostHog tracing headers) must be added here or the browser preflight fails. |
| Auth | JWT in the `Authorization` header via DRF (`accounts.authentication.EMSJWTAuthentication`, `base.py:223`) | **Django middleware sees `AnonymousUser`**; the user only exists inside DRF views. PostHog's Django middleware therefore can't identify users from `request.user`. See D6. |
| User identity | `accounts/models.py:41` `User.id` is a **UUID** in the public schema | One user can belong to several schools with different roles (`memberships/models.py` `SchoolMembership.Role`: admin, teacher, bursar, parent). Platform operators have `is_platform_admin` and no membership. |
| Tenant slug | `platform_admin/tenancy.py:25` `tenant_slug_for(tenant)` | The canonical slug the frontend sends. Use it as the `school` group key. |
| `/api/auth/me/` | `accounts/views.py:371`, `accounts/serializers.py:40` `serialize_me` | Returns `id, email, first_name, last_name, role, membership_id, is_active, tenant_schema, tenant_slug, school_name`. Frontend type: `apps/tenant/src/lib/api/auth.ts:12` `MeResponse`. |
| Tenant auth state | `apps/tenant/src/lib/auth/auth-provider.tsx` | `applyMe(profile)` runs after every successful `/me` load (hydrate, login, profile update). `clearSession()` is the single logout path (called from `StaffSidebar`, `ParentShell`, `parent/more`). |
| Platform auth state | `apps/platform/src/lib/auth/auth-provider.tsx` | Same pattern as tenant. |
| Providers | `apps/tenant/src/components/providers.tsx`, `apps/platform/src/components/providers.tsx` | React Query + AuthProvider. No analytics. |
| Next config | `apps/{tenant,platform}/next.config.ts` | Standalone output in Docker (`NEXT_OUTPUT=standalone`), Next **15.5.24** (≥ 15.3, so `instrumentation-client.ts` works). No rewrites yet. |
| Marketing | `apps/marketing` — `output: "export"` (static), deployed with `wrangler.jsonc` as Workers static assets | **Next rewrites don't work with a static export.** The proxy for marketing needs a small Worker script (Prompt 7). |
| Tenant middleware | `apps/tenant/src/middleware.ts` | Matcher skips `_next/static`, `_next/image` and paths with a dot. `/ingest/...` paths will pass through it; it only adds a header, so that's harmless. |
| Error boundaries | — | **None exist** in either app (no `error.tsx`, no `global-error.tsx`). |
| Frontend images | `apps/{tenant,platform}/Dockerfile` | `NEXT_PUBLIC_*` are build args, and the build **fails if a required one is empty** (`tenant/Dockerfile:45-48`). PostHog values must stay **optional**. |
| Deploy workflow | `.github/workflows/deploy.yml` | Build args come from GitHub Environment **variables** (`vars.*`, lines 73-101); `GIT_SHA` is passed (line 90). Marketing builds on the runner (`npm run build:marketing`, line 280) and deploys with `wrangler-action`. |
| Business events (server) | see the Prompt 4 table | Every hook below was located in the code. |
| Tests | `config/settings/test.py` (SQLite, Celery `memory://`) | Run with `.venv/bin/python -m pytest -q -p no:cacheprovider`. PostHog must be fully off in tests. |

---

## Decisions (settled in conversation 2026-12-07; change here first, then everywhere below)

**D1 — One tool for errors.** PostHog error tracking replaces Sentry on the API (Django and Celery) and is added to the tenant and platform apps. `sentry-sdk` is removed. Celery task failures are captured explicitly (D9), because PostHog's backend error tracking is thinner than Sentry's there.

**D2 — Session replay everywhere, fully masked.** Replay is on for the tenant app (staff **and** parent areas) and the platform app, not on marketing. All inputs and **all text** are masked in the browser (`maskAllInputs: true`, `maskTextSelector: '*'`), and images are blocked on the pages listed in D10. Masking is also turned on in the PostHog project settings (P1) as a second layer. Parents get a notice and an opt-out (Prompt 8).

**D3 — One project, environment property, off when unconfigured.**
- One PostHog project for staging and production. Every event carries `environment` (`production` | `staging`). Dashboards filter on `environment = production`.
- Frontend: PostHog initialises **only** when `NEXT_PUBLIC_POSTHOG_KEY` is non-empty. Backend: only when `POSTHOG_PROJECT_TOKEN` is non-empty. Local dev and tests send nothing.
- The project token (`phc_...`) is public by design; it goes in GitHub **variables**, not secrets. The personal API key for source maps is a **secret**.

**D4 — `school` group.** Group type `school`, key = tenant slug (`tenant_slug_for`), group properties `name`, `created_at`, `schema`. Every event fired inside a tenant (browser or server) carries the group. Platform-app and public-schema events carry no group.

**D5 — Identity.**
- `distinct_id` = `User.id` (UUID string). Never email or phone.
- Person properties: `first_name` only, `is_platform_admin`, `is_internal` (D11). **No email, no phone, no last name.**
- `role` is **not** a person property (a user can be a parent at one school and a teacher at another). It is a **super property** registered per session (`posthog.register({ role })`) and passed on server events.
- `posthog.reset()` on logout.

**D6 — Backend identity comes from tracing headers plus explicit IDs.**
- The browser SDK sends `X-PostHog-Distinct-Id` and `X-PostHog-Session-Id` to the API (`__add_tracing_headers` / `tracing_headers` for the API host). `PosthogContextMiddleware` reads them, so API exceptions link to the user and the replay.
- These headers are **analytics context only** and never used for auth (PostHog says the same).
- Server business events (Prompt 4) always pass the acting user's id explicitly, taken from `request.user` inside the DRF view or from the function's `actor` argument. Events with no human actor (Paystack webhook, Celery) use the paying parent's / owner's user id when known, otherwise `school:<slug>` with `process_person_profile=False`.

**D7 — Reverse proxy.** All browser traffic goes through `/ingest` on the app's own host (Next rewrites for tenant and platform, a Worker route for marketing) to `eu.i.posthog.com` / `eu-assets.i.posthog.com`. Ad blockers are common on Nigerian Android browsers.

**D8 — No child data in events.**
- Never send: student names, admission numbers, scores, grades, remarks, attendance status per child, guardian phone/email, linking codes, invite tokens, transcript verification codes.
- Allowed: counts, class level names, term ids, UUIDs of school-level objects, payment amount and gateway (money per invoice, no student identifier; confirmed 2026-12-07 so fee volume per school can be measured).
- Autocapture text and attributes are masked (`mask_all_text: true`, `mask_all_element_attributes: true`), so clicking a row with a student's name sends no name.
- URLs are scrubbed in `before_send` (D10).

**D9 — Celery.** Use the Python SDK's Celery integration if the installed version has one (it propagates context to workers); otherwise connect `celery.signals.task_failure` to `capture_exception` with tags `task`, `schema_name`, `queue`. Both workers flush on shutdown.

**D10 — Replay and URL privacy.**
- Pages **blocked from replay** (URL blocklist in P1 **and** `ph-no-capture` on the page root):
  - `/2fa/enroll`, `/2fa/setup` (tenant and platform) — the QR code contains the TOTP secret.
  - `/teacher/marks`, `/teacher/remarks`, `/teacher/broadsheet`, `/admin/results`, `/admin/transcripts`, `/parent/results`, `/admin/students/import`, `/admin/staff/import`.
- **Query strings scrubbed** from `$current_url`, `$referrer`, `$pathname`-adjacent properties and replay URLs: `token`, `code`, `codes`, `uid`, `key`, `reference`, `trxref`. Path segments scrubbed: `/verify/<code>` → `/verify/:code`.

**D11 — Internal traffic.** Platform operators (`is_platform_admin`) and the demo school (`testacademy`) are marked `is_internal = true`, and the project's test-account filter excludes them (P1).

**D12 — Marketing.** Web analytics only: pageviews, autocapture, and one custom event for the waitlist CTA. No identify, no replay, `person_profiles: 'identified_only'` (so anonymous visitors don't create person profiles).

**D13 — Package versions.** `posthog` (Python) **8.x** (Python 3.12 in the image). `posthog-js` latest, with `defaults` set to the newest date the installed version documents. `@posthog/nextjs-config` for source maps. Pin exact versions as the repo does.

---

## Primer — paste this once at the start of the session

```
Continuing Kowe (EMS), the multi-tenant K-12 school management system
(Django + DRF + django-tenants API in EMS-api/, Next.js apps in
EMS-frontend/apps/{tenant,platform,marketing}). Tenant comes from the
X-Tenant-Slug header, never Host. Phases 0-5, onboarding and the
deployment playbook are built.

This session adds PostHog (EU cloud): product analytics, error tracking
(replacing Sentry on the API) and fully masked session replay. Read
EMS-api/EMS-PostHog-Playbook.md, sections "What already exists" and
"Decisions" (D1-D13), before writing code. The decisions are settled;
flag anything in the code that contradicts them instead of working
around it.

Conventions: PostHog is a no-op when its key is empty (local dev, tests,
CI); never send child data (D8); every tenant event carries the `school`
group (D4); distinct_id is User.id, never email (D5); server events are
captured in transaction.on_commit so a rollback sends nothing; analytics
failures must never break a request or a task (wrap and log). Follow the
current PostHog docs for SDK syntax (posthog.com/docs/libraries/django,
/docs/libraries/next-js, /docs/error-tracking/upload-source-maps/nextjs,
/docs/session-replay/privacy); don't write it from memory. Tests run with
`.venv/bin/python -m pytest -q -p no:cacheprovider` and must never call
PostHog. After each prompt, list assumptions and what you verified.
```

---

# Part A — Code

## Prompt 1 — API: PostHog client and settings

```
PostHog foundation on the API (D3, D6, D13).

1. requirements.txt: add posthog 8.x (exact pin). Do not remove
   sentry-sdk yet (Prompt 2 does that).

2. base.py settings, all from env:
   POSTHOG_PROJECT_TOKEN (default ''), POSTHOG_HOST (default
   'https://eu.i.posthog.com'), KOWE_ENVIRONMENT (default 'development').
   POSTHOG_ENABLED = bool(POSTHOG_PROJECT_TOKEN). test.py forces
   POSTHOG_PROJECT_TOKEN = '' and POSTHOG_ENABLED = False.

3. New config/analytics.py, the only module that imports posthog:
   - init_posthog(): configure the global client once (token, host,
     enable_exception_autocapture=True, super_properties with
     environment=KOWE_ENVIRONMENT and release=KOWE_RELEASE). No-op when
     disabled. Called from an AppConfig.ready() (new `config` app entry or
     an existing core app; pick one and say which), not at import time.
   - school_group() -> dict | None: {'school': tenant_slug_for(tenant)}
     for the current connection.tenant, None on the public schema.
   - capture(event, *, distinct_id=None, properties=None, groups=None):
     adds school_group() unless groups is passed; when distinct_id is None
     and a school exists, uses f'school:{slug}' with
     process_person_profile=False (D6). Wraps everything in try/except
     and logs at warning; never raises. No-op when disabled.
   - capture_on_commit(...): same arguments, registered with
     transaction.on_commit(robust=True). Resolve the group NOW (inside the
     request/schema), not inside the callback.
   - group_identify_school(tenant): sets name, created_at, schema.
   - capture_exception(exc, **tags): wrapper with the same guarantees.

4. Middleware: add PostHog's PosthogContextMiddleware AFTER
   HeaderTenantMiddleware (so the tenant is known). Configure:
   - POSTHOG_MW_REQUEST_FILTER: skip /api/health/ paths.
   - POSTHOG_MW_EXTRA_PROPERTIES: environment and, when in a tenant,
     school slug. Check whether the SDK lets the middleware context carry
     groups; if it does, set the school group there too. Report which.
   - Tracing headers on (the 8.x default). Leave a comment that they are
     analytics-only and never used for auth (D6).
   Add PostHog's DRF exception handler as REST_FRAMEWORK
   ['EXCEPTION_HANDLER'] (none is set today), default 5xx-only.
   When POSTHOG_ENABLED is False, neither the middleware nor the handler
   may send anything; prove it in a test.

5. CORS: CORS_ALLOW_HEADERS gains 'x-posthog-distinct-id' and
   'x-posthog-session-id' (lowercase, like x-tenant-slug).

6. .env.example and .env.production.example: POSTHOG_PROJECT_TOKEN,
   POSTHOG_HOST, KOWE_ENVIRONMENT, each with a one-line comment.

Tests (new config/test_analytics.py; mock the posthog module, never the
network): capture is a no-op when disabled; capture adds the school group
inside a tenant and none on public; capture without distinct_id uses
school:<slug> with process_person_profile False; capture_on_commit sends
nothing when the transaction rolls back; an exception inside the SDK is
swallowed and logged; a preflight OPTIONS with the two PostHog headers is
allowed by CORS; /api/health/ still returns 200 with PostHog enabled.
```

**Verify:** full suite passes. With a real token in `.env` and `KOWE_ENVIRONMENT=development`, `python manage.py shell -c "from config.analytics import capture; capture('posthog_smoke_test', distinct_id='dev')"` shows the event in PostHog's Activity tab within a minute. Remove the token afterwards.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 2 — API: remove Sentry, errors to PostHog, Celery

```
Move API error tracking from Sentry to PostHog (D1, D9).

1. Remove sentry-sdk from requirements.txt, the sentry block and imports
   from production.py, SENTRY_DSN from base.py, SENTRY_* from both
   .env examples, and the Sentry paragraph in README.md (replace it with
   a short PostHog paragraph: what is captured, the env vars, that it is
   off when the token is empty). grep the whole repo (API, workflows,
   DEPLOYMENT.md, DEPLOYMENT_CHANGES.md) for "sentry" afterwards and
   report every remaining hit.

2. Celery: config/celery.py must initialise PostHog in the worker
   process too (worker_process_init or the AppConfig path, whichever
   actually runs in prefork children; verify). Then either use the SDK's
   Celery integration, or connect task_failure to
   config.analytics.capture_exception with tags task=sender.name,
   schema_name (from the task kwargs/args when present), queue. Make sure
   a retried task is captured once, on final failure only. Flush the
   client on worker_process_shutdown.

3. Unhandled exceptions in management commands and the gunicorn master
   are covered by enable_exception_autocapture; say whether you verified
   that or only read it.

4. Logging: anything logged at ERROR with exc_info under the 'django'
   and project loggers today would have reached Sentry's logging
   integration. Decide whether PostHog's SDK offers an equivalent
   handler; if yes, add it to LOGGING; if not, list the logger.exception
   call sites that matter (e.g. academics/school_profile.py:108,
   config/health.py) and wrap the important ones with
   capture_exception. Report what you chose.

Tests: a view that raises returns 500 and calls the capture mock once
with the request's distinct id from the X-PostHog-Distinct-Id header; a
DRF view raising a ValidationError (400) is NOT captured; a Celery task
that raises (eager mode with propagation) calls capture_exception with
task and schema_name tags; production settings import without
sentry_sdk installed.
```

**Verify:** suite passes; `pip show sentry-sdk` fails in a fresh venv built from `requirements.txt`. With the token set locally, hit a temporary endpoint that raises and confirm the exception appears under **Error tracking** with a readable Python stack trace and the `environment` property. Delete the temporary endpoint.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 3 — Tenant app: SDK, proxy, identity, privacy

```
posthog-js in apps/tenant (D2, D3, D4, D5, D7, D8, D10).

1. Install posthog-js in the tenant workspace (exact version).

2. New src/instrumentation-client.ts (.ts, not .tsx). Initialise only
   when process.env.NEXT_PUBLIC_POSTHOG_KEY is non-empty:
   - api_host '/ingest', ui_host 'https://eu.posthog.com', defaults set
     to the newest date this version documents.
   - person_profiles 'identified_only'.
   - capture_exceptions true (errors).
   - autocapture on, with mask_all_text true and
     mask_all_element_attributes true (D8).
   - session_recording: maskAllInputs true, maskTextSelector '*',
     blockSelector '.ph-no-capture' (default; keep explicit).
   - tracing headers for the API host only (hostname of
     NEXT_PUBLIC_TENANT_API_URL), so PosthogContextMiddleware gets the
     distinct and session ids (D6). Check the exact option name in the
     installed version.
   - before_send: scrub D10 query params and /verify/<code> paths from
     $current_url, $referrer, $initial_current_url and any $set/$set_once
     url properties. Return the event (never drop $exception events).
   - register({ environment: NEXT_PUBLIC_KOWE_ENVIRONMENT,
     release: NEXT_PUBLIC_KOWE_RELEASE }).
   Export nothing; other code imports posthog from 'posthog-js'.

3. src/lib/analytics.ts: tiny wrapper used everywhere else.
   - isEnabled(), identifyFromMe(me: MeResponse), resetAnalytics(),
     track(event, props?), captureError(err, props?).
   - identifyFromMe: posthog.identify(me.id, { first_name,
     is_internal }) (no email, no last name; D5); register({ role });
     when me.tenant_slug exists: posthog.group('school', me.tenant_slug,
     { name: me.school_name }). is_internal = role === 'platform_admin'
     || tenant_slug === 'testacademy' (D11). Skip when me.id is missing.
   - All functions are no-ops when disabled and never throw.

4. auth-provider.tsx: call identifyFromMe inside applyMe, and
   resetAnalytics inside clearSession. Nothing else in the provider
   changes.

5. next.config.ts: rewrites for /ingest/static/:path* →
   https://eu-assets.i.posthog.com/static/:path*, /ingest/array/:path* →
   https://eu-assets.i.posthog.com/array/:path*, and /ingest/:path* →
   https://eu.i.posthog.com/:path*; skipTrailingSlashRedirect: true. Use
   the paths the current PostHog Next.js proxy doc lists if they differ.

6. Replay blocks (D10): add className "ph-no-capture" to the outermost
   element of each blocked page listed in D10 (only the ones that exist
   in this app; list them in your report).

7. Error boundaries: add src/app/global-error.tsx and an error.tsx in
   each route group ((auth), (parent), (staff)) that call
   captureError(error, { digest }) in an effect and render a plain
   Paper Brutalism fallback (Card + Button "Try again" calling reset).
   Turned-down intensity on staff and parent pages (DESIGN.md).

8. .env.example (tenant): NEXT_PUBLIC_POSTHOG_KEY, NEXT_PUBLIC_KOWE_
   ENVIRONMENT, NEXT_PUBLIC_KOWE_RELEASE, each commented, left empty.

No tests framework exists for the frontend; instead: npm run lint and
typecheck pass, and `npm run build -w @ems/tenant` succeeds with the key
empty AND with a dummy key.
```

**Verify:** run the tenant app with a real key in `.env.local`. In the browser network tab, requests go to `testacademy.localhost:3000/ingest/...`, not to `posthog.com`. Log in as admin: the person in PostHog has the user UUID as distinct id, `first_name` only, and the `school` group `testacademy`. Open a session replay: every bit of text shows as `***`, and `/2fa/setup` and `/teacher/marks` are blank blocks. Visit `/parents/signup?codes=ABC123` and check that the pageview URL has no `codes`. Log out: the next event is anonymous. Throw from a test button (remove afterwards): it appears in Error tracking, minified (source maps come in Prompt 6).

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 4 — API: server-side business events

```
Server-side product events (D4, D6, D8). All through
config.analytics.capture_on_commit unless noted. Property lists are
complete: send nothing else.

| Event | Hook | distinct_id | Properties |
|---|---|---|---|
| school_provisioned | platform_admin/services.py:278 provision_tenant | invited_by.id | slug; also group_identify_school(tenant) |
| staff_invite_accepted | the accept-invite view (find it; accounts/memberships) | the new user's id | role |
| parent_signed_up | memberships/views.py:514 ParentSignupConfirmView, on success | the new user's id | linked_count (codes redeemed at signup) |
| students_linked | academics/serializers.py:59 redeem_codes_for_parent | user.id | count (successful links only) |
| parent_invites_sent | communications/tasks.py:248 send_parent_invite, after sending | batch creator's id if stored, else school | per-channel sent and failed counts |
| invoices_generated | finance/services.py:502 and :612 | the actor if the function receives one; else add an optional actor kwarg from the view | term_id, invoice_count, scope ('class' or 'all') |
| payment_succeeded | finance/signals.py payment_confirmed_notification (same on_commit, same dedup) | the parent who initiated the checkout when known, else school | gateway ('paystack' or 'manual'), method, amount_ngn (float), is_partial |
| payment_reversed | finance/services.py:1415 reverse_manual_payment | reversed_by.id | amount_ngn |
| results_published | assessment/services.py:1123 publish_class_term_results (only when notify_ids is non-empty, next to the existing notification on_commit) | the publishing user (add an actor kwarg if missing) | class_level name, term_id, newly_published_count |
| attendance_marked | attendance/views.py:124 bulk_upsert, after save | request.user.id | date, record_count, changed_count |
| transcript_issued | assessment/transcripts.py:336 issue_transcript | actor.id | from_request (bool) |
| report_card_generated | the documents app's generate task (pdf queue), once per batch | school | count, failed_count |

Rules:
- Use the role from the actor's membership as a `role` property where
  an actor exists.
- No student ids, names, codes or tokens (D8). amount_ngn is allowed.
- If a hook doesn't match the table (moved, renamed, no actor
  available), stop and report instead of guessing.
- One helper per domain module is fine (e.g. finance/analytics.py) as
  long as they all call config.analytics.

Tests: one per event, asserting the capture mock got exactly the listed
properties and the school group, and that nothing is sent when the
surrounding transaction rolls back. payment_succeeded: once across
verify + webhook for the same payment (mirror
finance/test_notification_signals.py:186).
```

**Verify:** suite passes. On local with a token: provision a school, generate invoices, record a manual payment, publish a class, mark attendance. Each event appears once in Activity with the `school` group and no student data. In PostHog, **Data management → Events** lists all of them.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 5 — Tenant app: client-side events

```
A small set of browser events, via lib/analytics.ts track() (D8).

| Event | Where | Properties |
|---|---|---|
| report_card_downloaded | parent results and admin/teacher download buttons | as_role ('parent' / 'staff') |
| receipt_downloaded | parent fees and bursar/admin payment pages | as_role |
| fee_payment_started | parent/fees/pay, when Paystack checkout opens | invoice_count, amount_ngn |
| fee_payment_abandoned | parent/fees/pay, Paystack onClose without success | invoice_count |
| setup_step_opened | admin/setup checklist item click | step (the checklist key) |
| parent_invite_preview_opened | admin/setup/parents, before sending | channel |
| login_failed | login page on a 4xx from the token endpoint | reason ('credentials' / 'locked' / 'other') |
| twofa_failed | 2FA verify page on failure | — |

Find each call site and report the file:line. Do not add events for
anything Prompt 4 already captures on the server (e.g. payment success,
results published).

Also: React Query errors are caught, so autocapture never sees them.
In the QueryClient (components/providers.tsx) add a QueryCache and
MutationCache onError that calls captureError only for network errors
and 5xx (the API already reports its own 5xx with the same distinct id,
so tag these source: 'client' and keep them, they show what the user
saw). Skip 4xx.
```

**Verify:** lint, typecheck and build pass. Click through each flow locally and watch the events arrive with the `school` group and `role` super property. Stop the API and load a page: one client error per failed query, not one per retry.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 6 — Platform app, source maps, release tags, CI

```
1. apps/platform: same as Prompt 3 steps 1-5, 7, 8 (instrumentation,
   lib/analytics.ts, auth provider hooks, rewrites, error boundaries,
   env). Differences: no school group; every identified user is
   is_internal true; block /2fa/enroll and /2fa/setup from replay.
   Share code only if a shared workspace package already exists; if not,
   duplicate the two small files and say so.

2. Source maps for tenant and platform with @posthog/nextjs-config,
   wrapping the existing next.config.ts. Upload only when
   POSTHOG_PERSONAL_API_KEY (or the OIDC login the current docs
   describe for GitHub Actions; prefer it if available) and
   POSTHOG_PROJECT_ID are present, so local and CI-without-secrets
   builds still work. Release name = NEXT_PUBLIC_KOWE_RELEASE.
   Confirm .map files are NOT served by the standalone server after the
   build (delete them post-upload if the package doesn't).

3. Dockerfiles (tenant, platform): new OPTIONAL build args
   NEXT_PUBLIC_POSTHOG_KEY, NEXT_PUBLIC_KOWE_ENVIRONMENT,
   NEXT_PUBLIC_KOWE_RELEASE (from GIT_SHA). Do NOT add them to the
   required `test -n` list. The personal API key must reach the build as
   a BuildKit secret (RUN --mount=type=secret), never as a build arg or
   ENV, so it isn't in the image history.

4. deploy.yml:
   - build args: NEXT_PUBLIC_POSTHOG_KEY from vars.NEXT_PUBLIC_POSTHOG_KEY,
     NEXT_PUBLIC_KOWE_ENVIRONMENT from the resolved environment
     ('production' / 'staging'), NEXT_PUBLIC_KOWE_RELEASE from the sha.
   - secrets: pass POSTHOG_PERSONAL_API_KEY as a docker/build-push-action
     secret; POSTHOG_PROJECT_ID from vars.
   - API: KOWE_ENVIRONMENT and POSTHOG_PROJECT_TOKEN are Dokploy env
     vars, not build args; add them to EMS-api/DEPLOYMENT.md and
     .env.production.example instead.
   - ci.yml: builds without any PostHog values; nothing changes there
     except confirming it still passes.
```

**Verify:** `docker build` of tenant without the key and without the secret succeeds. With both, the build log shows the source-map upload, and `curl https://<staging tenant host>/_next/static/chunks/<any>.js.map` returns 404. A thrown test error on staging shows original file names and line numbers in Error tracking, tagged with the commit sha.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 7 — Marketing site

```
Web analytics on apps/marketing (D7, D12).

1. posthog-js with instrumentation-client.ts as in Prompt 3, but:
   person_profiles 'identified_only', no identify, session recording
   disabled (disable_session_recording: true), capture_exceptions on,
   environment 'production'. Init only when NEXT_PUBLIC_POSTHOG_KEY is
   set (it is a static export, so it is baked in at build time).
   api_host '/ingest'.

2. The site is a static export served by Workers static assets, so
   Next rewrites don't apply. Add a minimal Worker script
   (src/worker.ts) and point wrangler.jsonc "main" at it, with
   "assets.binding": "ASSETS" and "run_worker_first" limited to
   ["/ingest/*"] so every other request still goes straight to the
   static assets. The script proxies /ingest/static/* and /ingest/array/*
   to eu-assets.i.posthog.com and everything else under /ingest to
   eu.i.posthog.com, forwarding method, body and headers (drop the
   Cookie header) and passing the client IP in X-Forwarded-For.
   Check the current Cloudflare docs for run_worker_first syntax.

3. One custom event: waitlist_cta_clicked { location } on every link to
   NEXT_PUBLIC_TALLY_FORM_URL, plus whatsapp_cta_clicked on the
   WhatsApp link.

4. deploy.yml marketing job: add NEXT_PUBLIC_POSTHOG_KEY from vars.
```

**Verify:** `npm run build:marketing` then `npx wrangler dev` from `apps/marketing`: pages load, `/ingest/...` calls return 200, and a pageview appears in PostHog **Web analytics**. With an ad blocker on, events still arrive.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 8 — Parent notice and opt-out

```
Analytics notice and opt-out for parents (D2). Not legal advice; the
wording is a starting point for the privacy policy.

1. Parent signup (/(auth)/parents/signup): one line under the submit
   button: "Kowe records how the app is used, with all personal details
   hidden, to fix problems and improve it. You can turn this off in
   Account." Link "privacy" to the marketing privacy page if one exists;
   if not, report it as missing.

2. /(parent)/parent/account: a toggle "Help improve Kowe" (on by
   default). Off → posthog.opt_out_capturing() (stops events and
   replay); on → opt_in_capturing(). Read the current state from
   posthog.has_opted_out_capturing(). Hidden when analytics is disabled.

3. Same toggle on /(staff)/profile.

4. Server events (Prompt 4) don't depend on this toggle; they record
   school operations, not browsing. Note that in a comment next to the
   toggle.
```

**Verify:** turn the toggle off, navigate: no new requests to `/ingest`. Reload: still off. Turn on: events resume.

**Built as:** _(fill in after the prompt runs)_

---

## Prompt 9 — Docs and changelog

```
1. EMS-api/DEPLOYMENT.md: PostHog env vars per app (API:
   POSTHOG_PROJECT_TOKEN, POSTHOG_HOST, KOWE_ENVIRONMENT; frontends:
   build-time vars), the GitHub variables/secrets added, and "how to
   turn PostHog off" (empty token + redeploy).
2. New EMS-frontend/docs/analytics.md: the event catalogue (server and
   client tables from Prompts 4, 5, 7 with the file each fires from),
   the D8 rule in one paragraph, and how to add a new event.
3. CHANGELOG.md in EMS-api and EMS-frontend.
4. DEPLOYMENT_CHANGES.md: remove Sentry mentions, add PostHog.
5. Fill in each "Built as" section of this playbook.
```

**Verify:** `grep -ri sentry` over the repo returns only CHANGELOG history and old playbooks.

---

# Part B — PostHog and GitHub setup (manual; Claude can do P1, P5 and P6 through the PostHog connector on request)

## P1 — Project settings (before anything is deployed)

- Rename the project to **Kowe**. Timezone **Africa/Lagos**.
- **Session replay:** turn recording on. Privacy: mask all inputs, mask all text, mask images. URL blocklist: the D10 paths. Retention: 30 days.
- **Error tracking:** turn on exception autocapture.
- **Authorized URLs / web app URLs:** `https://*.kowe.app`, `https://platform.kowe.app`, `https://kowe.app`, and the staging equivalents.
- **Test account filter:** exclude `is_internal = true` and the `school` group key `testacademy`; make it the default for new insights.
- Keep "Discard client IP data" on (already on).
- **Group analytics:** confirm the `school` group type appears after the first tenant event. Name its singular/plural "School/Schools".

## P2 — GitHub

- Environment **variables** (production and staging): `NEXT_PUBLIC_POSTHOG_KEY` (the project token), `POSTHOG_PROJECT_ID` = `388270`.
- Environment **secret**: `POSTHOG_PERSONAL_API_KEY`, scoped to `error_tracking:write` only (skip if Prompt 6 used OIDC).

## P3 — Dokploy

- `api`, `worker`, `pdf-worker`: `POSTHOG_PROJECT_TOKEN`, `POSTHOG_HOST=https://eu.i.posthog.com`, `KOWE_ENVIRONMENT=staging|production`. Remove `SENTRY_DSN` and `SENTRY_ENVIRONMENT`.

## P4 — Privacy policy

- Add PostHog (EU, session replay with masking, error tracking) as a processor in the privacy policy, with the opt-out location. Note the cross-border transfer for NDPA.

## P5 — Alerts

- Error tracking alert: **new issue** and **issue reopened** → email (and Slack if you add it), filtered to `environment = production`.
- Spike alert on any issue.

## P6 — Starter dashboards (after a week of staging data)

- **Schools:** weekly active schools (unique `school` groups with any event), schools by last activity, new schools.
- **Onboarding funnel** (per school): `school_provisioned` → `setup_step_opened` → `parent_invites_sent` → `parent_signed_up` → `students_linked`.
- **Fees:** `invoices_generated` → `fee_payment_started` → `payment_succeeded`; amount by gateway; abandonment rate.
- **Results:** `results_published` → `report_card_downloaded` by parents.
- **Health:** error issues by app, `login_failed` and `twofa_failed` trends.

---

## Verification checklist (staging, then production)

- [ ] Local dev with no PostHog values: no requests to `/ingest` and no PostHog calls from the API.
- [ ] Browser calls go to `/ingest` on the school host; no requests to `*.posthog.com` from the page.
- [ ] Logged-in staff and parent: distinct id is the user UUID; person has no email; `school` group set; `role` on events.
- [ ] Logout → next events anonymous.
- [ ] Replay: all text masked; D10 pages are blank blocks; the 2FA QR code never appears.
- [ ] No `token`, `code`, `codes` or verification codes in any captured URL (search Activity for `codes=`).
- [ ] API 500 → Error tracking issue linked to the same person and session replay.
- [ ] Failing Celery task on `pdf-worker` → one issue with `task` and `schema_name`.
- [ ] Frontend error shows original source lines (source maps) and the commit sha.
- [ ] Each Prompt 4 event fires once per action, with the `school` group and no child data.
- [ ] Parent opt-out stops all browser capture and survives reload.
- [ ] Marketing pageviews arrive with an ad blocker on; no person profiles are created for visitors.
- [ ] Staging events have `environment = staging`; production dashboards exclude them.
- [ ] No Sentry package, setting or env var left in the API or Dokploy.

## After completing this playbook

- [ ] API suite passes; tenant, platform and marketing lint, typecheck and build are clean; CI green on `staging`.
- [ ] CLAUDE.md: "Stack" gains PostHog (analytics, error tracking, replay; EU); "Current state" notes the PostHog playbook is built; Sentry removed.
- [ ] Review the first week of replays for anything unmasked; fix with `ph-no-capture` and add the page to D10.
