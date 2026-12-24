# EMS PostHog — Coding Agent Prompt Playbook (analytics, error tracking, session replay)

**Purpose:** Add PostHog to Kowe for three jobs: product analytics (what schools and parents actually do), error tracking (replacing Sentry on the API, new on the frontends), and session replay (fully masked). Every event is tied to a user and to a **school**, so "active schools" and per-school funnels work from day one.

**Two parts:**
- **Part A (Prompts 1–9):** code changes, run with Cursor / Claude Code.
- **Part B (Steps P1–P6):** PostHog project settings, GitHub variables, dashboards and alerts. P1 must be done **before** Prompt 1 is deployed anywhere; the rest after Part A is on staging.

**PostHog project:** "Default project" (id `388270`), **EU cloud** (`https://eu.i.posthog.com`, app at `https://eu.posthog.com`). It was empty when this playbook was written.

**Out of scope (later):** feature flags and experiments, surveys, LLM analytics, the data warehouse, PostHog logs.

**Written against the code as of 2026-12-07, re-checked 2026-12-10 against `staging` at `3afa3cc`** (after the deployment and pagination playbooks). Every "existing" reference below was checked against the code; re-check if the code has moved on.

**Branch:** Part A runs on `feat/posthog`, cut from `staging` at `3afa3cc` (2026-12-10). Open its PR against `staging`.

**If a decision changes, change it here first, then everywhere below.**

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Sentry (API) | `config/settings/production.py:7-9, 137-150`; `SENTRY_DSN` in `config/settings/base.py:324`; `sentry-sdk==2.68.1` in `requirements.txt:17`; `.env.example:29, 156`; `.env.production.example:156-158`; `README.md:153` | Production only, skipped when the DSN is empty. Django + Celery integrations, `send_default_pii=False`, `release=KOWE_RELEASE`. **Removed in Prompt 2.** |
| Release id | `KOWE_RELEASE` (`base.py:327`, default `dev`), set from `GIT_SHA` in `EMS-api/Dockerfile:60` | Reuse for PostHog's release tag on the API. The frontends have no release value yet. |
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
| Marketing | `apps/marketing` — `output: "export"` (static), Workers static assets (`wrangler.jsonc`), **built and deployed by Cloudflare Workers Builds**, not `deploy.yml` (`DEPLOYMENT.md` → "Marketing site") | **Next rewrites don't work with a static export.** The proxy for marketing needs a small Worker script (Prompt 7). Build variables are set in the Cloudflare dashboard, not GitHub. |
| Tenant middleware | `apps/tenant/src/middleware.ts` | Matcher skips `_next/static`, `_next/image` and paths with a dot. `/ingest/...` paths will pass through it; it only adds a header, so that's harmless. |
| Error boundaries | — | **None exist** in either app (no `error.tsx`, no `global-error.tsx`). |
| Frontend images | `apps/{tenant,platform}/Dockerfile` | `NEXT_PUBLIC_*` are build args, and the build **fails if a required one is empty** (`tenant/Dockerfile:45-48`). PostHog values must stay **optional**. |
| Deploy workflow | `.github/workflows/deploy.yml` | Build args come from GitHub Environment **variables** (`vars.*`, lines 75-103); `GIT_SHA` is passed (line 92). Builds api, tenant and platform only; marketing is not in this workflow. |
| Business events (server) | see the Prompt 4 table | Every hook below was located in the code. |
| Tests | `config/settings/test.py` (SQLite, Celery `memory://`) | Run with `.venv/bin/python -m pytest -q -p no:cacheprovider`. PostHog must be fully off in tests. |

---

## Decisions (settled in conversation 2026-12-07; change here first, then everywhere below)

**D1 — One tool for errors.** PostHog error tracking replaces Sentry on the API (Django and Celery) and is added to the tenant and platform apps. `sentry-sdk` is removed. Celery task failures are captured explicitly (D9), because PostHog's backend error tracking is thinner than Sentry's there.

**D2 — Session replay everywhere, fully masked.** Replay is on for the tenant app (staff **and** parent areas) and the platform app, not on marketing. All inputs and **all text** are masked in the browser (`maskAllInputs: true`, `maskTextSelector: '*'`), and images are blocked on the pages listed in D10. Masking is also turned on in the PostHog project settings (P1) as a second layer. **Changed 2026-12-24: everyone is asked first and nothing runs without a yes** (see Prompt 8).

**D3 — One project, environment property, off when unconfigured.**
- One PostHog project for staging and production. Every event carries `environment` (`production` | `staging`). Dashboards filter on `environment = production`.
- Frontend: PostHog initialises **only** when `NEXT_PUBLIC_POSTHOG_KEY` is non-empty. Backend: only when `POSTHOG_PROJECT_TOKEN` is non-empty. Local dev and tests send nothing.
- The project token (`phc_...`) is public by design; it goes in GitHub **variables**, not secrets. The personal API key for source maps is a **secret**.

