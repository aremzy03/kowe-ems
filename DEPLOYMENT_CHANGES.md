# Kowe — Deployment Changes (Contabo Cloud VPS 20 + Dokploy + Cloudflare R2)

Status: **spec, nothing implemented yet.** Build order and agent prompts: `EMS-api/EMS-Deployment-Playbook.md`. Written 2026-12-05 against the code on
branch `security/audit-fixes`. Every change below names the files it touches as they
exist today. Turn this into a phase playbook (primer → sequenced prompts → checks)
before handing it to Cursor / Claude Code.

---

## 0. Locked decisions

| # | Decision | Choice |
|---|---|---|
| D1 | Server | Contabo **Cloud VPS 20** (6 vCPU, 12 GB RAM, ~100 GB NVMe), x86, Ubuntu 24.04, EU region |
| D2 | PaaS | **Dokploy** (Traefik + Docker Swarm under the hood) |
| D3 | Production hosts | `kowe.app` marketing · `{slug}.kowe.app` schools · `platform.kowe.app` · `api.kowe.app` |
| D4 | Staging hosts | **Separate domain** (placeholder `kowe-staging.app`, to buy): `{slug}.kowe-staging.app`, `platform.`, `api.` |
| D5 | Marketing site | **Cloudflare Workers**, built and deployed by **Workers Builds** (Cloudflare's Git integration), not GitHub Actions and not on the VPS |
| D6 | TLS | **Cloudflare proxy (orange cloud) + Cloudflare Origin Certificate** in Traefik, SSL mode *Full (strict)* |
| D7 | Image builds | **GitHub Actions → GHCR**; Dokploy only pulls and runs |
| D8 | Deploy trigger | PR merged into **`staging`** → deploys staging · PR merged into **`main`** → deploys production |
| D9 | Postgres + Redis | **Dokploy database services** (one Postgres 16 + one Redis 7 per environment) |
| D10 | Backups | Dokploy scheduled `pg_dump` → R2, **daily at 02:00 WAT, keep 30**, monthly restore drill |
| D11 | R2 scope | Report-card PDF cache · receipts · transcripts · school logo/signature · Postgres backups |
| D12 | R2 delivery | **Stream through the API.** Buckets stay private; same URLs and auth as today; no R2 CORS |
| D13 | Report-card timing | **Pre-generate on publish** in Celery; live render only as a fallback |
| D14 | Email | **Resend** over SMTP (the generic SMTP backend in `production.py` already fits) |
| D15 | Staging | Same VPS, separate Dokploy project, own DB / Redis / R2 bucket |

### Defaults (accepted 2026-12-05)

- **P1. Report cards freeze at publish.** The stored PDF is the record. Attendance edits
  after publish do *not* regenerate it automatically; an admin "Regenerate report cards"
  action does. Unpublish → stored cards are discarded; republish → regenerated.
- **P2. One generic `StoredDocument` model** for report cards, receipts and transcripts
  instead of three separate models.
- **P3. Two Celery workers**: `worker` (notifications + beat, queue `default`) and
  `pdf-worker` (queue `pdf`), so a release-night render burst never delays WhatsApp/email.
- **P4. Dokploy panel** lives at `ops.kowe.app` behind **Cloudflare Access** (free tier),
  and port 3000 is closed on the firewall.
- **P5. Migrations stay in the web container start** (`start.sh`, single API replica).
  A `migrate` role is added now so it can move to a release step when you scale.

---

## 1. What the code does today (facts this plan relies on)

- **Nothing is written to local disk.** `STORAGES['default']` is `FileSystemStorage`
  (`EMS-api/config/settings/base.py:149`) but no model has a `FileField`/`ImageField`.
- **School logo and signature are bytes in Postgres**: `SchoolProfile.logo` /
  `.signature` are `BinaryField`s (`EMS-api/academics/models.py:668-673`), read through
  `academics/school_profile.py` (`_data_uri`, line 78).
- **Every PDF is rendered on every request** with WeasyPrint:
  report cards (`assessment/report_cards.py:321`, served by `ReportCardPDFView`,
  `assessment/views.py:743`), receipts (`finance/receipts.py:174`, `_receipt_response`
  in `finance/views.py:886`, email attachment in `communications/email_service.py:397`),
  transcripts (`assessment/transcripts.py:234`, data already snapshotted in
  `IssuedTranscript.data`), timetables (`academics/timetable_views.py:438`), parent
  invite slips (`communications/parent_invite_views.py:304`).
- **Receipts are not stable across renders**: `build_receipt_context` sets
  `issued_at` to `timezone.localtime()` at render time (`finance/receipts.py:161`).
  It also reads the invoice's line items that aren't removed, the invoice total,
  the enrollment and the branding as they are at render time. WeasyPrint 68.1
  output is byte-identical for identical HTML (checked), so `issued_at` is the only
  thing that varies between two renders of unchanged data.
- **Publishing** is `publish_class_term_results` / `unpublish_class_term_results`
  (`assessment/services.py:1121`, `:1204`); scores can only change after unpublish.
  Inside the publish transaction, `transaction.on_commit(..., robust=True)` queues
  `_queue_result_published_notifications(notify_ids)`, only for the **newly**
  published summaries. `on_commit` callbacks run in registration order.
- **Celery**: one periodic job (`recheck-pending-online-payments`, hourly,
  `base.py:294`). `scripts/start.sh` already has `SERVICE_ROLE=web|worker`,
  `CELERY_BEAT`, `CELERY_CONCURRENCY`, `WEB_CONCURRENCY`, `RUN_MIGRATIONS`. The web
  role runs `collectstatic` on every start. No worker command passes `-Q`
  (`start.sh`, `docker-compose.yml:71`), so they consume Celery's default `celery` queue.
- **Branches**: only `main` exists; there is no `staging` branch yet.
- **No health endpoint** exists (`config/urls.py`).
- Production already has WhiteNoise, Redis cache, HSTS, `NUM_PROXIES`, error tracking, SMTP,
  mandatory 2FA, `JWT_SIGNING_KEY` check (`config/settings/production.py`).
- Frontend Dockerfiles exist for `tenant` and `platform` (standalone output, build-time
  `NEXT_PUBLIC_*` args). Their `deps` stage copies only `apps/tenant` and `apps/platform`
  `package.json`, but the lockfile also lists `apps/marketing`.
- `RESERVED_SLUGS` (`platform_admin/services.py:145`) has no `staging` or `ops`.

---

## 2. Backend changes (`EMS-api/`)

### B1. R2 storage foundation

1. **Dependencies** (`requirements.txt`): add `django-storages[s3]` and `boto3` (pin versions).
2. **Settings**
   - `base.py`: keep `FileSystemStorage` as the default for local/test. Add a
     `STORAGE_BACKEND` switch read from env (`filesystem` | `r2`).
   - `production.py`: when `STORAGE_BACKEND=r2`, set
     `STORAGES['default']` to `storages.backends.s3.S3Storage` with options:
     `bucket_name=R2_BUCKET`, `endpoint_url=https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com`,
     `access_key=R2_ACCESS_KEY_ID`, `secret_key=R2_SECRET_ACCESS_KEY`,
     `region_name='auto'`, `signature_version='s3v4'`, `default_acl=None`,
     `querystring_auth=True`, `file_overwrite=False`.
   - Fail at startup (`ImproperlyConfigured`) if `STORAGE_BACKEND=r2` and any R2 var is missing.
   - Gotcha to test on day one: newer boto3 versions send extra checksum headers by
     default. If R2 rejects uploads, set `AWS_REQUEST_CHECKSUM_CALCULATION=when_required`
     and `AWS_RESPONSE_CHECKSUM_VALIDATION=when_required` in the environment.
3. **Tenant-safe keys.** New tenant app `EMS-api/documents/` (added to `TENANT_APPS`);
   `documents/storage.py` is the one entry point for every read and write:
   - `tenant_key(*parts) -> str` → `"{connection.schema_name}/" + "/".join(parts)`.
     Raises if called on the public schema. **No code builds object keys by hand.**
   - `save_bytes(key, data, content_type) -> str`, `read_bytes(key) -> bytes`,
     `delete(key)`, `exists(key)`.
   - Key layout:
     ```
     {schema}/report-cards/{term_id}/{student_id}/v{n}-{sha256[:16]}-{token}.pdf
     {schema}/receipts/{payment_id}/v{n}-{token}.pdf
     {schema}/transcripts/{issued_id}/v{n}-{token}.pdf
     {schema}/branding/logo-{uuid}.{ext}
     {schema}/branding/signature-{uuid}.{ext}
     ```
4. **Streaming helper** `stored_pdf_response(doc, filename)`: reads from storage and
   returns `HttpResponse` with the same `Content-Disposition` / `Content-Length` headers
   the views send today. The frontend sees no difference (D12).
5. **Local dev**: stays on `FileSystemStorage` under `MEDIA_ROOT`; add `media/` to
   `.gitignore` and `.dockerignore`. MinIO is optional and not part of this plan.
6. **Tests**: set `STORAGE_BACKEND=filesystem` with a temporary `MEDIA_ROOT` in
   `config/settings/test.py`; add a test that a key written in tenant A cannot be read
   by `tenant_key` in tenant B.

### B2. `StoredDocument` model (`documents` app)

Fields: `id (uuid)`, `kind` (`report_card` | `receipt` | `transcript`),
`object_id (uuid)` (`TermResultSummary.pk` for report cards, `Payment.pk` for receipts,
`IssuedTranscript.pk` for transcripts; all three are UUID pks),
`term (FK, null)`, `student (FK, null)`, `version (int)`,
`storage_key`, `sha256`, `size_bytes`, `template_version` (string), `is_current (bool)`,
`created_at`, `created_by (null)`.
Each stored kind has a `TEMPLATE_VERSION` constant next to its renderer. A document whose
`template_version` doesn't match is treated as missing: rendered live, served and
stored again, so a template change refreshes files lazily with no migration.
Unique: one `is_current=True` per (`kind`, `object_id`) (conditional `UniqueConstraint`). Old versions are kept
(receipts and transcripts are records). Data is disposable, so this is a plain new
migration.

### B3. Report cards: pre-generate on publish (D13, P1)

1. **Celery task** `documents.generate_report_cards(summary_ids, schema_name)` on queue
   `pdf`, chunked (e.g. 25 students per task), `acks_late=True`, retry with backoff.
   Each student: `render_report_card_pdf(...)` → `save_bytes` → `StoredDocument`
   (`kind=report_card`, `is_current=True`, previous one set `False`).
2. **Trigger**: in `publish_class_term_results` (`assessment/services.py:1121`), inside
   the `if notify_ids:` block, register the report-card `on_commit` (also
   `robust=True`) for `notify_ids` on the line **before** the existing
   `_queue_result_published_notifications` `on_commit`. Callbacks run in registration
   order, so the PDF tasks are enqueued first and most PDFs exist when parents click.
   Already-published summaries keep their stored card.
3. **Unpublish** (`unpublish_class_term_results`, `:1204`): mark that class/term's
   report-card documents `is_current=False` and enqueue deletion of their objects.
4. **Edits after publish** that change the printed card (remarks via
   `update_term_result_remarks`, `report_cards.py:404`; school profile name, logo,
   signature or principal changes): enqueue regeneration for the affected students
   (profile change → all published cards for the **current term only**).
5. **Admin action** `POST /api/assessment/report-cards/regenerate/ {class_level, arm, term}`
   (admin only, throttled), covering attendance corrections after publish (P1).
6. **`ReportCardPDFView`** (`assessment/views.py:743`):
   - Parent, or admin/teacher on a **published** result: serve the current stored
     document if there is one.
   - No stored document yet (task still running): render live as today, return it,
     and save it so the next request is served from R2.
   - Unpublished result (admin/teacher preview): always render live, never store.
   - Permission checks stay exactly as they are and run before any storage read.

### B4. Receipts in R2

1. **Make the receipt deterministic**: replace `timezone.localtime()` for `issued_at`
   in `build_receipt_context` (`finance/receipts.py`) with a new
   `Payment.receipt_issued_at`, set in the same place the number is assigned.
   Two renders of unchanged data are then byte-identical. The receipt still reads line
   items, enrollment and branding at render time, so **the stored `v1` is what freezes
   it**. A later fallback render shows the data as it is then, and once stored it
   becomes the record.
2. **Store on issue**: `receipt_number` is assigned in exactly one place,
   `Payment.save()` (`finance/models.py:638`), which covers manual receipts, Paystack
   verify and the webhook. There, set `receipt_issued_at` and
   `transaction.on_commit` enqueue `documents.store_receipt(payment_id, schema_name)` on
   queue `pdf` → `v1`.
3. **Reversal** (`reverse_manual_payment`, `finance/services.py:1414`, and any gateway
   reversal path): enqueue a new version (`v2`, marked reversed); keep `v1`.
4. **Serve**: `_receipt_response` (`finance/views.py:886`) streams the current stored
   version, falling back to live render + store if it is missing.
5. **Email**: `communications/email_service.py:397` attaches the stored bytes instead of
   rendering again.

### B5. Transcripts in R2

1. `issue_transcript` (`assessment/transcripts.py:282`): after commit, enqueue
   `documents.store_transcript(issued_id, schema_name)` → render from `IssuedTranscript.data` → store.
2. `issued/<id>/pdf/` views stream the stored file; fallback is live render + store.
3. Revocation keeps today's behaviour; the stored file stays as the record of what was issued.
4. **Preview** (`preview/<student>/`) is always live and never stored.

### B6. Logo and signature move to R2

1. `SchoolProfile` (`academics/models.py:648`): replace `logo` / `signature`
   `BinaryField`s with `logo_key` / `signature_key` (`CharField`, blank). Keep
   `*_content_type` and `*_updated_at`. New migration (data is disposable).
2. `academics/school_profile.py`: upload (after the existing size, type and resize
   checks) → `save_bytes(tenant_key('branding', ...))`, then delete the previous object.
   `branding_context()` is the single function every PDF and email uses
   (report cards, receipts, transcripts). It reads bytes through a **Redis cache** keyed by
   `schema + key + updated_at` (TTL 1 day), so PDF rendering does not call R2 every time.
3. Update `academics/admin.py`, `academics/todos.py`, the setup checklist, and the tests
   (`academics/test_school_profile.py`, `academics/test_setup.py`) that read the old fields.
4. A logo or signature change triggers report-card regeneration (B3.4).

### B7. Health endpoints

- `GET /api/health/` checks only that the process is up (no DB) and returns the image's
  release (`KOWE_RELEASE`, from `--build-arg GIT_SHA`). `GET /api/health/ready/`
  checks a DB `SELECT 1` on public, a Redis `PING` and the storage backend (cheap `exists`).
- Both skip tenant resolution (the middleware returns before any Tenant query), auth
  and throttling.
- Add `SECURE_REDIRECT_EXEMPT = [r'^api/health/']` in `production.py`. Otherwise
  `SECURE_SSL_REDIRECT` sends a 301 to the plain-HTTP container healthcheck.
- Health checks inside the container send `Host: api.kowe.app`, or add `localhost`
  to `ALLOWED_HOSTS` **only for** the health path (simplest: include `localhost` in
  `ALLOWED_HOSTS`, since the API is only reachable through Traefik anyway).

### B8. Process tuning (`scripts/start.sh`, `Dockerfile`)

1. **Gunicorn**: add `--max-requests 1000 --max-requests-jitter 100` (keeps
   WeasyPrint memory growth in check) and `--worker-tmp-dir /dev/shm`.
   Prod `WEB_CONCURRENCY=5`, staging `2`. Keep `--timeout 60`.
2. **Celery queues** (P3): `CELERY_TASK_ROUTES` in `base.py` sends every `documents.*` task
   to `pdf`, everything else to `default`.
   `start.sh` worker role takes `CELERY_QUEUES` (default `default,pdf`, so a single local worker serves both) and passes `-Q`.
   Add `CELERY_MAX_TASKS_PER_CHILD` (pdf worker: 50).
   Setting `CELERY_TASK_DEFAULT_QUEUE='default'` renames the default queue from
   `celery`, so **every** worker command (`start.sh`, `docker-compose.yml`) must pass
   `-Q` in the same change, or it silently ignores `pdf`.
3. **New `SERVICE_ROLE=migrate`**: runs `migrate_schemas --noinput` and exits (P5).
4. **Non-root user** in `EMS-api/Dockerfile` (uid 10001, `USER`; `/app` stays root-owned and read-only to it) and gunicorn
   bound to port 8000 instead of 80 (non-root cannot bind 80). Update `EXPOSE` and the
   Dokploy port.
   **`collectstatic` moves to build time** (before `USER`), so nothing under `/app`
   has to be writable and startup is faster. Production settings import with only
   build-only dummies (checked): `SECRET_KEY`, `JWT_SIGNING_KEY` (32+ chars), `DB_NAME`,
   `DB_USER`, `DB_PASSWORD`, set inline in that `RUN` step only. `start.sh` web drops
   its `collectstatic`.
5. **Celery beat schedule file**: keep `/tmp/celerybeat-schedule` (beat runs in exactly
   one container, `worker`).

### B9. Settings and env additions

- `production.py`:
  - `DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE', 60)` and
    `CONN_HEALTH_CHECKS = True`. `django-tenants` sets `search_path` per request, so
    persistent connections are safe. **Never** put a transaction-mode pooler in front.
  - Error tracking tagged with the environment: PostHog, `KOWE_ENVIRONMENT`
    (see `EMS-api/EMS-PostHog-Playbook.md`).
  - `SECURE_REDIRECT_EXEMPT` (B7).
- `platform_admin/services.py` `RESERVED_SLUGS`: add `staging`, `ops`, `dokploy`,
  `cdn`, `files`, `assets`, `traefik`, `www2` (`status`, `www`, `api`, `platform` are
  already reserved).
- `.env.example`: add every new variable from §6 with comments.

### B10. Client IP behind Cloudflare + Traefik

- Traffic path: browser → Cloudflare → Traefik → gunicorn. `NUM_PROXIES=2`.
- Traefik must trust `X-Forwarded-For` **only from Cloudflare IP ranges** (I6), or it
  overwrites the header with Cloudflare's IP. Otherwise throttles and the login lockout
  (`accounts/throttles.py`) would treat all users as one IP.
- The firewall allows 80/443 **only from Cloudflare ranges** (I1), so nobody can bypass
  Cloudflare and spoof the header.
- Verification: log `request.META['REMOTE_ADDR']`, `X-Forwarded-For` and the throttle
  identity on staging from two different networks.

---

## 3. Frontend changes (`EMS-frontend/`)

- **F1. Dockerfile `deps` stage** (`apps/tenant/Dockerfile`, `apps/platform/Dockerfile`):
  also `COPY apps/marketing/package.json apps/marketing/`, so `npm ci` matches the
  lockfile's three workspaces. Verify with a clean `docker build`.
- **F2. Build arguments per environment** (`.env.production.example` becomes two blocks):

  | Arg | Production | Staging |
  |---|---|---|
  | `NEXT_PUBLIC_TENANT_API_URL` / `NEXT_PUBLIC_PLATFORM_API_URL` | `https://api.kowe.app` | `https://api.kowe-staging.app` |
  | `NEXT_PUBLIC_ROOT_DOMAIN` | `kowe.app` | `kowe-staging.app` |
  | `NEXT_PUBLIC_PLATFORM_HOST` | `platform.kowe.app` | `platform.kowe-staging.app` |
  | `NEXT_PUBLIC_PLATFORM_ORIGIN` | `https://platform.kowe.app` | `https://platform.kowe-staging.app` |
  | `NEXT_PUBLIC_USE_MOCKS` | `false` | `false` |

  Frontend images are therefore **built per environment** (values are compiled in).
- **F3. `getTenantSlug`** (`apps/tenant/src/lib/api/tenant.ts`): return `null` for
  `api.`, `ops.` and `www.` hosts as well as root and platform. This matches the
  reserved slugs (B9).
- **F4. Marketing (Workers Builds)**: the `kowe-marketing` Worker is connected to the
  repo through Cloudflare Workers Builds (root `EMS-frontend/apps/marketing`, build
  `npm run build`, production branch `main`, deploy `npx wrangler deploy`, other
  branches `npx wrangler versions upload`). `NEXT_PUBLIC_SCHOOL_DOMAIN=kowe.app`,
  `NEXT_PUBLIC_TALLY_FORM_URL`, `NEXT_PUBLIC_WHATSAPP_NUMBER` and
  `NEXT_PUBLIC_CONTACT_EMAIL` are Workers Builds build variables. Attach custom domains
  `kowe.app` and `www.kowe.app` (redirect www → apex) in the Workers dashboard. No
  staging marketing. (Changed 2026-12-08: was a GitHub Actions job; removed so only
  one pipeline deploys the Worker.)
- **F5. Downloads**: no change. PDFs still come from the same API URLs (D12).
- **F6. Container healthchecks**: a tiny `/api/health` route handler in each app
  (returns 200 without tenant logic), used by a `HEALTHCHECK` that runs `node -e fetch(...)`.
  The tenant middleware (`apps/tenant/src/middleware.ts`) already lets it through: it
  only sets a header when a slug exists and never redirects.

---

## 4. Infrastructure (Contabo · Dokploy · Cloudflare)

### I1. Server preparation (Contabo)
- Ubuntu 24.04, SSH key only (`PasswordAuthentication no`, `PermitRootLogin prohibit-password`),
  a non-root sudo user, `unattended-upgrades`, `fail2ban`, timezone `Africa/Lagos`.
- 4 GB swap file (safety net, `vm.swappiness=10`).
- `ufw`: 22 from your IP(s); 80/443 from **Cloudflare IPv4/IPv6 ranges only**
  (script that refreshes them from `https://www.cloudflare.com/ips-v4` / `-v6`);
  deny everything else, **including 3000 (Dokploy UI)** after I2.
  Docker can bypass `ufw` for published ports, so publish **no** container ports except
  Traefik's 80/443.
- Turn on Contabo's snapshot before installing Dokploy and before every major change.

### I2. Dokploy
- Install Dokploy, create the admin with 2FA, set the panel domain to `ops.kowe.app` (P4),
  then close port 3000.
- Cloudflare Zero Trust → Access application for `ops.kowe.app` (email one-time PIN,
  your address only).
- Registry: add GHCR with a **classic** PAT scoped to `read:packages` only (GHCR does not accept fine-grained PATs).
- Notifications: deploy failures and backup failures to email (or Telegram).

### I3. Dokploy projects and services

**Project `kowe-prod`** (and the same in **`kowe-staging`** with staging values):

| Service | Type | Image / command | Port | Memory limit (prod / staging) |
|---|---|---|---|---|
| `postgres` | Dokploy Postgres 16 | — | internal | 2 GB / 512 MB |
| `redis` | Dokploy Redis 7, password set, `maxmemory 256mb`, `noeviction` | — | internal | 300 MB / 128 MB |
| `api` | App from GHCR | `ghcr.io/<you>/kowe-api:<env>`, `SERVICE_ROLE=web` | 8000 | 1.2 GB / 512 MB |
| `worker` | App | same image, `SERVICE_ROLE=worker`, `CELERY_BEAT=true`, `CELERY_QUEUES=default`, `CELERY_CONCURRENCY=2` | — | 600 MB / 300 MB |
| `pdf-worker` | App | same image, `SERVICE_ROLE=worker`, `CELERY_QUEUES=pdf`, `CELERY_CONCURRENCY=2`, `CELERY_MAX_TASKS_PER_CHILD=50` | — | 900 MB / 400 MB |
| `tenant` | App | `ghcr.io/<you>/kowe-tenant:<env>` | 3000 | 400 MB / 256 MB |
| `platform` | App | `ghcr.io/<you>/kowe-platform:<env>` | 3001 | 300 MB / 200 MB |

Postgres tuning (prod, custom command/config): `shared_buffers=2GB`,
`effective_cache_size=6GB`, `work_mem=16MB`, `maintenance_work_mem=256MB`,
`max_connections=100`. Neither database gets a public port.

**RAM budget**: prod ≈ 5.7 GB, staging ≈ 2.3 GB, Dokploy + Traefik ≈ 0.7 GB,
OS ≈ 0.5 GB → **≈ 9.2 GB of 12 GB**, leaving room for spikes. No image builds run on the box (D7).

### I4. Routing (Traefik via Dokploy domains)
- `api.kowe.app` → `api:8000`
- `platform.kowe.app` → `platform:3001`
- `ops.kowe.app` → Dokploy panel
- **Wildcard** `{slug}.kowe.app` → `tenant:3000`. Dokploy's domain form may not accept a
  wildcard. If it doesn't, add a Traefik dynamic config file (Dokploy → Traefik → File
  System) with a router rule
  `HostRegexp(`^[a-z0-9-]+\.kowe\.app$`)` (Traefik v3 syntax), `priority: 1`, so the
  explicit hosts above (higher priority) win. The file's service URL must use the
  tenant app's **Swarm service name** (Dokploy's *App Name*, e.g.
  `kowe-prod-tenant-ab12cd`), reached over `dokploy-network`, not the label `tenant`.
  This is the least certain infrastructure step, so prove it on staging first (full
  YAML in playbook S5).
