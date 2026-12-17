# EMS Deployment — Coding Agent Prompt Playbook (Contabo + Dokploy + Cloudflare R2)

**Purpose:** Get Kowe running in production and staging on one Contabo Cloud VPS 20 with Dokploy, behind Cloudflare. The playbook also adds Cloudflare R2 storage, so report cards are generated once at publish time instead of on every download, receipts and transcripts are kept as issued records, and school logos and signatures move out of Postgres.

**Two parts:**
- **Part A (Prompts 1–11):** code changes, run with Cursor / Claude Code.
- **Part B (Steps S1–S9):** manual runbook for accounts, server, Dokploy, Cloudflare and the first deploys. You do these yourself, in order, after Part A is merged into `staging`.

**Detailed spec:** `../DEPLOYMENT_CHANGES.md` (sections B1–B10, F1–F6, I1–I12). This playbook is the order to do the work in; the spec has the full reasoning. **If a decision changes, change it here first, then in the spec, then everywhere below.**

**Out of scope (later):** point-in-time Postgres recovery (WAL archiving), moving timetable and invite-slip PDFs to R2, a k6 load-test script, a second server.

**Written against the code as of 2026-12-05** (branch `security/audit-fixes`, after the onboarding playbook). Every "existing" reference below was checked against the code; re-check if the code has moved on.

**Before Prompt 1:** merge `security/audit-fixes` into `main`, then create the `staging` branch from `main` (only `main` exists today). Do Part A on a feature branch cut from `staging`, and open its PR against `staging`.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Production settings | `config/settings/production.py` | Already has `DEBUG=False`, HTTPS redirect, secure cookies, WhiteNoise static, HSTS env knobs, `NUM_PROXIES`, Redis cache, mandatory 2FA, the `JWT_SIGNING_KEY` length check, SMTP from env, WhatsApp backend, and Sentry (no `environment` tag yet). |
| Storage setting | `config/settings/base.py:149` | `STORAGES['default']` is `FileSystemStorage`, but **no model has a FileField/ImageField**. Nothing writes to disk today. |
| Logo and signature | `academics/models.py:648` `SchoolProfile.logo` / `.signature` (`BinaryField`) | Bytes are stored in Postgres. Upload checks and resizing live in `academics/school_profile.py`. **`branding_context()` (same file, line 84) is the single function** that turns them into data URIs for report cards, receipts, transcripts and emails. Also read in `academics/todos.py:276-279` and `academics/admin.py:179-181`. |
| Report-card PDF | `assessment/report_cards.py:321` `render_report_card_pdf`, served by `ReportCardPDFView` (`assessment/views.py:743`) | Rendered on **every** request. Parents only see published results. Admins and teachers can preview unpublished results. |
| Publish / unpublish | `assessment/services.py:1121` `publish_class_term_results`, `:1204` `unpublish_class_term_results` | Inside the publish transaction, `transaction.on_commit(..., robust=True)` calls `_queue_result_published_notifications(notify_ids)` (`:1084`), only when `notify_ids` (the **newly** published summaries) is non-empty. `on_commit` callbacks run in registration order. Scores can only change after an unpublish. |
| Remarks | `assessment/report_cards.py:404` `update_term_result_remarks` | Can change what a printed report card says. |
| `TermResultSummary` | `assessment/models.py:318` | UUID pk, one per student × term. Holds `teacher_remark` / `admin_remark`. |
| Receipts | `finance/receipts.py:174` `render_receipt_pdf`; `_receipt_response` in `finance/views.py:886`; email attachment in `communications/email_service.py:397` | `build_receipt_context` (`:97`) sets `issued_at = timezone.localtime()` **at render time**, so two renders differ. It also reads the invoice's line items that aren't removed, the invoice total, the student's enrollment (class name) and the branding **as they are at render time**. WeasyPrint 68.1 output is byte-identical for identical HTML (checked), so `issued_at` is the only thing that varies from render to render. |
| Receipt numbering | `finance/models.py:638` `Payment.save()` | **The only place** a `receipt_number` is assigned. It covers manual receipts, Paystack verify and the webhook. Reversal: `reverse_manual_payment` (`finance/services.py:1414`); a reversed payment keeps its number. |
| Transcripts | `assessment/transcripts.py`: `issue_transcript` (`:282`) snapshots data into `IssuedTranscript.data`, `render_transcript_pdf` (`:234`) | PDFs are re-rendered from the snapshot on each download. The preview endpoint is always live. |
| Celery | `config/celery.py`; tasks follow `def task(self, <id>, schema_name)` + `with schema_context(schema_name)` (`communications/tasks.py:202`, `:248`) | One beat job, `recheck-pending-online-payments`, runs hourly (`base.py:294`). |
| Container entrypoint | `scripts/start.sh` | `SERVICE_ROLE=web\|worker`, `RUN_MIGRATIONS`, `WEB_CONCURRENCY` (default 2), `GUNICORN_TIMEOUT`, `CELERY_BEAT`, `CELERY_CONCURRENCY`. The web role runs `collectstatic` on every start. Gunicorn binds `$PORT`, default 80. The worker passes no `-Q`, so it consumes Celery's default queue (`celery` today). |
| Local worker | `docker-compose.yml:71` | `celery -A config worker --beat ...` with no `-Q`. |
| API image | `EMS-api/Dockerfile` | python:3.12-slim with WeasyPrint system libraries; runs as root; `EXPOSE 80`. |
| Frontend images | `EMS-frontend/apps/tenant/Dockerfile`, `apps/platform/Dockerfile` | Standalone output, `NEXT_PUBLIC_*` passed as build args (the build fails if one is empty). The `deps` stage copies only the tenant and platform `package.json`, but the lockfile also lists `apps/marketing`. |
| Marketing | `EMS-frontend/apps/marketing` (`output: "export"`, `wrangler.jsonc`) | Already set up for Cloudflare Workers static assets. |
| Tenant host parsing | `EMS-frontend/apps/tenant/src/lib/api/tenant.ts` `getTenantSlug` | Returns null for the root domain, the platform host and IPs. |
| Tenant Next middleware | `EMS-frontend/apps/tenant/src/middleware.ts` | Only sets `x-ems-tenant-slug` when a slug exists; never redirects or blocks. A new `/api/health` route passes through it untouched. Auth guards are client-side (`RoleGuard`). |
| Reserved slugs | `platform_admin/services.py:145` `RESERVED_SLUGS` | No `staging`, `ops` or `dokploy`. |
| Tests | `config/settings/test.py` | **SQLite**, Celery `memory://`, locmem email. Run with `.venv/bin/python -m pytest -q -p no:cacheprovider`. CI therefore needs no Postgres service. |
| Health endpoint | — | **None exists.** |

---

## Decisions (settled in conversation; change here first, then everywhere below)

**D1 — Server.** Contabo Cloud VPS 20 (6 vCPU, 12 GB RAM, ~100 GB NVMe), x86, Ubuntu 24.04, EU region. 4 GB swap.

**D2 — PaaS.** Dokploy (Traefik + Docker Swarm). Images are **built in GitHub Actions and pushed to GHCR**; Dokploy only pulls and runs them. Nothing is built on the server.

**D3 — Hosts.**

| | Production | Staging |
|---|---|---|
| Marketing | `kowe.app`, `www.kowe.app` → apex (Cloudflare Workers) | none |
| Schools | `{slug}.kowe.app` | `{slug}.kowe-staging.app` |
| Platform admin | `platform.kowe.app` | `platform.kowe-staging.app` |
| API | `api.kowe.app` | `api.kowe-staging.app` |
| Dokploy panel | `ops.kowe.app` (behind Cloudflare Access) | same panel |

**D4 — TLS.** Both zones are on Cloudflare and proxied (orange cloud). Traefik serves a **Cloudflare Origin Certificate** for `kowe.app, *.kowe.app` and one for `kowe-staging.app, *.kowe-staging.app`. SSL mode is *Full (strict)*. No Let's Encrypt for these hosts.

**D5 — Branches.** `staging` and `main` are protected and only take PRs. A merge into `staging` deploys staging; a merge into `main` deploys production. The marketing site is deployed separately by Cloudflare Workers Builds on pushes to `main` (see S8 and `EMS-api/DEPLOYMENT.md`). Dokploy apps run the floating `:<env>` tag; rollback means pointing the app at an earlier `:<env>-<sha7>` tag (runbook in `EMS-api/DEPLOYMENT.md`).

