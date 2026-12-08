# Deploying Kowe

Runbook for the GitHub Actions pipeline in `.github/workflows/` (monorepo root).
Infrastructure setup (VPS, Dokploy, Cloudflare, R2) is in
`EMS-Deployment-Playbook.md`; the design and its reasons are in
`../DEPLOYMENT_CHANGES.md`.

## Flow

```
feature branch ──PR──▶ staging ──merge──▶ deploy.yml → kowe-staging.app
staging        ──PR──▶ main    ──merge──▶ deploy.yml → kowe.app (+ marketing site)
```

- **`ci.yml`** runs on every pull request to `staging` or `main`. Make both jobs
  (`API tests`, `Frontend lint and build`) required status checks on both branches.
- **`deploy.yml`** runs on push to `staging` or `main` (or by hand from the
  Actions tab on one of those branches):
  1. Builds `kowe-api`, `kowe-tenant` and `kowe-platform` for `linux/amd64`
     and pushes each to GHCR with two tags: `:<env>` and `:<env>-<sha7>`
     (`<env>` is `staging` or `prod`).
  2. Calls Dokploy to deploy `api`, then waits up to 5 minutes until
     `/api/health/` reports the new release (the git sha baked into the image)
     **and** `/api/health/ready/` returns 200. Migrations run when the api
     container starts.
  3. Deploys `worker` and `pdf-worker`, then `tenant` and `platform`.
  4. Smoke test: API ready, platform `/api/health`, and one school host's
     `/api/health`, each retried for up to 3 minutes. Any failure fails the run.
  5. `main` only: builds the marketing site and runs `wrangler deploy`.

Only one deploy per environment runs at a time. A newer staging push cancels
the staging deploy in progress; a production deploy is never cancelled.

## Dokploy app images

Point every Dokploy app at the **floating** tag of its environment, with GHCR
credentials set under Registry: a **classic** PAT with only `read:packages`
(GitHub Packages does not accept fine-grained PATs):

| Dokploy app | Image |
|---|---|
| `api`, `worker`, `pdf-worker` | `ghcr.io/<owner>/kowe-api:<env>` |
| `tenant` | `ghcr.io/<owner>/kowe-tenant:<env>` |
| `platform` | `ghcr.io/<owner>/kowe-platform:<env>` |

`application.deploy` re-pulls that tag, so the pipeline never has to edit the
app's image. The `:<env>-<sha7>` tags are kept for rollback.

## GitHub Environments

Create two Environments under Settings → Environments: **`staging`** and
**`production`**. Limit each to its branch (`staging`, `main`). Optionally add
required reviewers to `production` as a second gate. Every name below is set in
**both** Environments with that environment's values.

### Variables

| Variable | Used by | Staging example | Production example |
|---|---|---|---|
| `NEXT_PUBLIC_TENANT_API_URL` | tenant build; API URL for the deploy wait and smoke test | `https://api.kowe-staging.app` | `https://api.kowe.app` |
| `NEXT_PUBLIC_PLATFORM_API_URL` | platform build | `https://api.kowe-staging.app` | `https://api.kowe.app` |
| `NEXT_PUBLIC_ROOT_DOMAIN` | tenant and platform builds | `kowe-staging.app` | `kowe.app` |
| `NEXT_PUBLIC_PLATFORM_HOST` | tenant build | `platform.kowe-staging.app` | `platform.kowe.app` |
| `NEXT_PUBLIC_PLATFORM_ORIGIN` | tenant build; platform smoke test | `https://platform.kowe-staging.app` | `https://platform.kowe.app` |
| `SMOKE_TENANT_HOST` | smoke test | `demo.kowe-staging.app` | a real school, e.g. `greenfield.kowe.app` |
| `DOKPLOY_URL` | deploy | `https://ops.kowe.app` | `https://ops.kowe.app` |
| `DOKPLOY_APP_API` | deploy | Dokploy application id | Dokploy application id |
| `DOKPLOY_APP_WORKER` | deploy | " | " |
| `DOKPLOY_APP_PDF_WORKER` | deploy | " | " |
| `DOKPLOY_APP_TENANT` | deploy | " | " |
| `DOKPLOY_APP_PLATFORM` | deploy | " | " |
| `NEXT_PUBLIC_SCHOOL_DOMAIN` | marketing (production only) | – | `kowe.app` |
| `NEXT_PUBLIC_TALLY_FORM_URL` | marketing (production only) | – | Tally embed URL |
| `NEXT_PUBLIC_WHATSAPP_NUMBER` | marketing (production only) | – | `234…` (no `+`) |
| `NEXT_PUBLIC_CONTACT_EMAIL` | marketing (production only) | – | contact address |

An application id is in the Dokploy app's URL, or from `GET /api/project.all`.

### Secrets

| Secret | Used by | Notes |
|---|---|---|
| `DOKPLOY_API_KEY` | deploy | Generated in the Dokploy panel (profile settings, API/CLI keys). Sent as `x-api-key`. |
| `CF_ACCESS_CLIENT_ID` | deploy | Cloudflare Zero Trust service token for the `ops.kowe.app` Access app (add a **Service Auth** policy for it). |
| `CF_ACCESS_CLIENT_SECRET` | deploy | Same service token. |
| `CLOUDFLARE_API_TOKEN` | marketing (production only) | Token with *Workers Scripts: Edit* on the account. |
| `CLOUDFLARE_ACCOUNT_ID` | marketing (production only) | |

GHCR pushes use the built-in `GITHUB_TOKEN` (`packages: write`); nothing to add.
API runtime settings (`SECRET_KEY`, `R2_*`, …) live in Dokploy, not GitHub; see
`.env.production.example`.

Before the first run, check the endpoint against the installed Dokploy version
at `https://ops.kowe.app/swagger`: the workflow calls
`POST /api/application.deploy` with `{"applicationId": "<id>"}`.

## Rollback

1. Find the last good build: GHCR package `kowe-<image>` → tag `<env>-<sha7>`
   (or the sha of the last green Deploy run).
2. In Dokploy, open the app, set its image to `ghcr.io/<owner>/kowe-<image>:<env>-<sha7>`,
   and click **Deploy**. For the API image do the same on `api`, `worker` and
   `pdf-worker` so they run the same code.
3. Fix forward on a branch. When the fix is merged, set each image back to the
   floating `:<env>` tag before the next deploy, or the pipeline will keep
   redeploying the pinned version.

Migrations are not rolled back. Every migration must work with the previous
image for one deploy (expand first, contract in a later release), so an older
image can run against the newer schema.

## Checking a deploy by hand

```bash
curl -s https://api.kowe.app/api/health/          # {"status":"ok","release":"<sha7>"}
curl -s https://api.kowe.app/api/health/ready/    # 200 with database/cache/storage ok
curl -s https://platform.kowe.app/api/health
```