- The same set for `kowe-staging.app` in the staging project.

### I5. TLS (D6)
- Cloudflare → SSL/TLS → Origin Server: create an Origin Certificate for
  `kowe.app, *.kowe.app` (and one for `kowe-staging.app, *.kowe-staging.app`).
- Put cert and key into Traefik's dynamic config (`tls.certificates`) and remove the
  Let's Encrypt resolver from these routers.
- SSL mode **Full (strict)**, *Always Use HTTPS* on, minimum TLS 1.2.
- Optional hardening: *Authenticated Origin Pulls* (mTLS from Cloudflare to Traefik).

### I6. Traefik forwarded headers
- On the `websecure` (and `web`) entrypoints set `forwardedHeaders.trustedIPs` to the
  Cloudflare ranges (same list as the firewall). Required for B10.

### I7. Cloudflare zone settings (`kowe.app`, then the staging zone)
- DNS (all **proxied**): `api`, `platform`, `ops`, `*` → VPS IPv4 (and AAAA if used).
  Apex and `www` are attached to the marketing Worker.
- Cache rules: **bypass** for `api.kowe.app/*`; cache `/_next/static/*` on tenant and
  platform hosts (immutable, 1 year).
- WAF: a skip rule for `api.kowe.app/api/webhooks/paystack/` (no Bot Fight / challenge),
  or Paystack webhooks will be blocked. Turn Bot Fight Mode off, or make sure the skip rule wins.