**D6 — Image tags.** API: `ghcr.io/<owner>/kowe-api:{staging|prod}` (moving tag) plus `:{env}-<sha>`. Frontends are built separately per environment, because `NEXT_PUBLIC_*` is compiled in: `kowe-tenant:{env}` / `{env}-<sha>` and `kowe-platform:{env}` / `{env}-<sha>`. Each Dokploy app tracks its moving tag; a deploy pulls it again.

**D7 — Services per environment** (two Dokploy projects, `kowe-prod` and `kowe-staging`):

| Service | What | Memory limit prod / staging |
|---|---|---|
| `postgres` | Dokploy Postgres 16, no public port | 2 GB / 512 MB |
| `redis` | Dokploy Redis 7, password, `maxmemory 256mb`, `noeviction`, no public port | 300 MB / 128 MB |
| `api` | `kowe-api`, `SERVICE_ROLE=web`, port 8000 | 1.2 GB / 512 MB |
| `worker` | `kowe-api`, `SERVICE_ROLE=worker`, `CELERY_QUEUES=default`, `CELERY_BEAT=true`, concurrency 2 | 600 MB / 300 MB |
| `pdf-worker` | `kowe-api`, `SERVICE_ROLE=worker`, `CELERY_QUEUES=pdf`, concurrency 2, max tasks per child 50 | 900 MB / 400 MB |
| `tenant` | `kowe-tenant`, port 3000 | 400 MB / 256 MB |
| `platform` | `kowe-platform`, port 3001 | 300 MB / 200 MB |

Exactly **one** container runs beat per environment (`worker`).

**D8 — R2 buckets** (private, no public access, no custom domain): `kowe-prod-files`, `kowe-staging-files`, `kowe-backups` (prefixes `prod/` and `staging/`). There are three API tokens, each limited to one bucket. The backup token is never given to the app.

**D9 — What lives in R2.** Report-card PDFs, receipt PDFs, issued-transcript PDFs, school logos and signatures. Timetables, invite slips, transcript previews and unpublished report-card previews **stay live-rendered and are never stored.**

**D10 — Delivery.** Stored files are **streamed through the API**: permission checks first, then read from storage, then the same `Content-Disposition` / `Content-Length` headers as today. URLs are unchanged, there is no R2 CORS, and the frontend needs no changes.

**D11 — Object keys.** Every key starts with the tenant schema and is built only by `documents.storage.tenant_key()`:
```
{schema}/report-cards/{term_id}/{student_id}/v{n}-{sha256[:16]}-{token}.pdf
{schema}/receipts/{payment_id}/v{n}-{token}.pdf
{schema}/transcripts/{issued_id}/v{n}-{token}.pdf
{schema}/branding/logo-{uuid}.{ext}
{schema}/branding/signature-{uuid}.{ext}
```

**D12 — `StoredDocument`** (new tenant app `documents`): `id` (uuid), `kind` (`report_card` / `receipt` / `transcript`), `object_id` (uuid: `TermResultSummary.pk` / `Payment.pk` / `IssuedTranscript.pk`), `student` (FK, null), `term` (FK, null), `version` (int, starting at 1), `storage_key`, `sha256`, `size_bytes`, `template_version` (string), `is_current` (bool), `created_at`, `created_by` (FK, null). There is at most one `is_current=True` row per (`kind`, `object_id`), enforced by a conditional `UniqueConstraint`. Old versions are kept.

**D13 — Report cards are generated at publish and then frozen.** Publishing queues generation for the newly published students. Unpublishing discards the current documents (marks them not current and deletes the objects). Changes after publish that alter the printed card trigger regeneration of the affected students: remarks, or the school profile (name, logo, signature, principal, motto), in which case all published cards **for the current term** are regenerated. Attendance edits after publish do **not** regenerate automatically; an admin uses "Regenerate report cards" for a class. Unpublished previews are always live.

**D14 — Template versions.** Each stored kind has a `TEMPLATE_VERSION` constant next to its renderer. A stored document whose `template_version` doesn't match is treated as missing: it is rendered live, served and stored again. So a deploy that changes a template refreshes files lazily, with no migration.

**D15 — Fallback.** If a published report card, receipt or issued transcript has no current stored document, the API renders it live (as today), returns it, and stores it. It never fails just because R2 is slow or the task hasn't run yet. If the R2 write fails, the error is logged to Sentry and the PDF is still returned.

**D16 — Receipts are deterministic and frozen at issue.** A new `Payment.receipt_issued_at` field is set in `Payment.save()` at the same moment as `receipt_number`. The receipt prints that time, not "now". That makes two renders of unchanged data byte-identical, but the receipt still reads line items, enrollment and branding at render time, so **the stored `v1` is what freezes the receipt**. A later fallback render (D15) shows the data as it is then, and once stored it becomes the record. `v1` is stored when the receipt is issued; a reversal stores `v2` (marked reversed) and keeps `v1`. The email attaches the stored bytes.

**D17 — Celery queues.** `CELERY_TASK_ROUTES` sends every `documents.*` task to `pdf`; everything else goes to `default`. Locally a single worker listens to both queues. Setting `CELERY_TASK_DEFAULT_QUEUE='default'` renames the default queue from `celery`, so **every** worker command must pass `-Q` explicitly (`start.sh`, `docker-compose.yml`, CI if it ever starts one). A worker with no `-Q` would ignore `pdf`. Messages still sitting in the old `celery` queue are dropped; that's fine because the data is pre-launch.

**D18 — Health.** `GET /api/health/` checks that the process is up (no DB). `GET /api/health/ready/` checks the DB (`SELECT 1`), a Redis `PING` and the storage backend. Neither needs a tenant, auth or throttling, and both are exempt from the HTTPS redirect. The Next apps get `GET /api/health` route handlers. Dockerfiles declare `HEALTHCHECK`s that use the runtime already in the image (python / node, not curl).

**D19 — Client IP.** Requests pass through Cloudflare, then Traefik, then gunicorn, so `NUM_PROXIES=2`. Traefik trusts forwarded headers only from Cloudflare IP ranges, and the firewall only lets Cloudflare ranges reach 80/443.

**D20 — Email, backups, monitoring.** Resend SMTP (`smtp.resend.com:465`, SSL). Dokploy Postgres backups go to R2 daily at 01:00 UTC (02:00 WAT), keeping 30 (staging: weekly, keep 4), with a monthly restore drill. Sentry tags `SENTRY_ENVIRONMENT` = `production` / `staging`. UptimeRobot watches the ready endpoints.

**D21 — Migrations** stay in the `api` container start (one API replica). A `SERVICE_ROLE=migrate` one-off role is added for when that changes. Rule from now on: a migration must work with the previous image for one deploy (expand first, contract in a later deploy).

---

## Primer — paste this once at the start of the session

```
Continuing Kowe (EMS), the multi-tenant K-12 school management system
(Django + DRF + django-tenants API in EMS-api/, Next.js apps in
EMS-frontend/apps/{tenant,platform,marketing}). Tenant comes from the
X-Tenant-Slug header, never Host. Phases 0-5 and onboarding are built.

This session prepares production deployment on one VPS with Dokploy
behind Cloudflare, and adds Cloudflare R2 storage: report cards are
generated once at publish, receipts and issued transcripts are stored as
records, logos/signatures move out of Postgres. Read
EMS-api/EMS-Deployment-Playbook.md, sections "What already exists" and
"Decisions" (D1-D21), before writing code. ../DEPLOYMENT_CHANGES.md has
the longer reasoning. The decisions are settled; flag anything in the
code that contradicts them instead of working around it.

Conventions: every R2 key goes through documents.storage.tenant_key();
Celery tasks take (<id(s)>, schema_name) and use schema_context like
communications/tasks.py; enqueue with transaction.on_commit; permission
checks run before any storage read; nothing new may break local dev
(filesystem storage, console email/WhatsApp). Tests run with
`.venv/bin/python -m pytest -q -p no:cacheprovider` on SQLite with
filesystem storage in a temp MEDIA_ROOT; never call real R2 in tests.
After each prompt, list assumptions and what you verified.
```

---

# Part A — Code

## Prompt 1 — Storage foundation and the `documents` app

