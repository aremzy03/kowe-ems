# EMS-api

## Phase 0 — local development (tenants + Docker)

Settings module: `config.settings.local` (also the `manage.py` default). Use the project `.venv` and `.env`. Postgres for this machine is typically the `ems-postgres` container on **host port 5433** (5432 was already in use). `docker-compose.yml` uses `${DB_PORT:-5433}` so it stays aligned with `.env`.

### Shared schema migrations

```bash
source .venv/bin/activate
export DJANGO_SETTINGS_MODULE=config.settings.local
python manage.py migrate_schemas --shared
```

This applies public-schema apps (`platform_admin`, `accounts`, auth, JWT blacklist, etc.).

### Create a local tenant

```bash
python manage.py create_test_tenant "Test Academy" testacademy
```

That creates:

- a `Tenant` whose `schema_name` is derived from the subdomain (`testacademy`; hyphens become underscores)
- a primary `Domain` of `testacademy.localhost`

### Tenant schema migrations

```bash
python manage.py migrate_schemas --tenant
```

`create_test_tenant` also auto-creates the schema and runs tenant migrations on save (`TenantMixin.auto_create_schema`). Re-running `--tenant` is idempotent and confirms `memberships` (and other tenant apps) are applied. Placeholder apps with no models (`academics`, `assessment`, `attendance`, `finance`, `communications`) may add **no extra tables**; `memberships_schoolmembership` must exist.

### Single API host + tenant header (Phase 0.1)

The API is **one host**. django-tenants still uses per-school schemas; `HeaderTenantMiddleware` selects the schema from:

1. JWT claim `tenant_schema` (authenticated requests)
2. Header `X-Tenant-Slug` (pre-auth: login, signup, invite accept)
3. Otherwise 400 `Tenant identification required` — except `/api/auth/`, `/api/platform/`, and `/api/webhooks/` which stay on the public schema

Do **not** call `http://testacademy.localhost:8000/` to pick a school. Run the API on localhost (or `api.localhost`):

```bash
python manage.py runserver 127.0.0.1:8000
# or: python manage.py runserver api.localhost:8000
```

School UI stays on a frontend subdomain (`http://testacademy.localhost:3000`). Every school API call must send:

```http
X-Tenant-Slug: testacademy
```

The slug is the first label of the frontend hostname (`testacademy` from `testacademy.localhost`) and is looked up against `Domain` / `Tenant.schema_name`.

**Frontend `/etc/hosts` (SPA only, not the API):**

```text
127.0.0.1  testacademy.localhost
127.0.0.1  api.localhost
```

Invite emails use `TENANT_FRONTEND_ORIGIN_TEMPLATE` (local default `http://{slug}.localhost:3000`).

Paystack webhooks POST to the same API host: `POST /api/webhooks/paystack/` (no tenant header; tenant is the subaccount code in the payload).

### Docker Compose

Services: `web` (Django), `db` (`postgres:16`), `redis`. Env comes from `.env`; compose overrides `DB_HOST=db` and `REDIS_URL` for in-network access. `web` waits for the `db` healthcheck.

If `ems-postgres` is already bound to 5433, skip starting `db` or stop that container first:

```bash
docker compose up --build
# or, using existing host Postgres on 5433:
docker compose up --build web redis
```

Compose is for local development only: `web` runs `runserver` and `worker` runs Celery with `config.settings.local`.

### Production (Dokploy)

Production runs on a VPS with Dokploy (Traefik) behind Cloudflare; stored documents go to Cloudflare R2. GitHub Actions builds the images, pushes them to GHCR and asks Dokploy to deploy them.

- **Runbook** (pipeline, GitHub Environment variables and secrets, rollback): [`DEPLOYMENT.md`](DEPLOYMENT.md)
- **Playbook** (code prompts, then the manual infrastructure steps): [`EMS-Deployment-Playbook.md`](EMS-Deployment-Playbook.md)
- **Spec and reasoning**: [`../DEPLOYMENT_CHANGES.md`](../DEPLOYMENT_CHANGES.md)

One image (root `Dockerfile`, Python 3.12-slim, non-root, port 8000) runs as three Dokploy apps per environment. Its entrypoint, `scripts/start.sh`, picks the process from `SERVICE_ROLE`:

| App | `SERVICE_ROLE` | What runs |
|---|---|---|
| `api` (HTTP, port 8000) | `web` (default) | `migrate_schemas` (unless `RUN_MIGRATIONS=false`), then gunicorn on `$PORT` |
| `worker` | `worker`, `CELERY_QUEUES=default`, `CELERY_BEAT=true` | Celery (notifications, periodic jobs) |
| `pdf-worker` | `worker`, `CELERY_QUEUES=pdf`, `CELERY_MAX_TASKS_PER_CHILD=50` | Celery (report cards, receipts, transcripts) |
| one-off | `migrate` | `migrate_schemas`, then exit |

All default to `config.settings.production`; the full variable list with comments is `.env.production.example`. Static files are collected at build time and served by WhiteNoise. Health: `GET /api/health/` (liveness, reports the release) and `/api/health/ready/` (database, cache, storage).

One-off commands run through the same entrypoint, e.g. `./scripts/start.sh python manage.py createsuperuser`.