- Rate-limit rule (free tier allows one): `api.kowe.app/api/auth/*`, for example
  20 requests per 10 s per IP. This adds to the DRF throttles.

### I8. R2
- Buckets: `kowe-prod-files`, `kowe-staging-files`, `kowe-backups`
  (with prefixes `prod/` and `staging/`). Location hint: Western Europe. **No public access,
  no custom domain** (D12).
- API tokens, each scoped to its bucket, Object Read & Write: one for prod files, one for
  staging files, one for backups. Backups use a separate token, so a leaked app key cannot
  delete backups.
- Lifecycle on `kowe-backups`: delete after 35 days (Dokploy also keeps 30; this is a safety net).
- Usage estimate: report cards ≈ 150–300 KB × 1,000 students × 3 terms ≈ 0.5–1 GB a year
  per school. Free tier is 10 GB, then $0.015/GB-month, with no egress fees.

### I9. Backups (D10)
- Dokploy → Destinations: S3-compatible, R2 endpoint, `kowe-backups` bucket.
- Prod Postgres: schedule `0 1 * * *` (01:00 UTC = 02:00 WAT), keep 30, prefix `prod/`.
- Staging Postgres: weekly, keep 4, prefix `staging/`.
- `pg_dump` covers **all schemas** (public plus every tenant), so check that the dump
  isn't limited to `public`.