**D4 — `school` group.** Group type `school`, key = tenant slug (`tenant_slug_for`), group properties `name`, `created_at`, `schema`. Every event fired inside a tenant (browser or server) carries the group. Platform-app and public-schema events carry no group.

**D5 — Identity.**
- `distinct_id` = `User.id` (UUID string). Never email or phone.
- Person properties: `first_name`, `email` (the signed-in account's email, so someone who got stuck can be reached), `is_platform_admin`, `is_internal` (D11). **No phone, no last name.** `email` is set on every `posthog.identify` in the tenant and platform apps, including session restore (`applyMe` → `identifyFromMe`). An opted-out browser does not send it: posthog-js drops the capture when capturing is off. The API has no person `identify` or `set` (only `group_identify` for the school). This does not allow a child's or another guardian's email on an event (D8). Amended 2026-12-15 for the feedback loop.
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

**D9 — Celery.** Use the Python SDK's Celery integration (`posthog.integrations.celery.PosthogCeleryIntegration`, present in 8.x) with lifecycle events off. It captures final failures and carries context from the web request to the worker. Kowe adds `schema_name` and the `school` group to each task's context. Both workers flush on shutdown.

**D10 — Replay and URL privacy.**
- Pages **blocked from replay** (URL blocklist in P1 **and** `ph-no-capture` on the page root):
  - `/2fa/enroll`, `/2fa/setup` (tenant and platform) — the QR code contains the TOTP secret.
  - `/teacher/marks`, `/teacher/remarks`, `/teacher/broadsheet`, `/admin/results`, `/admin/transcripts`, `/parent/results`, `/admin/students/import`, `/admin/staff/import`.
- **Query strings scrubbed with an allowlist** (changed 2026-12-10 from a denylist). List pages put search text in `?q=`, which can be a student's name, so only these params survive in `$current_url`, `$referrer`, the `$initial_*` / `$prev_pageview_*` URL properties and replay network URLs: `page` (and prefixed `mpage` etc.), `term`, `status`, `role`, `tab`, `ordering`, `utm_*`. Everything else (`token`, `code`, `codes`, `uid`, `reference`, `trxref`, `q`, ...) is dropped, along with the `#hash`.
- **Path segments scrubbed:** `/verify/<code>` → `/verify/:code`.
- **Replay attributes:** `href`, `src` and `action` lose their whole query string (signed R2 links), and `title`, `alt`, `aria-label`, `placeholder`, `value`, `download` and `data-*` are masked.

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

5. CORS: CORS_ALLOW_HEADERS gains 'x-posthog-distinct-id', 'x-posthog-session-id'
   and 'x-posthog-window-id' (lowercase, like x-tenant-slug). posthog-js sends
   all three; a missing one makes the browser block every API call.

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

**Built as (2026-12-10, branch `feat/posthog`):** as specified, plus:
- `posthog==8.15.6`. The global module client is configured in `config.analytics.init_posthog()`, called from `PlatformAdminConfig.ready()` (`platform_admin` is shared, so web, workers and `manage.py` all load it). `POSTHOG_MW_CLIENT` stays unset. When disabled, `posthog.disabled = True`. `capture_exception_code_variables = False` on purpose: local variables can hold student data (D8). `project_root = BASE_DIR`.
- **D6 refined:** with no `distinct_id`, `capture()` first uses the request's PostHog context id (from the browser's tracing header), then `school:<slug>` with `process_person_profile: False`, then `kowe-api` on the public schema.
- **Middleware:** `PosthogContextMiddleware` sits right after `CorsMiddleware`, so after `HeaderTenantMiddleware`. The SDK context has no groups API, so `POSTHOG_MW_EXTRA_PROPERTIES` tags `$groups: {'school': slug}`, which the SDK merges with a capture's own `groups`. `POSTHOG_MW_PROPERTIES_MAP` drops the `email` tag the middleware adds for session-authenticated users (Django admin). `POSTHOG_MW_CAPTURE_EXCEPTIONS = POSTHOG_ENABLED`.
- **Callbacks:** the three middleware callbacks live in `config/analytics.py`, which `base.py` imports. That module imports no models at import time.
- **Slug cache:** slugs are cached per process (`_slug_cache`, schema → slug), so a request costs no extra Domain query. Renaming a school's primary domain needs a restart to show up.
- **DRF:** `REST_FRAMEWORK['EXCEPTION_HANDLER'] = 'posthog.integrations.drf.exception_handler'` (5xx only).
- **Not done yet:** Sentry is still installed; Prompt 2 removes it. `.env` examples carry both for now.
- **Tests:** `config/test_analytics.py` has 21 tests. Suite: 757 passed.
- **Live check:** a smoke event sent with the real token was accepted by `eu.i.posthog.com` (`ok=1`).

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