```
Add R2-capable storage and the StoredDocument model (D8, D11, D12).

1. requirements.txt: add django-storages[s3] and boto3 (pin current
   versions).

2. Settings.
   base.py: STORAGE_BACKEND = env('STORAGE_BACKEND', default='filesystem').
   Keep STORAGES['default'] = FileSystemStorage for 'filesystem'.
   production.py: when STORAGE_BACKEND == 'r2', require R2_ACCOUNT_ID,
   R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY (raise
   ImproperlyConfigured naming the missing ones) and set
   STORAGES['default'] to storages.backends.s3.S3Storage with
   bucket_name, endpoint_url=https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com,
   access_key, secret_key, region_name='auto', signature_version='s3v4',
   default_acl=None, file_overwrite=False, querystring_auth=True.
   Keep the existing staticfiles (WhiteNoise) entry untouched.
   test.py: STORAGE_BACKEND filesystem, MEDIA_ROOT in a per-process
   temp dir (like the SQLite file).

3. New tenant app `documents` (add to TENANT_APPS after communications).
   documents/storage.py:
     tenant_key(*parts) -> str: "{connection.schema_name}/" + "/".join;
       raise RuntimeError on the public schema or on parts containing
       '..', leading '/', or empty strings.
     save_bytes(key, data, content_type) -> str (returns the saved key;
       uses default_storage with ContentFile; sets ContentType)
     read_bytes(key) -> bytes, delete(key) (no error if missing),
     exists(key) -> bool.
   documents/models.py: StoredDocument exactly as D12, with the
   conditional UniqueConstraint (kind, object_id) where is_current, and
   an index on (kind, object_id, is_current). Migration.
   documents/services.py:
     current_document(kind, object_id, template_version) -> doc | None
       (None when missing or template_version differs, per D14)
     store_document(*, kind, object_id, data, key_parts, student=None,
       term=None, template_version, created_by=None) -> StoredDocument
       In one transaction: select_for_update the current row, write the
       object, create the new row with version = previous + 1,
       is_current=True, set the old row is_current=False. sha256 and
       size from data. On IntegrityError (a concurrent writer won), return
       the winner's row.
     discard_current(kind, object_ids) -> marks not current and
       enqueues documents.delete_objects(keys, schema_name).
     stored_pdf_response(doc, filename) -> HttpResponse with the same
       headers the existing PDF views set (attachment, Content-Length).
   documents/tasks.py: delete_objects(keys, schema_name).

4. config/celery.py / base.py: CELERY_TASK_ROUTES = {'documents.*':
   {'queue': 'pdf'}}, CELERY_TASK_DEFAULT_QUEUE = 'default'.
   This renames the default queue from 'celery' (D17), so in the same
   change: docker-compose.yml worker gets `-Q default,pdf`, and
   scripts/start.sh worker gets `-Q "${CELERY_QUEUES:-default,pdf}"`
   now (Prompt 8 builds on it). grep for any other `celery ... worker`
   command and give it -Q too.

5. .gitignore and .dockerignore: media/.

Tests (documents/tests.py): tenant_key refuses the public schema and
path tricks; two tenants writing the same logical key get different
object keys; store_document versions and flips is_current;
current_document respects template_version; discard_current enqueues
deletion; on SQLite the UniqueConstraint still holds (one current).
```

**Verify:** tests pass. `python manage.py check --settings=config.settings.production` with `STORAGE_BACKEND=r2` and one R2 variable missing fails with a clear message. With all four set to dummy values, it passes.

**Built as (2026-12-05):** `django-storages[s3]==1.14.6`, `boto3==1.44.19`. Beyond the prompt:
- `documents.storage` raises `StorageKeyError` and also refuses `read_bytes` / `delete` / `exists` on a key outside the active schema, not only `tenant_key`.
- `StoredDocument` has a second constraint, unique (`kind`, `object_id`, `version`).
- `store_document(key_parts=...)` accepts a tuple or a callable taking the new version (for receipts).
- `services.pdf_response(data, filename, no_store=False)` is the shared response builder for live renders; `stored_pdf_response` uses it. `no_store=True` adds `Cache-Control: no-store`, as the transcript views do today.
- `discard_current` enqueues with `on_commit(robust=True)`.
- Production rejects any `STORAGE_BACKEND` other than `filesystem` / `r2`.
- `start.sh` already passes `-Q "${CELERY_QUEUES:-default,pdf}"`. `media/` was already in `.gitignore` and `.dockerignore`.

---

## Prompt 2 — Logo and signature move to R2

```
Move SchoolProfile images out of Postgres (D9, D11).

1. academics/models.py SchoolProfile: remove logo and signature
   BinaryFields; add logo_key and signature_key (CharField 255, blank).
   Keep *_content_type and *_updated_at. Migration (data is disposable;
   no data copy). Update the class docstring (images now live in object
   storage under {schema}/branding/).

2. academics/school_profile.py:
   - Upload (after the existing type/size/resize checks): save to
     tenant_key('branding', f'{kind}-{uuid4().hex}.{ext}'), set *_key,
     content type, updated_at; after commit delete the previous key.
   - Remove: clear the key and delete the object after commit.
   - Serving the image endpoint: read_bytes(key).
   - branding_context(): get images through a helper that caches the
     data URI in the default cache under
     f'branding:{schema}:{key}:{updated_at.timestamp()}' for 1 day.
     A missing object (storage error) logs to Sentry and returns None so
     PDFs still render without the image.
   - _data_uri keeps its signature but takes bytes from the helper.

3. Replace bool(profile.logo) / bool(profile.signature) with the key
   fields in academics/todos.py (lines ~276-279), the setup checks, the
   serializer has_logo/has_signature, and academics/admin.py (exclude /
   readonly fields).

4. After a logo, signature, name, motto or principal change, call
   documents.services.regenerate_current_term_report_cards() — create it
   here as a no-op stub with a TODO; Prompt 4 fills it in.

Update academics/test_school_profile.py and academics/test_setup.py.
Add tests: upload writes under {schema}/branding/; replacing deletes the
old object; branding_context uses the cache on the second call; a
missing object yields no image and no exception.
```

**Verify:** tests pass. Locally, upload a logo at `/admin/school`; the file appears under `EMS-api/media/<schema>/branding/`, and the logo shows on a report card and a receipt.

**Built as (2026-12-05):**
- The API contract is unchanged (`has_logo`, `has_signature`, `*_updated_at`, same endpoints), so the frontend needs no change.
- Migration `academics/0018_school_profile_image_keys`.
- Regeneration fires (via `on_commit(robust=True)`) when any printed profile field actually changes: `address`, `phone`, `email`, `motto`, `principal_name`, `principal_title`, plus a logo or signature upload or removal. That's wider than the prompt, because address and phone are printed on the card too. The **school name** lives on the platform `Tenant` and is edited from the platform app, so renaming a school does not regenerate cards yet; use the Prompt 4 admin action.
- The old image is deleted directly in an `on_commit` callback (errors are logged, never raised), not through a Celery task.
- If storage is unavailable, the image GET endpoint logs the error and returns 404.

---

## Prompt 3 — Report cards: generate on publish

```
Pre-generate report cards into storage (D13, D14, D17).

1. assessment/report_cards.py: REPORT_CARD_TEMPLATE_VERSION = '1'.
   Add report_card_filename(student, term) by moving the filename logic
   out of ReportCardPDFView unchanged.

2. documents/tasks.py:
   generate_report_cards(summary_ids, schema_name) — shared_task, bind,
   acks_late, reject_on_worker_lost, autoretry on storage errors with
   backoff (max 3). Inside schema_context: for each TermResultSummary
   that is still published, render_report_card_pdf → store_document(
   kind='report_card', object_id=summary.pk, student, term,
   key_parts=lambda v: ('report-cards', term_id, student_id,
   f'v{v}-{sha[:16]}.pdf'),
   template_version=REPORT_CARD_TEMPLATE_VERSION). Skip summaries that
   were unpublished meanwhile. One failure doesn't stop the rest; log it.
   documents/services.py: queue_report_cards(summary_ids) splits the ids
   into chunks of 25 and enqueues one task per chunk, on_commit.

3. assessment/services.py publish_class_term_results (:1121): inside
   the `if notify_ids:` block, call queue_report_cards(notify_ids) on
   the line BEFORE the existing transaction.on_commit(...
   _queue_result_published_notifications ...). on_commit callbacks run
   in registration order, so the PDF tasks are enqueued first. Use
   robust=True for the report-card on_commit too: a broker error must
   not turn a committed publish into a 500 (the D15 fallback covers a
   missing PDF). Only the newly published summaries (notify_ids) are
   queued; already-published ones keep their stored card.
   unpublish_class_term_results (:1204): discard_current('report_card',
   those summary ids).

Tests: publishing queues chunked tasks with the right ids (mock
.delay / use memory broker), in order before notifications; running
the task stores one current document per student; unpublish discards
them; a summary unpublished before the task runs is skipped.
```

**Verify:** tests pass. Locally (worker running with `-Q default,pdf`), publish a class on `testacademy`. The worker log shows `documents.generate_report_cards`, and the files appear under `media/<schema>/report-cards/`.