- **Monthly restore drill**: restore the latest dump into a scratch Postgres container,
  then run `python manage.py check` plus a tenant row count against it. Write the
  result in a log.
- R2 objects (PDFs, logos) are not backed up separately. Report cards and receipts can
  be regenerated from the DB; logos have to be re-uploaded. Accept this for now.

### I10. Email (Resend, D14)
- Verify `kowe.app` in Resend (SPF, DKIM and the return-path records go in Cloudflare
  DNS). Add DMARC `p=none` first, then tighten it.
- SMTP: `EMAIL_HOST=smtp.resend.com`, `EMAIL_PORT=465`, `EMAIL_USE_SSL=True`,
  `EMAIL_HOST_USER=resend`, `EMAIL_HOST_PASSWORD=<API key>`.
  `DEFAULT_FROM_EMAIL="Kowe <noreply@kowe.app>"`.
- Staging uses a separate Resend API key and `noreply@kowe-staging.app` (verify that
  domain too), or the same domain with a `staging` sender name.

### I11. Paystack and WhatsApp
- Prod webhook URL: `https://api.kowe.app/api/webhooks/paystack/` with the live secret
  key. Staging: `https://api.kowe-staging.app/api/webhooks/paystack/` with the test key.
  Paystack allows one webhook URL per mode, which fits.