**Built as (2026-12-10):** as specified, plus:
- **Sentry removed** from `requirements.txt`, `production.py`, `base.py`, both `.env` examples, `README.md` (now a PostHog paragraph), a `Dockerfile` comment and an `academics/school_profile.py` comment. Remaining hits are history only (CHANGELOG, older playbooks, the PRD), plus `DEPLOYMENT_CHANGES.md`, which Prompt 9 updates.
- **Celery (D9):** uses PostHog's own `PosthogCeleryIntegration(capture_task_lifecycle_events=False)`, instrumented in `init_posthog()` in **every** process. Publishing from a web request is what forwards the browser's distinct id to the worker.
  - It captures on final failure only; a retry fires `task_retry`, which sends nothing with lifecycle events off.
  - Our own `task_prerun` handler, connected after the integration's, tags `schema_name` and `$groups` inside the task's context. It finds `schema_name` by keyword or position via the task signature, and maps it to a slug with one public-schema query, cached.
  - Task name and queue arrive as the integration's `celery_task_name` and `celery_queue`, not `task` / `queue`.
  - The integration flushes on `worker_process_shutdown` and at exit. The SDK rebuilds its sender thread after fork, so no `worker_process_init` hook is needed.
- **Logging:** the SDK has no logging handler, so `config.analytics.PostHogErrorHandler` (level ERROR) is on the root logger.
  - It sends only records that carry an exception, with `logger` and the **unformatted** message template (log arguments can hold emails or phone numbers).
  - It skips loggers captured elsewhere (`django.request`, `django.server`, `celery.app.trace`) and PostHog's own loggers. That covers all 36 `logger.exception` sites without touching them.
- **Management commands:** `enable_exception_autocapture` was **verified** live. An uncaught exception in a `django.setup()` script was sent and flushed at exit (`ok=2`, together with a logged exception). The gunicorn master runs no app code (no `--preload`), so there is nothing to capture there.
- **Test gotcha:** class-level `@override_settings` is silently ignored on `TenantTestCase` (its `setUpClass` skips Django's hook). Override settings in `setUp` or on methods.
- **Tests:** `config/test_error_tracking.py` has 15 tests: Django and DRF 5xx captured once with the header distinct id and school, 400 not captured, nothing when off, Celery failure tags, no lifecycle events, the log handler rules, production settings importing without `sentry_sdk`. Suite: 772 passed.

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
     is_internal }) (no last name; D5). Amended 2026-12-15: also `email`
     (see D5). register({ role });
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

**Verify:** run the tenant app with a real key in `.env.local`. In the browser network tab, requests go to `testacademy.localhost:3000/ingest/...`, not to `posthog.com`. Log in as admin: the person in PostHog has the user UUID as distinct id, `first_name` and `email`, and the `school` group `testacademy`. Open a session replay: every bit of text shows as `***`, and `/2fa/setup` and `/teacher/marks` are blank blocks. Visit `/parents/signup?codes=ABC123` and check that the pageview URL has no `codes`. Log out: the next event is anonymous. Throw from a test button (remove afterwards): it appears in Error tracking, minified (source maps come in Prompt 6).

**Built as (2026-12-10):** as specified, plus:
- **SDK:** `posthog-js@1.458.5` (exact), `defaults: '2026-08-30'` (newest in this version). The option is `tracing_headers` (the `__add_tracing_headers` name is deprecated), set to the API hostname from `NEXT_PUBLIC_TENANT_API_URL`.
- **Extra replay settings:** `maskAttributeFn` (D10), `recordHeaders` / `recordBody` / `captureJsonLd` false, and `maskCapturedNetworkRequestFn` scrubbing request URLs.
- **`src/lib/analytics.ts`:** exports `POSTHOG_KEY`, `isAnalyticsEnabled`, `apiHostname`, `scrubUrl`, `scrubEvent`, `maskReplayAttribute`, `identifyFromMe`, `resetAnalytics`, `track` and `captureError`.
  - `identifyFromMe` sets `first_name`, `email`, `is_platform_admin` and `is_internal` on the person, registers `role`, and calls `posthog.group('school', slug, { name })`. (`email` added 2026-12-15; see D5.)
  - It runs on every `applyMe` (login, reload, profile save). `resetAnalytics` runs in `clearSession`.
- **Replay blocks:** a `NoReplay` wrapper (`components/analytics/no-replay.tsx`, `ph-no-capture contents`, so it adds no layout) is applied through a one-line segment `layout.tsx` in each blocked route. That avoids editing pages with several return paths.
  - Blocked routes: `2fa/setup`, `teacher/marks`, `teacher/remarks`, `teacher/broadsheet`, `admin/results`, `admin/transcripts`, `parent/results`, `admin/students/import`, `admin/staff/import`.
  - `2fa/enroll` only redirects to `2fa/setup`, so it has no layout.
