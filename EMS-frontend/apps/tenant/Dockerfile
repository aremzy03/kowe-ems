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
#
# PostHog (all optional; empty = off, see EMS-api/EMS-PostHog-Playbook.md):
#   --build-arg NEXT_PUBLIC_POSTHOG_KEY=phc_...      project token (public)
#   --build-arg NEXT_PUBLIC_KOWE_ENVIRONMENT=staging
#   --build-arg NEXT_PUBLIC_KOWE_RELEASE=<git sha>
#   --build-arg POSTHOG_PROJECT_ID=388270
#   --secret id=posthog_personal_api_key,env=POSTHOG_PERSONAL_API_KEY
# Source maps are uploaded only with both the project id and the secret. The
# personal API key is a BuildKit secret, so it never lands in an image layer
# or the build history. That RUN --mount needs BuildKit (docker buildx, the
# default in Docker Desktop and in CI); the legacy builder rejects it.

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
ARG NEXT_PUBLIC_POSTHOG_KEY=
# Optional: kowe.app, for the login page's "Not your school?" link. Empty hides it.
ARG NEXT_PUBLIC_MARKETING_URL=
ARG NEXT_PUBLIC_KOWE_ENVIRONMENT=
ARG NEXT_PUBLIC_KOWE_RELEASE=
ARG POSTHOG_PROJECT_ID=
ENV NEXT_PUBLIC_TENANT_API_URL=$NEXT_PUBLIC_TENANT_API_URL \
    NEXT_PUBLIC_ROOT_DOMAIN=$NEXT_PUBLIC_ROOT_DOMAIN \
    NEXT_PUBLIC_PLATFORM_HOST=$NEXT_PUBLIC_PLATFORM_HOST \
    NEXT_PUBLIC_PLATFORM_ORIGIN=$NEXT_PUBLIC_PLATFORM_ORIGIN \
    NEXT_PUBLIC_USE_MOCKS=$NEXT_PUBLIC_USE_MOCKS \
    NEXT_PUBLIC_POSTHOG_KEY=$NEXT_PUBLIC_POSTHOG_KEY \
    NEXT_PUBLIC_MARKETING_URL=$NEXT_PUBLIC_MARKETING_URL \
    NEXT_PUBLIC_KOWE_ENVIRONMENT=$NEXT_PUBLIC_KOWE_ENVIRONMENT \
    NEXT_PUBLIC_KOWE_RELEASE=$NEXT_PUBLIC_KOWE_RELEASE \
    POSTHOG_PROJECT_ID=$POSTHOG_PROJECT_ID
ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_OUTPUT=standalone
# An empty NEXT_PUBLIC_* would be baked in as "" (which bypasses the
# code's localhost defaults), so fail the build instead.
RUN test -n "$NEXT_PUBLIC_TENANT_API_URL" || { echo "Missing --build-arg NEXT_PUBLIC_TENANT_API_URL" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_ROOT_DOMAIN" || { echo "Missing --build-arg NEXT_PUBLIC_ROOT_DOMAIN" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_PLATFORM_HOST" || { echo "Missing --build-arg NEXT_PUBLIC_PLATFORM_HOST" >&2; exit 1; }; \
    test -n "$NEXT_PUBLIC_PLATFORM_ORIGIN" || { echo "Missing --build-arg NEXT_PUBLIC_PLATFORM_ORIGIN" >&2; exit 1; }
# The secret file exists only during this RUN. Without it the key is empty
# and next.config.ts skips the source-map upload.
RUN --mount=type=secret,id=posthog_personal_api_key,required=false \
    POSTHOG_PERSONAL_API_KEY="$(cat /run/secrets/posthog_personal_api_key 2>/dev/null || true)" \
    npm run build --workspace=@ems/tenant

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