- Callback URL: leave the dashboard field **empty**. The API sends `callback_url`
  (and `metadata.cancel_action`) with every transaction, built from the school and
  `TENANT_FRONTEND_ORIGIN_TEMPLATE`: `https://{slug}.<domain>/parent/fees/result`
  (`finance.services.payment_return_url`). One dashboard URL can't serve every
  school's subdomain.
- WhatsApp Cloud API: production token only in prod; staging keeps
  `WHATSAPP_BACKEND=console` (or a test number).

### I12. Monitoring
- PostHog (errors, replay, analytics): one EU project, `KOWE_ENVIRONMENT=production|staging`
  on the API and `NEXT_PUBLIC_KOWE_ENVIRONMENT` on the frontends. See
  `EMS-api/EMS-PostHog-Playbook.md`.
- UptimeRobot (free): `https://api.kowe.app/api/health/ready/`,
  `https://platform.kowe.app/api/health`, one real school host (`/api/health`),
  `https://kowe.app/`.
- Dokploy container metrics, with alerts on restarts.
- Celery: alert when the `pdf` queue grows past a threshold (a simple beat task that
  reports queue length as a PostHog event, with a PostHog alert on it).

---

## 5. CI/CD (GitHub Actions, D7 + D8)

- **Branches**: `staging` and `main` are protected and require a PR plus green checks.
  Flow: feature branch → PR to `staging` → merge (deploys staging) → PR `staging → main`
  → merge (deploys production).

