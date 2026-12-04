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
  --build-arg NEXT_PUBLIC_TENANT_API_URL=https://api.example.com \
  --build-arg NEXT_PUBLIC_ROOT_DOMAIN=example.com \
  --build-arg NEXT_PUBLIC_PLATFORM_HOST=platform.example.com \
  --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN=https://platform.example.com \
  -t kowe-tenant .
```

```bash
docker build -f apps/platform/Dockerfile \
  --build-arg NEXT_PUBLIC_PLATFORM_API_URL=https://api.example.com \
  --build-arg NEXT_PUBLIC_ROOT_DOMAIN=example.com \
  -t kowe-platform .
```

`NEXT_PUBLIC_*` values are compiled into the bundle, so they are build args and a change needs a rebuild. The build fails if a required one is missing. Values are listed in `.env.production.example`.

The tenant image listens on 3000 and the platform image on 3001 (`PORT` overrides either). Set the CapRover "Container HTTP Port" to match. The tenant app needs a wildcard domain (`*.example.com`) so every school subdomain reaches it.

`npm run start:platform` binds all interfaces on `$PORT` (default 3001); it no longer pins the host to `platform.localhost`, which failed anywhere that name does not resolve. `npm run dev:platform` still uses `platform.localhost`.