- **Error boundaries:** `app/global-error.tsx` (plain markup with tokens; it can't use providers) and `error.tsx` in `(auth)` (full screen), `(staff)` and `(parent)`, sharing `components/analytics/route-error.tsx` (EmptyState, "Try again" and "Reload page").
- **Proxy:** `next.config.ts` rewrites `/ingest/static`, `/ingest/array` and `/ingest` to EU, with `skipTrailingSlashRedirect: true`. Side effect: Next no longer redirects `/path/` to `/path` anywhere in the tenant app.
- **Env:** `.env.local.example` gained `NEXT_PUBLIC_POSTHOG_KEY`, `NEXT_PUBLIC_KOWE_ENVIRONMENT` and `NEXT_PUBLIC_KOWE_RELEASE`.
- **Checks:** typecheck clean; lint 0 errors (5 existing warnings in other files); `next build` passes with the key empty and with a dummy key (inlined in `main` chunks).
- **Live:** through the dev server, `/ingest/static/array.js` and `POST /ingest/flags/` returned 200 from PostHog EU.
- **Not yet verified in a browser** (the Chrome extension was not connected): identify/group, replay masking, URL scrubbing on real events, logout reset, error boundaries.
  - Admin login needs TOTP, so that part needs you or a non-2FA test account.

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
| parent_signed_up | memberships/views.py:536 ParentSignupConfirmView, on success | the new user's id | linked_count (codes redeemed at signup) |
| students_linked | academics/serializers.py:59 redeem_codes_for_parent | user.id | count (successful links only) |
| parent_invites_sent | communications/parent_invites.py queue_invites, once per send the admin starts (decided 2026-12-10: not per delivered message) | sent_by.id | whatsapp_count, email_count (messages), student_count |
| invoices_generated | finance/services.py:505 and :615 | the actor if the function receives one; else add an optional actor kwarg from the view | term_id, invoice_count, scope ('class' or 'all') |
| payment_succeeded | finance/signals.py:73 payment_confirmed_notification (same on_commit, same dedup) | the parent who initiated the checkout when known, else school | gateway ('paystack' or 'manual'), method, amount_ngn (float), is_partial |
| payment_reversed | finance/services.py:1418 reverse_manual_payment | reversed_by.id | amount_ngn |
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

**Built as:** (2026-12-10; live check against PostHog not yet run)
- New helpers in `config/analytics.py`:
  - `capture_actor_on_commit(event, *, actor, properties, request=None, role=None, groups=...)` sets `distinct_id` to the actor's id and adds `role`.
  - `actor_role(actor, request)` gets the role from `request.membership`, or else with one query. It returns None on the public schema.
  - `SCHOOL` is a sentinel `distinct_id` for school-owned events. It always sends `school:<slug>` without a person profile, even when a browser id is set in the request context (which the Celery integration carries).
- Test helper `config/analytics_testing.py` (`AnalyticsCaptureMixin`) is used by the tests in `<app>/test_analytics_events.py` for finance, memberships, assessment, attendance and platform_admin.
- **Where the hooks differ from the table:**
  - `invoices_generated` fires in `InvoiceGenerateView`, not in the services. "All classes" runs the class function once per class, so firing there would send several events for one action. No `actor` argument was needed.
  - `staff_invite_accepted` and `parent_signed_up` fire in their views (`memberships/views.py`).
  - `students_linked` also fires from the single-code redeem on the parent dashboard (`LinkingCodeRedeemSerializer.save`) with `count: 1`, not only from signup codes. On signup, both `parent_signed_up` and `students_linked` are sent.
  - `payment_succeeded`: the `distinct_id` is the parent (`initiated_by`) for Paystack and the bursar (`recorded_by`) for manual receipts. It falls back to the school only when neither is set. `method` is null for Paystack. A carried-over credit (`gateway='credit'`) sends nothing because it isn't new money. `is_partial` is computed inside the payment transaction.
  - `results_published`: `publish_class_term_results` gained `actor=None`. The publish view passes `serializer.save(actor=request.user)`. The `class_level` property is the class name.
  - `school_provisioned` runs on the public schema, so it names the group explicitly (`{'school': slug}`) and has no `role`. It also calls `group_identify_school`.
  - `report_card_generated` sends one event per task attempt. A storage failure counts in `failed_count` only when the task gives up, and render failures count straight away, so the totals add up across retries. An attempt that stored nothing and failed nothing sends no event.
  - `attendance_marked` is sent only when at least one row succeeded. `changed_count` counts rows that were created or changed.
- **`parent_invites_sent`** fires once per send, in `queue_invites` (decided 2026-12-10). `send_parent_invite` delivers one message to one guardian, so it has no per-channel totals. The properties are the number of WhatsApp and email messages queued, plus `student_count`. Delivery failures are not sent to PostHog; they show on `/admin/setup/parents`. Nothing is sent when no message was queued.
- 805 tests pass after `parent_invites_sent`.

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

**Built as:** (2026-12-10; paths are under `EMS-frontend/apps/tenant/src`)
- `report_card_downloaded`: `lib/api/assessment.ts:332`, in `reportCardPdf` after a successful fetch. That one function serves all four buttons: `parent/results/page.tsx:93`, `admin/results/page.tsx:251`, `admin/students/[id]/page.tsx:108` and `teacher/remarks/page.tsx:43`. `as_role` comes from the stored role.
- `receipt_downloaded`: `lib/api/finance.ts:292`, in `receiptPdf`. This covers every `ReceiptButton` (parent fees and fee result pages, `PaymentsTable`, bursar manual payments). `as_role` is 'parent' on the parent-only `mine` route and 'staff' otherwise.
- **`fee_payment_started` / `fee_payment_abandoned` differ from the table.** Paystack checkout here is a full-page redirect (`window.location.assign(authorization_url)`), not the popup, so there is no `onClose`.
  - Started: `parent/fees/pay/page.tsx:109`, just before the redirect. It sends `invoice_count` and `amount_ngn` (the amount charged, so a part payment sends the part). It also leaves `{invoice_count}` in sessionStorage.
  - Abandoned: `parent/fees/result/page.tsx:49`, when verify answers 4xx after Paystack sends the parent back. This covers a cancelled checkout and a failed charge. It fires only if the pay page left the sessionStorage entry, which it reads once, so a reload or an old link doesn't count again. A success clears the entry without an event, because the server sends `payment_succeeded`. Helpers: `trackCheckoutStarted` and `trackCheckoutReturned` in `lib/analytics.ts`.
- `setup_step_opened`: `admin/setup/page.tsx:135`, `onClick` on each step's link, with `step` set to `step.key`.
- `parent_invite_preview_opened`: `admin/setup/parents/page.tsx:285`, on preview success. Several channels can be ticked, so `channel` is the sorted list joined with `+`, e.g. `email+whatsapp`.
- `login_failed`: `(auth)/login/page.tsx:88`. `reason` is 'locked' on 429 (the API's per-account lockout raises `Throttled`), 'credentials' on 400 or 401, and 'other' on any other 4xx.
- `twofa_failed`: `(auth)/2fa/verify/page.tsx:75`, on any 4xx.
- React Query: `components/providers.tsx` adds a `QueryCache` and a `MutationCache` with `onError`. It reports API 5xx (`status`) and network failures (a fetch `TypeError`, sent as `status: 0`) with `source: 'client'` and `kind` ('query' or 'mutation'). It skips 4xx and aborted requests. `onError` runs once after the retry.
- Checked live on the dev server: `login_failed` arrived in PostHog with `reason: credentials`, and `report_card_downloaded` was sent from teacher Remarks. Not checked: the other flows, and the "stop the API" check.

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

**Built as:**

- **Platform app** (no shared package exists, so these are copies of the tenant files, each saying so in its header): `src/instrumentation-client.ts`, `src/lib/analytics.ts`, `components/analytics/no-replay.tsx` and `route-error.tsx`, `app/global-error.tsx`, `app/error.tsx` (full screen, for login/2fa/password) and `app/(app)/error.tsx`. `identifyFromMe` sets `email`, `is_platform_admin` and `is_internal` true and sends no group. `lib/auth/auth-provider.tsx` calls it in `applyMe` and `resetAnalytics()` in `clearSession`. `/2fa/enroll` and `/2fa/setup` get a `NoReplay` layout. `next.config.ts` has the same `/ingest` rewrites and `skipTrailingSlashRedirect`. `posthog-js` 1.458.5 is pinned, and `.env.local.example` has the three `NEXT_PUBLIC_*` vars.
- **Source maps:** `@posthog/nextjs-config` 1.14.0 in both apps. `next.config.ts` wraps with `withPostHogConfig` only when `POSTHOG_PERSONAL_API_KEY` and `POSTHOG_PROJECT_ID` are both set; otherwise it exports the plain config. Release names are `kowe-tenant` / `kowe-platform`, the version is `NEXT_PUBLIC_KOWE_RELEASE`, the host is `https://eu.posthog.com`. `deleteAfterUpload: true` removes every `.map` (and the `sourceMappingURL` comment) after the upload, and also when the upload fails. `failOnError: false`, so a bad key or a PostHog outage logs a warning instead of failing the deploy. Checked locally: a build with a fake key finishes, leaves 0 `.map` files and 0 `sourceMappingURL` references under `.next`.
- **Deviation, OIDC:** not used. hog's OIDC login reads the job's token from the Actions runner, which a `docker build` step can't see, so the build uses the personal API key (scope `error_tracking:write` only) as a BuildKit secret.
- **Dockerfiles:** optional args `NEXT_PUBLIC_POSTHOG_KEY`, `NEXT_PUBLIC_KOWE_ENVIRONMENT`, `NEXT_PUBLIC_KOWE_RELEASE`, `POSTHOG_PROJECT_ID`, all default empty and not in the `test -n` list. The build step is `RUN --mount=type=secret,id=posthog_personal_api_key,required=false`, reading the key into that one command's environment only. The hog CLI arrives through npm optional dependencies (`@posthog/hog-linux-x64`), so `npm ci` in the image has it.
- **deploy.yml:** for tenant and platform, the build args add `NEXT_PUBLIC_POSTHOG_KEY` (`vars`), `NEXT_PUBLIC_KOWE_ENVIRONMENT` (the resolved environment), `NEXT_PUBLIC_KOWE_RELEASE` (the 7-char sha) and `POSTHOG_PROJECT_ID` (`vars`). `secrets: posthog_personal_api_key=${{ secrets.POSTHOG_PERSONAL_API_KEY }}` on build-push-action (the api Dockerfile has no mount, so it ignores it). `ci.yml` is unchanged.
- **Docs:** `DEPLOYMENT.md` lists the two new variables, the secret, and the API's Dokploy vars (`POSTHOG_PROJECT_TOKEN`, `POSTHOG_HOST`, `KOWE_ENVIRONMENT`). `.env.production.example` already had them from Prompt 1.
- **BuildKit now required** for the two frontend images, because of `RUN --mount`. CI (buildx) and Docker Desktop have it. This WSL machine has only the legacy builder, so the "build without key or secret" check ran as plain `next build` here (passes, no `.map` files), not as `docker build`; the first CI run covers it. The legacy builder got as far as the `--mount` step and stopped there.
- **Not yet verified:** the real upload with a valid key, the staging 404 on `.js.map`, and a de-minified stack trace. Those need the staging deploy (Part B).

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

4. The marketing site is built by Cloudflare Workers Builds, not
   deploy.yml. Add NEXT_PUBLIC_POSTHOG_KEY to the build-variables table
   in EMS-api/DEPLOYMENT.md ("Marketing site" section); the value itself
   is set in the Cloudflare dashboard (Part B, P2). Do not add a
   marketing job to deploy.yml.
```

**Verify:** `npm run build:marketing` then `npx wrangler dev` from `apps/marketing`: pages load, `/ingest/...` calls return 200, and a pageview appears in PostHog **Web analytics**. With an ad blocker on, events still arrive. After merge, the Workers Builds log for `kowe-ems` shows the new build and the live site sends events.

**Built as:**

- `apps/marketing/src/instrumentation-client.ts`: init only when `NEXT_PUBLIC_POSTHOG_KEY` is set; `api_host: '/ingest'`, `person_profiles: 'identified_only'`, `disable_session_recording`, `disable_surveys`, `capture_exceptions`. No identify. Registers `environment` (`NEXT_PUBLIC_KOWE_ENVIRONMENT`, default `production`) and `app: 'marketing'`. `posthog-js` 1.458.5 pinned; `NEXT_PUBLIC_POSTHOG_KEY` added to `.env.example`.
- `apps/marketing/src/worker.ts`: `/ingest/static/*` and `/ingest/array/*` go to `eu-assets.i.posthog.com`, the rest to `eu.i.posthog.com`. It forwards method, body and headers, drops `Cookie`, sets `X-Forwarded-For` from `CF-Connecting-IP`, and also strips `Set-Cookie` from the response. Any other path falls through to `env.ASSETS`. `wrangler.jsonc`: `main`, `assets.binding: "ASSETS"`, `assets.run_worker_first: ["/ingest/*"]` (array syntax checked against the current Cloudflare docs; needs wrangler 4.20+).
- **Deviation, CTA events:** no link points at the Tally URL. The waitlist is a Tally iframe embed, and the CTAs are `#waitlist` anchors, so `waitlist_cta_clicked` is on those: `location` `nav` and `hero` (`WaitlistButton` gained a required `location` prop). `whatsapp_cta_clicked` is on both WhatsApp links: `footer` and `waitlist`. `page.tsx` stays a server component: the links carry `data-ph-event` / `data-ph-location`, and one delegated click listener in `instrumentation-client.ts` sends them.
- `DEPLOYMENT.md` "Marketing site": `NEXT_PUBLIC_POSTHOG_KEY` in the build-variables table, plus a note on the `/ingest` Worker and on preview builds reporting as production. No `deploy.yml` change. `.wrangler/` added to `EMS-frontend/.gitignore`.
- **Verified locally:** with the dev key, `next build` then `wrangler dev` on 8788. `/` returns 200, an unknown path returns 404, and `/ingest/array/.../config.js`, `/ingest/static/...` and `POST /ingest/i/v0/e/` return 200 with no `Set-Cookie`. In Chrome with the ad blocker on, every PostHog request went to `/ingest` (none to posthog.com), and PostHog received `$pageview`, `$autocapture` and `waitlist_cta_clicked { location: hero }` (`environment=development`, `app=marketing`). The ad blocker still blocks the lazy-loaded `dead-clicks-autocapture.js` by filename, which loses only dead-click detection. The WhatsApp CTAs weren't clicked: the local build had no number set, so they don't render.
- **Not yet verified:** the Workers Builds deploy and live events from `kowe.app` (after merge, Part B P2).

---

## Prompt 8 — Parent notice and opt-out

> **Replaced on 2026-12-24 by opt-in for everyone** (NDPC GAID 2025, Art. 7 and
> 19). The current behaviour is in `EMS-frontend/docs/analytics.md`, "Consent
> comes first". The rest of this section is history. One line of it was wrong:
> `posthog.reset()` on sign-out does clear the stored opt-out, so analytics came
> back on after signing out. The choice is now on the account.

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

**Built as:**

- **Signup notice:** `app/(auth)/parents/signup/page.tsx`, under the "Email me a link" button, with the wording above. **There is no privacy page on kowe.app (missing)**, so it has no link. A comment marks where to add one, and the privacy-policy item in Part B covers writing the page.
- **Toggle:** `components/account/AnalyticsPreferenceCard.tsx` ("Help improve Kowe", a `role="switch"` button, on by default). It is on `/parent/account` and `/profile` (staff), after the password and 2FA cards. It renders nothing when PostHog is off, or before mount (the choice lives in localStorage). The comment beside it notes that server events (Prompt 4) don't depend on it.
- `lib/analytics.ts`: `hasOptedOut()` and `setAnalyticsOptOut(optOut)`. Off calls `opt_out_capturing()`. On calls `opt_in_capturing()` then `startSessionRecording()`, because replay doesn't restart on its own after an opt-out.
- **Addition:** an opted-out browser still called `/flags/` on every load, which sends the distinct id. `instrumentation-client.ts` now sets `consent_persistence_name: "kowe_ph_consent"`, so the choice sits under a key Kowe names. It reads that key before init and passes `advanced_disable_flags: true` only when it is `"0"` (opted out). Kowe uses no feature flags. Not set for everyone, because in posthog-js 1.458 that option also turns off remote config (the project's replay and error settings).
- The choice is per browser, not per account. `posthog.reset()` on sign-out keeps it, so the next person on the same browser inherits it. That's acceptable for a privacy setting, and the card says "applies to this browser".
- **Verified in Chrome** (teacher on `/profile`, 3002 dev server):
  - **Off:** four client-side page changes over about 20 seconds sent no `/ingest` requests. The one request right after the click was the batch queued before the opt-out.
  - **Reload while off:** the switch stays off and the stored value is `"0"`. Only PostHog's static JS files load: no events, replay, `/flags/` or `/config`.
  - **Back on:** events resume and the recorder loads.
  - **Normal load:** `/config` and `/flags/` are fetched as before.
  - The parent account page uses the same card but wasn't opened (no parent login locally).
- The platform app has no toggle; its users are internal (D11).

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

**Built as:** (2026-12-10)

- `EMS-api/DEPLOYMENT.md`: new "PostHog (errors, replay, analytics)" section with a table of variables per app (Dokploy runtime for the API and workers, GitHub build args and secret for tenant and platform, Workers Builds for marketing) and "Turning PostHog off" (clear the token and redeploy; for the frontends, rebuild, because the key is compiled in; the quick switch is the project's remote config; deleting the secret stops only source maps). The GitHub variables and secret rows were added in Prompt 6, and the marketing build variable in Prompt 7.
- `EMS-frontend/docs/analytics.md` (new): the D8 rule in one paragraph, the 12 server events, 8 tenant events and 2 marketing events, each with its properties and the file and function it fires from, the error sources, and a six-step "adding an event".
- Changelogs: "PostHog replaces Sentry (2026-12-10)" in `EMS-api/CHANGELOG.md` (the phase table row now says PostHog) and "PostHog: errors, replay and product analytics (2026-12-10)" in `EMS-frontend/CHANGELOG.md`.
- `DEPLOYMENT_CHANGES.md`: every Sentry line replaced by the PostHog equivalent (current state, settings, I12 monitoring, the env block and staging overrides). The `pdf` queue alert is now "a beat task reporting queue length as a PostHog event, with a PostHog alert".
- `EMS-PRD (1).md` stack line: Sentry SDK replaced by PostHog SDK.
- **`grep -ri sentry`** (excluding `node_modules` and the agent-skill folders) leaves:
  - changelog history in `EMS-api/CHANGELOG.md`;
  - the old playbooks (Phase 0, Deployment, and this one);
  - two deliberate code mentions: `config/test_error_tracking.py` `SentryRemovedTests`, which guards against `sentry_sdk` coming back, and one docstring line in `config/analytics.py` `PostHogErrorHandler` saying it replaces Sentry's logging integration.
- Every Prompt 1–8 "Built as" above was filled in as each prompt ran.

---

# Part B — PostHog and GitHub setup (manual; Claude can do P1, P5 and P6 through the PostHog connector on request)

## P1 — Project settings (before anything is deployed)

- Rename the project to **Kowe**. Timezone **Africa/Lagos**.
- **Session replay:** turn recording on. Privacy: mask all inputs, mask all text, mask images. URL blocklist: the D10 paths. Retention: 30 days.
- **Error tracking:** turn on exception autocapture.
- **Authorized URLs / web app URLs:** concrete URLs only (PostHog rejects wildcards): `https://kowe.app`, `https://platform.kowe.app`, `https://platform.kowe-staging.app`, and one real school host per environment (e.g. `https://demo.kowe-staging.app`). This only gates where the toolbar launches and the Web analytics domain picker; events from unlisted school hosts are still captured.
- **Test account filter:** exclude `is_internal = true` and the `school` group key `testacademy`; make it the default for new insights.
- Keep "Discard client IP data" on (already on).
- **Group analytics:** confirm the `school` group type appears after the first tenant event. Name its singular/plural "School/Schools".

## P2 — GitHub

- Environment **variables** (production and staging): `NEXT_PUBLIC_POSTHOG_KEY` (the project token), `POSTHOG_PROJECT_ID` = `388270`.
- Environment **secret**: `POSTHOG_PERSONAL_API_KEY`, scoped to `error_tracking:write` only (skip if Prompt 6 used OIDC).
- **Cloudflare** (Workers & Pages → `kowe-ems` → Settings → Build → Variables and secrets): `NEXT_PUBLIC_POSTHOG_KEY` = the project token. Workers Builds doesn't read GitHub Environments.

## P3 — Dokploy

- `api`, `worker`, `pdf-worker`: `POSTHOG_PROJECT_TOKEN`, `POSTHOG_HOST=https://eu.i.posthog.com`, `KOWE_ENVIRONMENT=staging|production`. Remove `SENTRY_DSN` and `SENTRY_ENVIRONMENT`.

## P4 — Privacy policy

- Add PostHog (EU, session replay with masking, error tracking) as a processor in the privacy policy, with the opt-out location. Note the cross-border transfer for NDPA.

## P5 — Alerts

- Alerts go to Slack, not email: PostHog's error tracking alerts can't deliver by email. Workspace "Kowe EMS" is connected under Settings → Integrations, and all alerts post to **#posthog-inbox**.
- **Issue created** and **issue reopened**, filtered to `environment` = `production` or `staging` (local development errors don't post). The message shows the environment and has a View Issue button.
- **Issue spiking** on any issue. Spiking events carry no exception properties, so it can't be filtered by environment and staging spikes post too. It stays silent until spike detection is turned on in the error tracking settings.

**Built as (2026-12-10):** three alerts created through the PostHog connector, named `Issue created · #posthog-inbox (auto)`, `Issue reopened · #posthog-inbox (auto)` and `Issue spiking · #posthog-inbox (auto)`. Pause or edit them under Error tracking → Alerts. Don't add a second alert for the same trigger to the same channel: each error would post twice.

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
- [ ] Logged-in staff and parent: distinct id is the user UUID; person has `first_name`, `email`, and the internal flags; `school` group set; `role` on events. A reload of a returning session sets `email` too.
- [ ] Logout → next events anonymous.
- [ ] Replay: all text masked; D10 pages are blank blocks; the 2FA QR code never appears.
- [ ] No `token`, `code`, `codes` or verification codes in any captured URL (search Activity for `codes=`).
- [ ] API 500 → Error tracking issue linked to the same person and session replay.
- [ ] Failing Celery task on `pdf-worker` → one issue with `task` and `schema_name`.
- [ ] Frontend error shows original source lines (source maps) and the commit sha.
- [ ] Each Prompt 4 event fires once per action, with the `school` group and no child data.
- [ ] Nothing goes to `/ingest` before a person accepts, after they decline, or after they withdraw.
- [ ] Marketing pageviews arrive with an ad blocker on; no person profiles are created for visitors.
- [ ] Staging events have `environment = staging`; production dashboards exclude them.
- [ ] No Sentry package, setting or env var left in the API or Dokploy.

## After completing this playbook

- [ ] API suite passes; tenant, platform and marketing lint, typecheck and build are clean; CI green on `staging`.
- [ ] CLAUDE.md: "Stack" gains PostHog (analytics, error tracking, replay; EU); "Current state" notes the PostHog playbook is built; Sentry removed.
- [ ] Review the first week of replays for anything unmasked; fix with `ph-no-capture` and add the page to D10.