- **`.github/workflows/ci.yml`** (on every PR):
  - API: `pip install -r requirements.txt`, `pytest -q -p no:cacheprovider`. The suite
    runs on SQLite (`config/settings/test.py`), so no Postgres service is needed.
  - Frontend: `npm ci`, `npm run lint`, `npm run build:tenant`, `npm run build:platform`.

- **`.github/workflows/deploy.yml`** (on push to `staging` or `main`):
  1. Work out `ENV` (`staging` | `prod`) from the branch and load that environment's
     build args from GitHub **Environments** (`staging`, `production`; production
     requires manual approval if you want a second gate).
  2. Build with `docker/build-push-action` and `linux/amd64`, using the GHA cache:
     Every image gets the floating `:<env>` tag (what Dokploy runs) and `:<env>-<sha7>`
     (kept for rollback). The API image also gets `--build-arg GIT_SHA=<sha7>`.
     - `kowe-api` (context `EMS-api/`)
     - `kowe-tenant` (context `EMS-frontend/`, `-f apps/tenant/Dockerfile`,
       build args per F2)
     - `kowe-platform` (same, `apps/platform/Dockerfile`)
  3. Deploy: call the Dokploy API (`POST /api/application.deploy`, `x-api-key`, plus the
     Cloudflare Access service-token headers, since `ops.kowe.app` is behind Access) for `api`, `worker`, `pdf-worker`,
     `tenant`, `platform` of that environment; each deploy re-pulls the `:<env>` tag. Put the
     API first and wait until `/api/health/` reports the new release and
     `/api/health/ready/` is 200 before deploying the workers and frontends.
  4. Post-deploy smoke test: `curl` health endpoints and one tenant host. On failure,
     the job fails and Dokploy notifies.