The frontends have their own Dockerfiles: `EMS-frontend/apps/tenant/Dockerfile` (port 3000) and `EMS-frontend/apps/platform/Dockerfile` (port 3001). Both build from `EMS-frontend/` and take `NEXT_PUBLIC_*` as build args; see `EMS-frontend/.env.production.example`.

### WeasyPrint (report card PDFs)

Report cards use [WeasyPrint](https://weasyprint.org/). Pip alone is not enough — Pango (and related libs) must be on the system.

**Docker:** the root `Dockerfile` installs the Debian packages WeasyPrint documents for wheels (`libpango-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz-subset0`, plus `fonts-dejavu-core` and GDK Pixbuf). Rebuild the image after pulling those changes.

**Local (WSL / Debian / Ubuntu) inside the project venv:**

```bash
sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
  libgdk-pixbuf-2.0-0 fonts-dejavu-core
source .venv/bin/activate
pip install -r requirements.txt   # includes weasyprint==68.1
```

Smoke-test: `python -c "from weasyprint import HTML; HTML(string='<h1>ok</h1>').write_pdf()"`

PDF endpoint: `GET /api/assessment/report-cards/?student=<uuid>&term=<uuid>` (downloadable attachment). Ranks/averages come from `TermResultSummary` — run class recompute first. Attendance is compute-on-read from daily marks; with no records the PDF shows “Attendance data not available” (not zeros).

---

## JWT refresh cookie (Prompt 5)

| Setting | Value |
|---|---|
| Cookie name | `refresh_token` |
| Flags | httpOnly, SameSite=`AUTH_REFRESH_COOKIE_SAMESITE` (default Strict) |
| Path | `/api/auth/` (sent only to login / refresh / logout) |
| Domain | Host-only on the **API host** unless `AUTH_COOKIE_DOMAIN` is set |
| Secure | `AUTH_COOKIE_SECURE` — **True in production**, **False in `local.py`** so `http://localhost` can set the cookie |

Access tokens are 15 minutes and returned in JSON only (and include `tenant_schema`). Refresh tokens are 7 days, cookie-only (not in the JSON body). Token rotation + blacklist is enabled on refresh; logout blacklists the current refresh token.

Production (`schoola.yourapp.com` → `api.yourapp.com`) is same-site: Strict host-only refresh cookies work. Set `CSRF_COOKIE_DOMAIN=.yourapp.com` so the SPA can read `csrftoken` and send `X-CSRFToken`. Local `testacademy.localhost:3000` → `localhost:8000` is **cross-site**; the refresh cookie will not be sent with SameSite=Strict.

Auth URLs: `/api/auth/login/`, `/api/auth/refresh/`, `/api/auth/logout/`, `/api/auth/verify/`.
Refresh and logout require a CSRF header (`X-CSRFToken`) matching Django’s `csrftoken` cookie (set on login). Bearer JWT API calls remain CSRF-exempt.

---

## CORS, auth throttles, and error tracking (Prompt 7)

**CORS:** `CORS_ALLOWED_ORIGINS` is a comma-separated env list; `CORS_ALLOWED_ORIGIN_REGEXES` covers school frontend subdomains (e.g. `^https://[\\w-]+\\.yourapp\\.com$`). Credentials are always allowed so the refresh cookie can be sent. `X-Tenant-Slug` is in `CORS_ALLOW_HEADERS`. Production hard-sets `CORS_ALLOW_ALL_ORIGINS=False`. Local defaults to `CORS_ALLOW_ALL_ORIGINS=True` (convenience); set it `False` in `.env` to use the explicit list / regexes. `CSRF_TRUSTED_ORIGINS` accepts Django wildcards (`https://*.yourapp.com`, `http://*.localhost:3000`).

**Throttles:** see `accounts/throttles.py`. A school shares one IP, so the per-IP limits only stop floods; guessing is limited per account.

| Limit | Default | Setting |
|---|---|---|
| Login, 2FA verify, signup, invite accept, password reset (shared), per IP | 60/min | `AUTH_THROTTLE_RATE` |
| Token refresh, per IP | 300/min | `AUTH_REFRESH_THROTTLE_RATE` |
| Wrong passwords per account, then locked for 15 minutes | 10 | `LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_SECONDS` |
| Reset or signup emails per address, per endpoint | 5/hour | `AUTH_EMAIL_THROTTLE_RATE` |
| Password and authenticator checks per signed-in user | 5/min | `AUTH_USER_THROTTLE_RATE` |

Wrong authenticator codes also add a growing delay per device (django-otp).

**Error tracking and analytics (PostHog):** on in any environment where `POSTHOG_PROJECT_TOKEN` is set (EU cloud, `POSTHOG_HOST`), off when it is empty, so local dev, tests and CI send nothing. It captures:

- Unhandled view errors and DRF 5xx, through PostHog's Django middleware and DRF exception handler.
- Celery task failures (final failure only, tagged with the task's `schema_name` and school).
- Anything logged with `logger.exception(...)`.
- Product events sent through `config/analytics.py`, the only module that imports the SDK.

Every event carries `environment` (`KOWE_ENVIRONMENT`) and `release` (`KOWE_RELEASE`), plus the `school` group inside a tenant. No child data in events: see `EMS-PostHog-Playbook.md`, D8.
