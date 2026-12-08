# Kowe school (tenant) app — {slug}.kowe.app
#
# Build context is EMS-frontend/ (the npm workspace root), not this folder:
#
#   cd EMS-frontend
#   docker build -f apps/tenant/Dockerfile \
#     --build-arg NEXT_PUBLIC_TENANT_API_URL=https://api.kowe.app \
#     --build-arg NEXT_PUBLIC_ROOT_DOMAIN=kowe.app \
#     --build-arg NEXT_PUBLIC_PLATFORM_HOST=platform.kowe.app \
#     --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN=https://platform.kowe.app \
#     -t kowe-tenant .
#
# NEXT_PUBLIC_* values are compiled into the JavaScript at build time, so
# they are build arguments, not runtime env vars. Rebuild to change them.
# Production and staging values: EMS-frontend/.env.production.example
# (GitHub Actions passes them as build args).

FROM node:22-bookworm-slim AS deps
WORKDIR /repo
# Workspace manifests first so the install layer caches across code edits.
COPY package.json package-lock.json ./
COPY apps/tenant/package.json apps/tenant/
COPY apps/platform/package.json apps/platform/
# All three workspaces, or npm ci no longer matches the lockfile.
COPY apps/marketing/package.json apps/marketing/
RUN npm ci --no-audit --no-fund

FROM deps AS builder
WORKDIR /repo
COPY . .
ARG NEXT_PUBLIC_TENANT_API_URL
ARG NEXT_PUBLIC_ROOT_DOMAIN
ARG NEXT_PUBLIC_PLATFORM_HOST
ARG NEXT_PUBLIC_PLATFORM_ORIGIN
ARG NEXT_PUBLIC_USE_MOCKS=false
ENV NEXT_PUBLIC_TENANT_API_URL=$NEXT_PUBLIC_TENANT_API_URL \
    NEXT_PUBLIC_ROOT_DOMAIN=$NEXT_PUBLIC_ROOT_DOMAIN \
    NEXT_PUBLIC_PLATFORM_HOST=$NEXT_PUBLIC_PLATFORM_HOST \
    NEXT_PUBLIC_PLATFORM_ORIGIN=$NEXT_PUBLIC_PLATFORM_ORIGIN \
    NEXT_PUBLIC_USE_MOCKS=$NEXT_PUBLIC_USE_MOCKS
ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_OUTPUT=standalone
# An empty NEXT_PUBLIC_* would be baked in as "" (which bypasses the
# code's localhost defaults), so fail the build instead.
RUN test -n "$NEXT_PUBLIC_TENANT_API_URL" || { echo "Missing --build-arg NEXT_PUBLIC_TENANT_API_URL" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_ROOT_DOMAIN" || { echo "Missing --build-arg NEXT_PUBLIC_ROOT_DOMAIN" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_PLATFORM_HOST" || { echo "Missing --build-arg NEXT_PUBLIC_PLATFORM_HOST" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_PLATFORM_ORIGIN" || { echo "Missing --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN" >&2; exit 1; }
RUN npm run build --workspace=@ems/tenant

FROM node:22-bookworm-slim AS runner
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000

# Standalone output keeps the workspace layout: server.js lives under
# apps/tenant/. Static assets and public/ are not traced, so copy them in.
COPY --from=builder --chown=node:node /repo/apps/tenant/.next/standalone ./
COPY --from=builder --chown=node:node /repo/apps/tenant/.next/static ./apps/tenant/.next/static
COPY --from=builder --chown=node:node /repo/apps/tenant/public ./apps/tenant/public

USER node
EXPOSE 3000
# GET /api/health (route handler, no tenant or auth). PORT is read at check time.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "apps/tenant/server.js"]