- **Rollback**: point the Dokploy app at the previous `:<env>-<sha7>` tag and deploy;
  switch back to `:<env>` once the fix is merged (runbook: `EMS-api/DEPLOYMENT.md`).
  Keep the last 10 tags; a GHCR retention policy cleans up the rest.
- **Migrations**: run on API container start (P5). Rule for every playbook: migrations
  must be backward compatible with the previous image for one deploy (expand, then
  contract), because workers can briefly run old code against the new schema.

---

## 6. Environment variables (API containers)

Shared by `api`, `worker` and `pdf-worker` in each project (Dokploy project-level env).
`<…>` = secret.

```
DJANGO_SETTINGS_MODULE=config.settings.production
SECRET_KEY=<50+ random>
JWT_SIGNING_KEY=<32+ random, different>
ALLOWED_HOSTS=api.kowe.app,localhost
DB_NAME=kowe  DB_USER=kowe  DB_PASSWORD=<…>  DB_HOST=<dokploy postgres service name>  DB_PORT=5432
DB_CONN_MAX_AGE=60
REDIS_URL=redis://default:<…>@<dokploy redis service>:6379/0
CACHE_URL=redis://default:<…>@<dokploy redis service>:6379/1

NUM_PROXIES=2
AUTH_COOKIE_SECURE=True
AUTH_REFRESH_COOKIE_SAMESITE=Strict
AUTH_COOKIE_DOMAIN=
CSRF_COOKIE_DOMAIN=.kowe.app
CSRF_TRUSTED_ORIGINS=https://*.kowe.app,https://platform.kowe.app
CORS_ALLOWED_ORIGINS=https://platform.kowe.app
CORS_ALLOWED_ORIGIN_REGEXES=^https://[a-z0-9-]+\.kowe\.app$
TENANT_FRONTEND_ORIGIN_TEMPLATE=https://{slug}.kowe.app
TENANT_ROOT_DOMAIN=kowe.app
TENANT_FRONTEND_SCHEME=https
TENANT_FRONTEND_PORT=
PLATFORM_FRONTEND_ORIGIN=https://platform.kowe.app
DJANGO_ADMIN_PATH=<non-obvious>/
SECURE_HSTS_SECONDS=300            # raise to 31536000 after a week without issues
SECURE_HSTS_INCLUDE_SUBDOMAINS=False

STORAGE_BACKEND=r2
R2_ACCOUNT_ID=<…>
R2_BUCKET=kowe-prod-files
R2_ACCESS_KEY_ID=<…>
R2_SECRET_ACCESS_KEY=<…>

PAYSTACK_SECRET_KEY=<sk_live_…>
PAYSTACK_STUB_GATEWAY=False
PLATFORM_COMMISSION_PCT=5.00

EMAIL_HOST=smtp.resend.com  EMAIL_PORT=465  EMAIL_USE_SSL=True  EMAIL_USE_TLS=False
EMAIL_HOST_USER=resend  EMAIL_HOST_PASSWORD=<resend key>
DEFAULT_FROM_EMAIL=Kowe <noreply@kowe.app>

WHATSAPP_BACKEND=cloud
WHATSAPP_ACCESS_TOKEN=<…>  WHATSAPP_PHONE_NUMBER_ID=<…>  WHATSAPP_BUSINESS_ACCOUNT_ID=<…>

POSTHOG_PROJECT_TOKEN=<phc_…>  POSTHOG_HOST=https://eu.i.posthog.com
KOWE_ENVIRONMENT=production
```
Per service: `SERVICE_ROLE`, `WEB_CONCURRENCY`, `CELERY_BEAT`, `CELERY_QUEUES`,
`CELERY_CONCURRENCY`, `CELERY_MAX_TASKS_PER_CHILD`, `PORT=8000`.
Staging: the same keys with `kowe-staging.app`, `kowe-staging-files`, `sk_test_…`,
`WHATSAPP_BACKEND=console`, `KOWE_ENVIRONMENT=staging`, `WEB_CONCURRENCY=2`.