**Built as (2026-12-05):**
- **The key includes the version** (`v{n}-{sha[:16]}.pdf`). Without it, unpublish → republish gave the regenerated card the same key as the discarded one, so a late or retried `delete_objects` could remove the new file. Two writers can still pick the same version at once, so since 2026-12-14 every key also ends in a random token (`documents.services._unique_key`).
- **Skips identical cards:** the task doesn't store a new version when the rendered bytes match the current stored copy (same sha256 and template version). This makes regeneration cheap when nothing printed has changed.
- **Error handling:** a render error is logged and that student is skipped, with no retry; the D15 fallback covers them. A storage error retries only the students that failed, with backoff (30 s, 60 s, 120 s), and is logged after the last attempt.
- **Unpublish** locks the published rows, updates them by pk and calls `discard_current` inside the same transaction.
- **Existing test changed:** `assessment/tests.py::test_notifications_wait_for_commit_and_cover_both_channels` now expects two commit callbacks: report cards first, then notifications.
- `report_card_filename(student, term)` moved unchanged into `assessment/report_cards.py`.

---

## Prompt 4 — Report cards: serving, regeneration, edit triggers

```
Serve stored report cards and keep them current (D10, D13, D14, D15).

1. ReportCardPDFView (assessment/views.py:743): keep every existing
   permission and publish check exactly as it is, first. Then:
   - result published: doc = current_document('report_card',
     summary.pk, REPORT_CARD_TEMPLATE_VERSION). If doc:
     stored_pdf_response(doc, report_card_filename(...)). If not: render
     live, return it, and store it (store failures are logged to Sentry,
     the response still succeeds).
   - not published (admin/teacher preview): render live, never store.

2. Remarks: update_term_result_remarks (report_cards.py:404) → if the
   summary is published, queue_report_cards([summary.pk]).

3. documents.services.regenerate_current_term_report_cards(): replace
   the Prompt 2 stub — published summaries of the active term, queued in
   chunks.

4. POST /api/assessment/report-cards/regenerate/ {class_level, arm, term}
   IsSchoolAdmin, throttled (reuse ReportCardThrottle scope or add
   'report_card_regenerate' 5/hour). 400 if the class/term isn't
   published. Returns {"queued": n}. Activity-log it like publish.

5. Tenant app: on the class results page where publish/unpublish live,
   add "Regenerate report cards" (published classes only) with a
   confirm modal: "Report cards for {class} will be rebuilt with the
   latest attendance and school details. Parents keep seeing the old
   copy until the new one is ready." Toast with the queued count.
   Add the endpoint to lib/api and docs/API_MAPPING.md.

Tests: parent download of a published card is served from storage
without calling render (mock render_report_card_pdf, assert not
called); missing document → live render + stored; template version
bump → live render + new version; unpublished preview never stores;
other school's summary id → 404 as today; remark change on a published
result queues regeneration; regenerate endpoint: admin 200, teacher /
bursar / parent 403, unpublished class 400.
```

**Verify:** tests pass. In the browser: publish, download as a parent (the API log shows no WeasyPrint render the second time), edit a remark, then download again and see the new remark.

**Built as (2026-12-05):**
- **Shared store helper:** `documents.services.store_report_card(summary, pdf, created_by=None) -> (doc, created)` is used by both the task and the download fallback. It skips identical bytes.
- **Download fallback:** a live render is stored with `created_by` set to the downloader. If reading the stored copy fails, the view logs it and renders live.
- **`regenerate_class_report_cards`** lives in `assessment/services.py`. It is exposed by `RegenerateReportCardsView` at `POST /api/assessment/report-cards/regenerate/`, with a new throttle scope `report_card_regenerate` (5/hour, `REPORT_CARD_REGENERATE_THROTTLE_RATE`).
- **Activity log:** new `ActivityLog` action `report_cards_regenerated` (migration `academics/0019`), shown in the activity feed with a link to Results.
- **Remarks:** both single and bulk remark saves go through `update_term_result_remarks`, so both trigger regeneration when the result is published.
- **Frontend:** `assessmentApi.regenerateReportCards`. The "Regenerate report cards" button shows only when the class has published results.
- **Not done:** the prompt asked for a test that another school's summary id returns 404. Isolation comes from the schema itself, and the existing behaviour for an id that doesn't belong to the parent is a 400 from the query serializer, so there's no new test. A test does check that permission checks run before any storage read.

---

## Prompt 5 — Receipts stored as records

```
Make receipts deterministic and store them (D16).

1. finance/models.py Payment: add receipt_issued_at (DateTimeField,
   null). In save() (:638), where receipt_number is assigned, also set
   receipt_issued_at = timezone.now() and add it to update_fields when
   update_fields is given. Then transaction.on_commit →
   documents.tasks.store_receipt.delay(payment.pk, connection.schema_name).
   Migration.

2. finance/receipts.py: RECEIPT_TEMPLATE_VERSION = '1';
   build_receipt_context uses payment.receipt_issued_at (fallback
   paid_at, then created_at) for issued_at — never "now".

3. documents/tasks.py store_receipt(payment_id, schema_name): render →
   store_document(kind='receipt', object_id=payment.pk,
   student=invoice.student, term=invoice.term,
   key_parts=('receipts', payment_id, f'v{next_version}.pdf')).
   (store_document decides the version; pass a callable or compute
   inside the transaction so the key matches the version.)

4. Reversal: reverse_manual_payment (finance/services.py:1414) and any
   other path that sets a payment reversed → on_commit store_receipt
   again (new version, shows reversed). v1 is kept.

5. _receipt_response (finance/views.py:886): current_document('receipt',
   payment.pk, RECEIPT_TEMPLATE_VERSION) → stream; else live render +
   store (D15). Permission checks before, unchanged.

6. communications/email_service.py:397: attach the stored bytes when a
   current document exists, else render (and store) as above. Same
   filename.

Tests: rendering the same payment twice gives identical bytes
(WeasyPrint 68.1 is byte-stable for identical HTML, so this holds once
issued_at is fixed); removing an invoice line item after issue leaves
the stored v1 unchanged (it is served, not re-rendered); a new
success payment queues store_receipt once (not on later saves);
reversal stores v2 and v1 stays; staff and parent receipt endpoints
serve the stored version without rendering; the email attachment equals
the stored bytes.
```

**Verify:** tests pass. Record a manual payment on `testacademy`: `media/<schema>/receipts/<id>/v1.pdf` exists, and the download and the email attachment both match it. Reverse the payment: `v2.pdf` appears and shows "reversed".

**Built as (2026-12-05):**
- **Queueing:** `finance.models.queue_receipt_storage(payment_id)` queues `documents.store_receipt` after commit (`robust=True`). It is called from `Payment.save()` when a receipt is issued, and from `reverse_manual_payment`, the only reversal path. Paystack refunds don't reverse a payment here.
- **Serving:** `finance.receipts.receipt_pdf_bytes(payment, created_by=None)` is the single path used by both download views and the email attachment. It serves the stored copy, or renders, stores and returns it.
  - A stored copy made **before** the payment was reversed counts as stale. The REVERSED stamp therefore shows even if the reversal's store task hasn't run yet; that download then stores `v2`.
- **Shared helper:** `documents.services.store_if_changed(...)` backs both `store_report_card` and `store_receipt_pdf`, and skips identical bytes. A task and a download fallback racing on the same receipt therefore store one version, not two.
- **Migration:** `finance/0014_payment_receipt_issued_at`.
- **Report cards made byte-stable:** found while testing. `build_report_card_context` printed `Generated {now}`, so two renders a minute apart differed and the identical-bytes check rarely fired. Published cards now print `summary.published_at`; previews still print now.
- **Existing test changed:** `finance/test_notification_signals.py::test_manual_endpoint_queues_on_commit` now expects two commit callbacks: receipt storage first, then the notification.

---

## Prompt 6 — Issued transcripts stored as records

```
Store issued transcripts (D9, D14, D15).

1. assessment/transcripts.py: TRANSCRIPT_TEMPLATE_VERSION = '1'.
   issue_transcript (:282): on_commit →
   documents.tasks.store_transcript.delay(issued.pk, schema_name).

2. documents/tasks.py store_transcript(issued_id, schema_name): render
   from IssuedTranscript.data with its code → store_document(
   kind='transcript', object_id=issued.pk, student,
   key_parts=lambda v: ('transcripts', issued.pk, f'v{v}.pdf')).

3. The issued/<id>/pdf/ views (parent and admin): permission checks
   unchanged, then stored document → stream; else live render + store.
   Revoked transcripts: keep today's response behaviour exactly.
   preview/<student>/ stays live and is never stored.

Tests: issuing queues one store; downloads serve stored bytes without
rendering; preview never stores; verify/<code>/ unchanged; parent of a
different child → 404/403 as today.
```

