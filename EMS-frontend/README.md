# EMS Frontends (monorepo)

npm workspaces with two Next.js apps wired to EMS-api:

| App | Path | Local URL |
|---|---|---|
| Tenant (school) | `apps/tenant` | `http://testacademy.localhost:3000` |
| Platform admin | `apps/platform` | `http://platform.localhost:3001` |
| API (single host) | — | `http://localhost:8000` |

Add to `/etc/hosts` (or rely on `*.localhost` resolution):

```
127.0.0.1 testacademy.localhost
127.0.0.1 platform.localhost
```

Do **not** use `testacademy.localhost:8000` as the API base. Tenant selection is `X-Tenant-Slug`, not Host on the API.

## Env

**Tenant** — copy `apps/tenant/.env.local.example` → `apps/tenant/.env.local`:

```
NEXT_PUBLIC_TENANT_API_URL=http://localhost:8000
NEXT_PUBLIC_PLATFORM_API_URL=http://localhost:8000
NEXT_PUBLIC_ROOT_DOMAIN=localhost
NEXT_PUBLIC_PLATFORM_HOST=platform.localhost
NEXT_PUBLIC_PLATFORM_ORIGIN=http://platform.localhost:3001
# NEXT_PUBLIC_USE_MOCKS=true
```

**Platform** — copy `apps/platform/.env.local.example` → `apps/platform/.env.local`:

```
NEXT_PUBLIC_PLATFORM_API_URL=http://localhost:8000
NEXT_PUBLIC_ROOT_DOMAIN=localhost
```

## Run

```bash
npm install          # from repo root
npm run dev:tenant   # http://testacademy.localhost:3000
npm run dev:platform # http://platform.localhost:3001
```

`npm run dev` starts the tenant app only.

Dev ping: `http://testacademy.localhost:3000/dev/api-ping` (shows `X-Tenant-Slug` in Network).

## Auth + tenant

See `docs/API_MAPPING.md` and `docs/INTEGRATION.md`.

School calls always send `X-Tenant-Slug` (first hostname label). Platform app omits it.

## Production images

Each app has a Dockerfile that builds a standalone Next.js server. Build from this folder (the workspace root), not the app folder:

```bash
docker build -f apps/tenant/Dockerfile \
  --build-arg NEXT_PUBLIC_TENANT_API_URL=https://api.kowe.app \
  --build-arg NEXT_PUBLIC_ROOT_DOMAIN=kowe.app \
  --build-arg NEXT_PUBLIC_PLATFORM_HOST=platform.kowe.app \
  --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN=https://platform.kowe.app \
  -t kowe-tenant .
```

```bash
docker build -f apps/platform/Dockerfile \
  --build-arg NEXT_PUBLIC_PLATFORM_API_URL=https://api.kowe.app \
  --build-arg NEXT_PUBLIC_ROOT_DOMAIN=kowe.app \
  -t kowe-platform .
```

`NEXT_PUBLIC_*` values are compiled into the bundle, so they are build args and a change needs a rebuild. The build fails if a required one is missing. Values are listed in `.env.production.example`.

The tenant image listens on 3000 and the platform image on 3001 (`PORT` overrides either). Set the Dokploy app's container port to match. The tenant app needs the wildcard domain (`*.kowe.app`) so every school subdomain reaches it. Both images have a `HEALTHCHECK` that calls `GET /api/health` (a route handler with no tenant or auth logic).

In production GitHub Actions builds these images with the build args from `.env.production.example` (production and staging blocks) and Dokploy deploys them; see `EMS-api/EMS-Deployment-Playbook.md`.

### Marketing site

`apps/marketing` is a static export (`npm run build:marketing` writes `apps/marketing/out`) deployed to Cloudflare Workers by **Workers Builds** (Cloudflare's Git integration on the `kowe-ems` Worker: root `EMS-frontend`, `npm run build:marketing`, then `cd apps/marketing && npx wrangler deploy` on `main`; the `kowe-ems-staging` Worker deploys `staging` with `--env staging`). GitHub Actions does not deploy it. A manual deploy is `npm run build:marketing && cd apps/marketing && npx wrangler deploy` (`wrangler.jsonc`). `kowe.app` and `www.kowe.app` are attached to the `kowe-ems` Worker as **custom domains in the Cloudflare dashboard** (Workers & Pages → kowe-ems → Settings → Domains & Routes), not as routes in `wrangler.jsonc`. Its `NEXT_PUBLIC_*` values are listed in `.env.production.example` and set as Workers Builds build variables in the Cloudflare dashboard.

`npm run start:platform` binds all interfaces on `$PORT` (default 3001); it no longer pins the host to `platform.localhost`, which failed anywhere that name does not resolve. `npm run dev:platform` still uses `platform.localhost`.