---

## 7. Suggested order of work

0. **Branches**: merge `security/audit-fixes` into `main`, create `staging` from `main`,
   and cut the deployment feature branch from `staging`.
1. **Code, local**: B1 → B2 → B6 → B3 → B4 → B5 (storage first, then each document
   type), with tests passing on `FileSystemStorage`.
2. **Code, ops**: B7, B8, B9, F1, F3, F6, then the CI workflow (`ci.yml`).
3. **Accounts**: buy the staging domain; Cloudflare zones; R2 buckets and tokens;
   Resend domains; GHCR PAT.
4. **Server**: I1 → I2 → I5/I6 → I3 (staging project first) → I4 → I7.
5. **Pipeline**: `deploy.yml`; merge to `staging`; run the staging checklist (§8).
6. **Production**: create the prod project, run the backup schedule and one restore
   drill **before** the first real school, then merge `staging → main`.

## 8. Verification checklist (run on staging, then on prod)

- [ ] `https://api.<domain>/api/health/ready/` returns 200; the container healthcheck is green.
- [ ] Creating a school at `platform.` makes `{slug}.<domain>` load over HTTPS with a valid certificate.
- [ ] Login and refresh-cookie flow work on a school host (cookie on `api.`, SameSite Strict).
- [ ] Admin and bursar are forced through TOTP setup.
- [ ] Logs show the real client IP (two different networks), and the login lockout triggers per IP, not globally.
- [ ] Logo upload creates an object at `{schema}/branding/...` in R2; it shows on a report card.
- [ ] Publishing a class queues `pdf` tasks, objects appear at `{schema}/report-cards/...`, parents download the stored file, and the API logs show no WeasyPrint render.
- [ ] Unpublishing removes the current documents; republishing regenerates them.
- [ ] Manual payment → receipt `v1` stored; reversal → `v2` stored; the emailed receipt matches the stored file.
- [ ] Issuing a transcript stores the PDF; the verify endpoint still works without login.
- [ ] Tenant isolation: a document id from school A requested on school B returns 404.
- [ ] Paystack test webhook reaches the API through Cloudflare (no challenge page) and credits the invoice.
- [ ] Email arrives from Resend with SPF and DKIM passing.
- [ ] Nightly backup object appears in `kowe-backups/prod/`; restore drill passes.
- [ ] Port scan from outside: only 22 (your IP), 80 and 443 (Cloudflare) are open; the Postgres, Redis and Dokploy ports are closed.
- [ ] `docker stats` under a k6 report-release test stays within the memory limits in I3.

## 9. Out of scope / still open

- Meta approval of WhatsApp templates (`kowe_parent_invite_v2` and the Phase 5 templates).
- Point-in-time recovery (WAL archiving). Daily dumps mean up to 24 h of data loss is accepted for the pilot.
- Moving timetable and invite-slip PDFs into R2 (cheap to render, no record value).
- A k6 load-test script for the report-card release scenario.