**Verify:** tests pass. Issue a transcript locally: the file exists under `media/<schema>/transcripts/`, and the download matches it.

**Built as (2026-12-05):**
- **Versioned key** (`transcripts/{issued_id}/v{n}-{token}.pdf`): a template-version bump stores a new version instead of colliding with the old object.
- **One path for issued downloads:** `assessment.transcripts.issued_transcript_pdf_bytes(issued, created_by=None)` serves the stored copy, or renders from the frozen data, stores and returns it. `queue_transcript_storage(issued_id)` is called inside `issue_transcript`, after commit and with `robust=True`.
- **Revoked transcripts:** downloads are rendered live with the REVOKED stamp, as today, and never stored. The as-issued copy stays current, as the record. The store task stores the as-issued copy even when the transcript was revoked before the task ran.
- **Response headers:** the issued PDF response now also sends `Content-Length` (through `pdf_response(..., no_store=True)`). `Cache-Control: no-store` is unchanged.
- **Tests:** `assessment/test_transcripts.py` has a `TranscriptFixture` base class split out, so `documents/test_transcript_storage.py` can reuse it. The existing tests are unchanged.

---

## Prompt 7 — Health endpoints and production settings

```
Health checks and production settings (D18, D19, D20, D3).

1. New config/health.py with two plain Django views (not DRF, so no
   auth/throttle): health (200 {"status":"ok"}) and ready (DB SELECT 1
   on the public schema, cache/Redis set+get, storage exists() on a
   fixed key; 200 with per-check results, 503 if any fails, no secrets
   in the body). Routes: api/health/ and api/health/ready/ in
   config/urls.py, above the app includes.
   HeaderTenantMiddleware (platform_admin/middleware.py) returns 400 for
   any path without X-Tenant-Slug unless it is public, and even public
   paths query the Tenant table. Make /api/health/ return straight after
   set_schema_to_public(), before any slug, JWT or Tenant lookup, so
   liveness answers while the database is down.

2. production.py:
   - SECURE_REDIRECT_EXEMPT = [r'^api/health/']
   - DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE',
     default=60); CONN_HEALTH_CHECKS = True. Add a comment: never put a
     transaction-mode pooler in front (django-tenants sets search_path).
   - sentry_sdk.init(..., environment=env('SENTRY_ENVIRONMENT',
     default='production'))

3. platform_admin/services.py RESERVED_SLUGS: add 'staging', 'ops',
   'dokploy', 'cdn', 'files', 'assets', 'traefik', 'www2'. ('status',
   'www', 'api', 'platform' are already reserved.)

4. .env.example: add STORAGE_BACKEND, R2_*, AWS_REQUEST_CHECKSUM_CALCULATION
   and AWS_RESPONSE_CHECKSUM_VALIDATION (commented: set to
   when_required only if R2 rejects uploads), DB_CONN_MAX_AGE,
   SENTRY_ENVIRONMENT, SERVICE_ROLE, CELERY_QUEUES,
   CELERY_MAX_TASKS_PER_CHILD, PORT. Each with a one-line comment.

Tests: health 200 with no tenant header and no auth; ready 503 when the
cache raises (mock); production settings import with SECURE_REDIRECT_EXEMPT
set; provisioning refuses 'staging' and 'ops'.
```

**Verify:** tests pass. `curl -i localhost:8000/api/health/ready/` returns 200 locally with all checks ok, and 503 when Redis is stopped.

**Built as (2026-12-05):** as specified, plus:
- (Corrected in Prompt 8) `/api/health/` was first added to `_PUBLIC_PATH_PREFIXES`; the image test showed liveness returning 500 with the DB down, because `_bind_public_tenant` queries the Tenant table. The middleware now returns early for `_HEALTH_PATH_PREFIX` with no query, and `/api/health/` is no longer in `_PUBLIC_PATH_PREFIXES`.
- `config/health.py` holds `CHECKS` as (name, fn) pairs; failures are logged with `logger.exception` and the body only says `ok`/`error` per check. Both views are `never_cache` and `require_safe` (GET/HEAD only).
- `production.py` NUM_PROXIES comment now says Cloudflare → Traefik = 2; the default stays 1, and `.env.production.example` sets 2.
- `.env.example` also gained `REPORT_CARD_REGENERATE_THROTTLE_RATE`.
- `.env.production.example` was rewritten from the CapRover template to the Dokploy layout of DEPLOYMENT_CHANGES.md section 6: three apps per environment with their per-app variables, `kowe.app` hosts, `ALLOWED_HOSTS` including `localhost` for the container healthcheck, Dokploy service hosts, `DB_CONN_MAX_AGE`, `NUM_PROXIES=2`, `SECURE_HSTS_SECONDS=300` to start, Resend SMTP on 465/SSL, an R2 block (`STORAGE_BACKEND=r2`, `R2_*`), `SENTRY_ENVIRONMENT`. It lists `PORT=8000` and `CELERY_MAX_TASKS_PER_CHILD`, which `start.sh` honours only after Prompt 8.
- Tests: `config/test_health.py` (health public without tenant or auth, POST 405, ready 200, ready 503 when cache or storage raises with no error text in the body, production redirect exemption and persistent connections, reserved infrastructure slugs); `platform_admin/test_tenant_management.py` slug test now also refuses `staging`, `ops`, `traefik`. Suite: 681 passed.

---

## Prompt 8 — Containers and process roles

```
Make the API image and entrypoint production-ready for Dokploy (D7,
D17, D18, D21).

1. scripts/start.sh:
   - web: default PORT 8000 (was 80); gunicorn adds --max-requests
     1000 --max-requests-jitter 100 --worker-tmp-dir /dev/shm.
   - web: remove collectstatic from start (the image already has the
     files, see 2). Startup gets faster and nothing writes into /app at
     runtime.
   - worker: keep -Q "${CELERY_QUEUES:-default,pdf}" (added in Prompt
     1) and add --max-tasks-per-child "${CELERY_MAX_TASKS_PER_CHILD:-0}"
     (0 = off, only add the flag when > 0). Beat stays behind
     CELERY_BEAT.
   - new role migrate: migrate_schemas --noinput, then exit 0.
   - Update the header comment (roles, env vars).

2. Dockerfile:
   - collectstatic at build time, after COPY and before USER, with
     build-only dummy env so production settings import (checked: these
     are the only variables needed, and collectstatic never opens the DB):
       RUN SECRET_KEY=build-only \
           JWT_SIGNING_KEY=build-only-not-a-real-signing-key-0000 \
           DB_NAME=x DB_USER=x DB_PASSWORD=x STORAGE_BACKEND=filesystem \
           python manage.py collectstatic --noinput
     These values exist only in that RUN step and are not baked into
     the image env. .dockerignore already excludes .env and staticfiles.
   - create a non-root user (uid 10001, no shell login) and USER it.
     Leave /app owned by root (read-only to the app user). Nothing under /app needs to be writable at runtime.
   - EXPOSE 8000.
   - HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD
     python -c "import urllib.request,sys;
     r=urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/health/',
     headers={'Host':'localhost'}),timeout=4);sys.exit(0 if r.status==200 else 1)"
     only meaningful for the web role; for workers, make the HEALTHCHECK
     command a no-op success when SERVICE_ROLE != web (do it in a tiny
     scripts/healthcheck.sh).
   - Update the "CapRover" comments to Dokploy.

3. docker-compose.yml (local): web unchanged (runserver); confirm the
   worker still has -Q default,pdf from Prompt 1. No other behaviour
   change locally.

Verify by building the image and running web + worker against the
local DB with production settings and dummy secrets.
```

**Verify:**
```bash
cd EMS-api && docker build -t kowe-api:local .
```
Run it with `SERVICE_ROLE=web` and the local DB/Redis env: `docker ps` shows the container as **healthy**, `whoami` inside it is not root, and a second container with `SERVICE_ROLE=worker CELERY_QUEUES=pdf` starts and listens on `pdf` only.

**Built as (2026-12-06):** as specified, plus:
- `/app` is **not** chowned: it stays root-owned, so the app user cannot modify code or static files (checked: `touch /app/x` is denied). The user gets a home directory (`/home/kowe`) for fontconfig's cache. `PORT=8000` is set in the image env.
- `scripts/healthcheck.sh` reads `$PORT`, prints the error to stderr on failure, and exits 0 for any role other than `web`.
- `start.sh`: the header lists all three roles and their variables. Unknown roles exit 64. With `RUN_MIGRATIONS=false` everywhere, the `migrate` role is the release step.
- `docker-compose.yml`: web and worker run as `${LOCAL_UID:-1000}:${LOCAL_GID:-1000}` so the bind-mounted source and local media stay writable, and the worker sets `SERVICE_ROLE=worker` so the image healthcheck does not mark it unhealthy. Commands are unchanged.
- Fix found while verifying: `/api/health/` returned 500 when Postgres was unreachable, because the tenant middleware queried the Tenant table. Health paths now bypass tenant resolution with no query (see the Prompt 7 note); new tests check zero queries on `/api/health/` and a 503 from ready when the DB check fails.
- Verified with `docker build` and the local compose network: web went **healthy** as `kowe`, liveness 200, ready 503 reporting `database: error` (the local `.env` DB password does not match the running dev database, which conveniently exercised the failure path), the `pdf` worker listened on `pdf` only with `--max-tasks-per-child 50`, and an unknown role exited 64. The `migrate` role was not run against a database.
- Suite: 682 passed. `test_time_period_filter` failed between 00:00 and 01:00 WAT (it built dates from UTC `timezone.now().date()`, while revenue periods are Lagos days). Fixed afterwards: the test uses `timezone.localdate()`, and a new test pins a payment at 23:30 UTC to the next Lagos day. Suite: 684 passed, including a run at 00:35 WAT.

---

## Prompt 9 — Frontend deployment fixes

```
EMS-frontend changes for deployment (D3, D6, D18).

1. apps/tenant/Dockerfile and apps/platform/Dockerfile deps stage: also
   COPY apps/marketing/package.json apps/marketing/ so npm ci matches
   the lockfile's three workspaces.
   Add HEALTHCHECK: node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
   (3001 default for platform).

2. Route handlers app/api/health/route.ts in tenant and platform:
   GET → 200 {"status":"ok"}, dynamic = 'force-dynamic', no tenant or
   auth logic. The tenant middleware (src/middleware.ts) already lets
   it through: it only adds a header when a slug exists and never
   redirects. RoleGuard is client-side, so it doesn't touch a route
   handler. Confirm the platform app has no middleware that blocks it.

3. apps/tenant/src/lib/api/tenant.ts getTenantSlug: also return null
   for the api., ops. and www. hosts under ROOT_DOMAIN (unit test if the
   app has tests for this module; otherwise a small table in a comment
   and manual check).

4. .env.production.example: two blocks, production (kowe.app) and
   staging (kowe-staging.app), for tenant, platform and marketing
   (NEXT_PUBLIC_SCHOOL_DOMAIN, NEXT_PUBLIC_TALLY_FORM_URL,
   NEXT_PUBLIC_WHATSAPP_NUMBER, NEXT_PUBLIC_CONTACT_EMAIL). Replace
   "CapRover" wording with "GitHub Actions build args".

5. apps/marketing/wrangler.jsonc: no change unless routes need adding;
   document in README that kowe.app and www.kowe.app are attached as
   custom domains in the Cloudflare dashboard.
```

**Verify:** typecheck and lint are clean.
```bash
cd EMS-frontend && docker build -f apps/tenant/Dockerfile --build-arg NEXT_PUBLIC_TENANT_API_URL=https://api.kowe-staging.app --build-arg NEXT_PUBLIC_ROOT_DOMAIN=kowe-staging.app --build-arg NEXT_PUBLIC_PLATFORM_HOST=platform.kowe-staging.app --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN=https://platform.kowe-staging.app -t kowe-tenant:local .
```
The build succeeds from a clean cache, and the container reports **healthy**. Do the same for platform.

**Built as (2026-12-06):** as specified, plus:
- `app/api/health/route.ts` (both apps) sends `Cache-Control: no-store`. The platform app has no middleware, so nothing stands in front of it.
- The HEALTHCHECK uses exec form (`node -e ...`) with `--start-period=30s --retries=3` and reads `PORT` when it runs.
- `getTenantSlug`: a `NON_TENANT_LABELS` set (`api`, `ops`, `www`), with the host table in its doc comment. The app has no unit-test runner, so the table was checked by running the function with Node against every row (all match).
- Dockerfile header comments and `EMS-frontend/README.md` now use `kowe.app` hosts and Dokploy wording. The README gained a "Marketing site" section: static export, `wrangler deploy`, and `kowe.app` and `www.kowe.app` attached as custom domains in the Cloudflare dashboard. `wrangler.jsonc` is unchanged.
- `.env.production.example`: production values active, staging values as a commented block with the same keys, marketing variables documented.
- Verified: `tsc --noEmit` is clean for both apps. Lint has 0 errors and 6 warnings, all in files this prompt did not touch. Both images built with `--no-cache` and the staging build args, ran as `node`, and reported **healthy**; `/api/health` returns 200 `{"status":"ok"}`.

---

## Prompt 10 — GitHub Actions: CI and deploy

```
Add .github/workflows at the monorepo root (D2, D5, D6).

1. ci.yml — on pull_request to staging and main:
   - api job: python 3.12, pip cache, pip install -r
     EMS-api/requirements.txt, WeasyPrint system packages (same list as
     the Dockerfile), cd EMS-api && python -m pytest -q -p
     no:cacheprovider.
   - web job: node 22, npm ci in EMS-frontend, npm run lint,
     build:tenant and build:platform with placeholder NEXT_PUBLIC_* for
     the staging domain, build:marketing.

2. deploy.yml — on push to staging or main (and workflow_dispatch):
   - env: ENV=staging|prod from the branch; uses GitHub Environment
     "staging" or "production" for vars/secrets.
   - build-push job (matrix: api, tenant, platform) with
     docker/setup-buildx-action, docker/login-action to ghcr.io with
     GITHUB_TOKEN (packages: write), docker/build-push-action,
     platform linux/amd64, GHA cache scoped per image+env. Tags:
     ghcr.io/${owner}/kowe-<image>:${ENV} and :${ENV}-${sha::7}.
     Frontend build args from Environment vars (NEXT_PUBLIC_*).
   - deploy job (needs build-push): call the Dokploy API for the
     environment's apps in this order: api → wait until
     https://${API_HOST}/api/health/ready/ returns 200 (poll up to 5 min)
     → worker, pdf-worker → tenant, platform.
     Dokploy call: POST ${DOKPLOY_URL}/api/application.deploy with
     header x-api-key: ${DOKPLOY_API_KEY} and JSON {"applicationId": id}.
     App ids come from Environment vars DOKPLOY_APP_API,
     DOKPLOY_APP_WORKER, DOKPLOY_APP_PDF_WORKER, DOKPLOY_APP_TENANT,
     DOKPLOY_APP_PLATFORM. (Check the endpoint against the installed
     Dokploy version's API docs at ${DOKPLOY_URL}/swagger and adjust.)
   - smoke job: curl api health/ready, platform /api/health, one
     tenant host (SMOKE_TENANT_HOST var) /api/health; fail loudly.
   - concurrency: one deploy per environment at a time, no cancelling
     an in-flight production deploy.

3. EMS-api/README.md (or a new DEPLOYMENT.md section): list every
   GitHub Environment var/secret the workflows need, and the rollback
   procedure (set the Dokploy app image to an older :{env}-<sha>, deploy).

Note: Cloudflare Access protects ops.kowe.app; the deploy job needs a
Cloudflare Access service token (CF-Access-Client-Id /
CF-Access-Client-Secret headers, secrets CF_ACCESS_CLIENT_ID /
CF_ACCESS_CLIENT_SECRET) added to every Dokploy API call.
```

**Verify:** `actionlint` (or the GitHub UI) shows no errors. Open a PR to `staging`: `ci.yml` runs and passes. **Don't merge yet.** `deploy.yml` needs Part B up to S6.

**Built as (2026-12-06):** as specified, plus:
- **Floating tags.** Every image is pushed as `:<env>` and `:<env>-<sha7>` (`<env>` = `staging`/`prod`). Dokploy apps run `:<env>`, so `application.deploy` re-pulls it and the pipeline never edits an app's image. Rollback pins an app to `:<env>-<sha7>` (runbook in `EMS-api/DEPLOYMENT.md`). The I3 table in the spec now uses `:<env>`.
- **Release-aware wait.** Dokploy deploys in the background while the old api container keeps answering, so polling `ready` alone would pass at once against the old release. The API image takes `--build-arg GIT_SHA` (placed last in the Dockerfile so it never busts the dependency layers) and sets `KOWE_RELEASE`. `/api/health/` returns `{"status":"ok","release":"<sha7>"}`, and Sentry gets `release=`. The deploy job waits up to 5 minutes until the release matches **and** ready is 200.
- **Hermetic test settings.** Run without a `.env` (as in CI), 8 tests failed: they expected the developer's local frontend origin. `config/settings/test.py` now sets `SECRET_KEY` and `DB_*` placeholders (setdefault) and pins `TENANT_FRONTEND_ORIGIN_TEMPLATE`, `_SCHEME` and `_PORT`. The suite passes (684) with an empty environment.
- `ci.yml`: also `workflow_dispatch`, ubuntu-24.04, PR concurrency with cancel. The web job builds marketing too, with placeholder staging `NEXT_PUBLIC_*`.
- `deploy.yml`:
  - A `setup` job derives env, Environment name, sha7 and the lowercase GHCR owner, and refuses branches other than `main` and `staging`.
  - Build args are composed in a step from Environment vars, because the matrix is evaluated before the Environment loads.
  - The Dokploy call is a small shell helper that sends `x-api-key` plus the CF Access headers and fails with the HTTP status and body.
  - The smoke job retries each URL for 3 minutes and requires `SMOKE_TENANT_HOST`.
- **Correction (2026-12-08):** the `marketing` job (wrangler deploy on `main`) was removed. The `kowe-marketing` Worker is connected to the repo through Cloudflare Workers Builds, and two pipelines deploying one Worker would race. `CLOUDFLARE_API_TOKEN` / `CLOUDFLARE_ACCOUNT_ID` are no longer needed in GitHub; the marketing `NEXT_PUBLIC_*` values are Workers Builds build variables.
  - Concurrency: staging cancels in progress, production never does.
  - API and smoke URLs come from `NEXT_PUBLIC_TENANT_API_URL` and `NEXT_PUBLIC_PLATFORM_ORIGIN`, so there are no separate host variables.
- Docs: new `EMS-api/DEPLOYMENT.md` covers the flow, Dokploy image tags, every Environment variable and secret, rollback and manual checks.
- Verified:
  - `actionlint` 1.7.12 (with shellcheck) reports no errors.
  - The API image built with `GIT_SHA=abc1234` reports that release on `/api/health/` without a database.
  - Opening the PR and the live deploy are left to the user.

---

## Prompt 11 — Docs and changelog

```
Update docs for the deployment work: EMS-api/CHANGELOG.md and
EMS-frontend/CHANGELOG.md entries; EMS-frontend/docs/API_MAPPING.md
(regenerate endpoint, health); EMS-api/README.md deploy section pointing
to this playbook and ../DEPLOYMENT_CHANGES.md; CLAUDE.md "Current state"
(R2 storage, documents app, Dokploy deployment, infra line: Docker,
Dokploy, Traefik, Cloudflare — CapRover no longer used). Bruno: add
Health/01 Health.bru and 02 Ready.bru plus Assessment regenerate
request; keep run scripts working.
```

**Verify:** the docs read correctly, and `bru run Health --env Local` passes.

**Built as (2026-12-06):** as specified, plus:
- **`EMS-api/CHANGELOG.md`:** one dated "Deployment" entry covering Prompts 1–10 and the test-settings and flaky-test fixes.
- **`EMS-frontend/CHANGELOG.md`:** a "Deployment readiness" entry (regenerate button, health routes, Dockerfiles, slug parsing, build args).
- **`API_MAPPING.md`:** Public/shell gains the Next.js `/api/health` row and an API health table. The Bruno folder table gains `Health`. The regenerate row was already added in Prompt 4.
- **`EMS-api/README.md`:** "Production (CapRover)" became "Production (Dokploy)", with links to `DEPLOYMENT.md`, this playbook and the spec, and a three-app role table.
- **`CLAUDE.md`:** the infra line and a "Current state" bullet for this playbook.
- **Bruno:**
  - New: `Health/01 Health.bru`, `Health/02 Ready.bru`.
  - Regenerate requests: `Assessment/29 Regenerate Report Cards Unpublished Rejected.bru` (400, results still unpublished in phases 2 and 3) and `Communications/15 Admin Regenerates Report Cards.bru` (200 after `08` publishes, run by `run-phase5.sh`). The run scripts needed no change because they run those folders whole.
  - `bruno/README.md` documents Health and the 5/hour regenerate throttle (the 400 counts too).
- Verified:
  - `bru run Health --env Local` passed 2/2 requests and 4/4 assertions against `runserver` with local settings.
  - The two regenerate requests were not run (they need the admin TOTP chain).

---

# Part B — Infrastructure runbook (manual)

Do these yourself. Each step ends with a check; don't continue until it passes. Detail for each step is in the spec, section I1–I12.

## S1 — Accounts and domains
1. Buy **`kowe-staging.app`**. Add `kowe.app` and `kowe-staging.app` to Cloudflare (free plan) and switch the nameservers at the registrar.
2. Cloudflare R2: create `kowe-prod-files`, `kowe-staging-files` and `kowe-backups` (location hint Western Europe, public access **off**). Create three **Object Read & Write** tokens, one per bucket. Save the access key, secret and account id in your password manager. On `kowe-backups`, add a lifecycle rule to delete objects after 35 days.
3. Resend: add and verify `kowe.app` and `kowe-staging.app` (put the DNS records in Cloudflare). Add DMARC `v=DMARC1; p=none; rua=mailto:<you>`. Create one API key per environment.
4. GitHub: make sure the `staging` branch exists (created before Prompt 1). Protect `staging` and `main` (PR required, CI green). Create a **classic** PAT with only `read:packages` for Dokploy (GHCR does not accept fine-grained PATs), and Environments `staging` and `production` (production requires a reviewer, if you want the extra gate).
5. Sentry: one project with environments production and staging. UptimeRobot account.

**Check:** both zones show *Active* in Cloudflare; Resend shows both domains *Verified*.

## S2 — Server preparation (Contabo)
1. Order Cloud VPS 20, Ubuntu 24.04, EU, SSH key. Take a Contabo snapshot.
2. Create a sudo user; `PasswordAuthentication no`; `PermitRootLogin prohibit-password`; install `unattended-upgrades` and `fail2ban`; set the timezone to `Africa/Lagos`.
3. Add 4 GB of swap, `vm.swappiness=10`.
4. Firewall: allow 22 from your IP. Allow 80/443 **only** from Cloudflare ranges (`https://www.cloudflare.com/ips-v4`, `/ips-v6`), using a script you can re-run monthly. Docker bypasses `ufw` for published ports, so also add the same rules to the `DOCKER-USER` chain (or use `ufw-docker`).

**Check:** from a non-Cloudflare network, `curl http://<server-ip>` times out, and SSH works from your IP.

## S3 — Dokploy
1. Install Dokploy, create the admin and turn on 2FA.
2. Settings → Server: set the panel domain to `ops.kowe.app`. Cloudflare DNS: `ops` A record → server IP, proxied.
3. Cloudflare Zero Trust → Access → Application `ops.kowe.app`, policy "your email, one-time PIN". Create a **service token** for GitHub Actions and allow it in a second policy.
4. Close port 3000 (it was only needed for first setup).
5. Registry: add `ghcr.io` with the PAT. Notifications: email on deploy failure and backup failure.
6. Settings → API: create an API key for GitHub Actions.

**Check:** `https://ops.kowe.app` asks for the Access PIN, then loads Dokploy. `http://<ip>:3000` is closed.

## S4 — TLS and Traefik
1. Cloudflare (each zone) → SSL/TLS → Origin Server: create an Origin Certificate for `kowe.app, *.kowe.app` (and for the staging zone). Set SSL mode to **Full (strict)**, turn on *Always Use HTTPS*, minimum TLS 1.2.
2. Dokploy → Traefik → File System: add both certificates under `tls.certificates` in a dynamic file.
3. Traefik static config (`traefik.yml`): for entrypoints `web` and `websecure`, set `forwardedHeaders.trustedIPs` to the Cloudflare ranges. Restart Traefik.

**Check:** `https://ops.kowe.app` shows the Cloudflare edge certificate in the browser, with no origin errors (a 526 would mean the origin certificate isn't being used).

## S5 — Staging project
1. Dokploy → project **`kowe-staging`**.
2. Create the Postgres 16 service (db `kowe`, user `kowe`, strong password, no external port; custom args for small memory) and the Redis 7 service (password, `maxmemory 256mb`, `maxmemory-policy noeviction`). Set memory limits per D7.
3. Project environment: every API variable from spec §6, with staging values (`kowe-staging.app`, `kowe-staging-files`, `sk_test_…`, `WHATSAPP_BACKEND=console`, `SENTRY_ENVIRONMENT=staging`, `NUM_PROXIES=2`, `STORAGE_BACKEND=r2`).
4. Applications, all of type Docker image from GHCR, following D7: `api` (`kowe-api:staging`, port 8000, `SERVICE_ROLE=web`, `WEB_CONCURRENCY=2`), `worker`, `pdf-worker`, `tenant` (`kowe-tenant:staging`, 3000), `platform` (`kowe-platform:staging`, 3001). Set memory limits.
5. Domains: `api.kowe-staging.app` → api:8000, `platform.kowe-staging.app` → platform:3001, HTTPS on, certificate = none/custom (the file-provider cert is used).
   **Wildcard (least certain step, do it first and test it early):** if Dokploy's domain form won't take `*.kowe-staging.app`, add a Traefik dynamic file (Dokploy → Traefik → File System). The service URL must use the tenant app's **Swarm service name**: the *App Name* Dokploy shows for the app (for example `kowe-staging-tenant-ab12cd`), not `tenant`. Traefik reaches it over `dokploy-network`, which Dokploy attaches by default. Traefik v3 syntax:
   ```yaml
   http:
     routers:
       staging-tenant-wildcard:
         rule: 'HostRegexp(`^[a-z0-9-]+\.kowe-staging\.app$`)'
         entryPoints: [websecure]
         priority: 1          # explicit api./platform. routers win
         service: staging-tenant-wildcard
         tls: {}
     services:
       staging-tenant-wildcard:
         loadBalancer:
           servers:
             - url: 'http://<tenant App Name>:3000'
   ```
   **Check right away:** after the first tenant image is deployed (S6), `curl -sI https://anything.kowe-staging.app/api/health` returns 200. A 404 from Traefik means the router didn't match; a 502 means the service name or network is wrong.
6. Cloudflare DNS (staging zone, proxied): `api`, `platform` and `*` → server IP.
7. Cloudflare rules: cache bypass for `api.kowe-staging.app/*`; WAF skip for `/api/webhooks/paystack/`; rate limit on `/api/auth/*`.
8. Put the Dokploy app ids, `DOKPLOY_URL`, `DOKPLOY_API_KEY`, the CF Access token and the NEXT_PUBLIC_* vars into the GitHub Environment `staging`.

**Check:** every service is created. The apps fail to start because no images exist yet, which is expected.

## S6 — First staging deploy
1. Merge the Part A PR into `staging`. Watch `deploy.yml`.
2. Dokploy → api → Terminal: `python manage.py createsuperuser`, then set `is_platform_admin=True` on that user (`python manage.py shell`). Platform access checks `User.is_platform_admin` (`platform_admin/permissions.py`). Sign in at `platform.` and set up 2FA. Don't run `create_test_tenant` in production.
3. At `platform.kowe-staging.app`, create a school (e.g. `testacademy`).
4. Paystack test dashboard (Settings → API Keys & Webhooks): set the **Webhook URL** to `https://api.kowe-staging.app/api/webhooks/paystack/` and leave the **Callback URL empty**. The API sends a per-school `callback_url` with each transaction (`https://{slug}.kowe-staging.app/parent/fees/result`).
5. UptimeRobot: add `https://api.kowe-staging.app/api/health/ready/` and `https://platform.kowe-staging.app/api/health`.

**Check:** go through the **verification checklist** at the end of this playbook on staging. All of it must pass.

## S7 — Backups and restore drill
1. Dokploy → Destinations: S3-compatible, endpoint `https://<account>.r2.cloudflarestorage.com`, region `auto`, bucket `kowe-backups`, **backup token**.
2. Staging Postgres: weekly backup, keep 4, prefix `staging/`. Run one manually.
3. Restore drill: download the dump, restore it into a scratch `postgres:16` container, run `python manage.py check` against it with the image, and count rows in one tenant schema. Write the date and result in `EMS-api/OPS_LOG.md`.

**Check:** the dump contains every tenant schema (`pg_restore -l | grep testacademy`), not just `public`.

## S8 — Production
1. Repeat S5 as project **`kowe-prod`** with production values and memory limits (`WEB_CONCURRENCY=5`, live Paystack key, WhatsApp cloud token if templates are approved, `SENTRY_ENVIRONMENT=production`, `SECURE_HSTS_SECONDS=300`). DNS goes in the `kowe.app` zone (`api`, `platform`, `*`).
2. Prod Postgres tuning: `shared_buffers=2GB`, `effective_cache_size=6GB`, `work_mem=16MB`, `maintenance_work_mem=256MB`, `max_connections=100`.
3. Backups: daily `0 1 * * *`, keep 30, prefix `prod/`. Run one and do a restore drill **before** the first real school.
4. Marketing: Cloudflare Workers → `kowe-ems` (renamed from `kowe-marketing` on 2026-12-17 to match the dashboard; staging is `kowe-ems-staging`) → Settings → Build: connect `aremzy03/kowe-ems` with root `EMS-frontend`, build `npm run build:marketing`, production branch `main`, deploy command `cd apps/marketing && npx wrangler deploy`, non-production deploy command `cd apps/marketing && npx wrangler versions upload` (corrected 2026-12-17: the root is the workspace root, so Wrangler must run from `apps/marketing`), plus the four marketing `NEXT_PUBLIC_*` build variables (`EMS-api/DEPLOYMENT.md`, "Marketing site"). Then add custom domains `kowe.app` and `www.kowe.app` (and a redirect rule from www to the apex).
5. GitHub Environment `production`: same set of vars as staging, with production values.
6. Open a PR `staging → main` and merge it.
7. Paystack live mode: Webhook URL `https://api.kowe.app/api/webhooks/paystack/`, Callback URL empty (sent per transaction).
8. UptimeRobot: api ready, `platform.kowe.app/api/health`, one school host, `kowe.app`.

**Check:** the verification checklist passes on production with a test school. Then delete the test school.

## S9 — After a week without issues
- Raise `SECURE_HSTS_SECONDS` to `31536000` in prod.
- Confirm the R2 checksum variables weren't needed (or record that they were).
- Run `docker stats` during a normal school day, and adjust the memory limits in D7 if a service sits near its limit.

---

## Verification checklist (run on staging, then on production)

- [ ] `https://api.<domain>/api/health/ready/` returns 200; Dokploy shows every container as healthy.
- [ ] Creating a school at `platform.` makes `{slug}.<domain>` load over HTTPS without certificate warnings.
- [ ] Login and silent refresh work on a school host: the refresh cookie is set on `api.`, and a page reload stays signed in.
- [ ] Admin and bursar are forced through TOTP setup.
- [ ] API logs show your real IP from two different networks; 10 wrong passwords lock out only that IP.
- [ ] Logo upload creates `{schema}/branding/...` in R2 and shows on a report card and a receipt.
- [ ] Publishing a class makes `pdf-worker` log `documents.generate_report_cards`. Objects appear under `{schema}/report-cards/`, a parent download is served without a render, and notifications go out on `worker`, not delayed by the PDFs.
- [ ] Unpublishing discards the current cards; republishing regenerates them. The "Regenerate report cards" button works.
- [ ] Manual payment → receipt `v1` stored; reversal → `v2`; the emailed receipt matches the stored file.
- [ ] Issued transcript stored; `verify/<code>/` works without login.
- [ ] A document id from school A requested on school B returns 404.
- [ ] A Paystack test webhook reaches the API (no Cloudflare challenge) and credits the invoice.
- [ ] Email arrives from Resend with SPF and DKIM `pass` (check the headers).
- [ ] Backup object is present in `kowe-backups/<env>/`; restore drill passed and is logged.
- [ ] External port scan: only 22 (your IP) and 80/443 (Cloudflare) are open. Postgres, Redis and Dokploy are closed.
- [ ] Rollback drill: set `api` to the previous `:{env}-<sha>`, deploy, health OK, then set it back.
- [ ] Staging only: `WHATSAPP_BACKEND=console`, and the Paystack key starts with `sk_test_`.

## After completing this playbook

- [ ] Full API suite passes; tenant and platform typecheck and lint are clean; CI is green on `main`.
- [ ] `DEPLOYMENT_CHANGES.md` matches what was built (update it wherever a prompt's "built as" changed).
- [ ] CLAUDE.md "Current state" and "Stack → Infra" updated (Dokploy, R2, Cloudflare; CapRover removed).
- [ ] Monthly reminders set: restore drill, Cloudflare IP list refresh, Contabo snapshot before upgrades.
- [ ] Still open: Meta approval for the WhatsApp templates (production keeps `WHATSAPP_BACKEND=cloud` only once they're approved).
