# Deploying Kowe

Runbook for the GitHub Actions pipeline in `.github/workflows/` (monorepo root).
Infrastructure setup (VPS, Dokploy, Cloudflare, R2) is in
`EMS-Deployment-Playbook.md`; the design and its reasons are in
`../DEPLOYMENT_CHANGES.md`.

## Flow

```
feature branch ──PR──▶ staging ──merge──▶ deploy.yml → kowe-staging.app
staging        ──PR──▶ main    ──merge──▶ deploy.yml → kowe.app
```

The marketing sites (the `kowe.app` and `kowe-staging.app` apexes) are deployed
separately by Cloudflare Workers Builds, one Worker each, from `main` and
`staging`; see [Marketing site](#marketing-site-cloudflare-workers-builds).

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
| `NEXT_PUBLIC_PLATFORM_ORIGIN` | platform smoke test only (the school app never links to the platform app) | `https://platform.kowe-staging.app` | `https://platform.kowe.app` |
| `SMOKE_TENANT_HOST` | smoke test | `demo.kowe-staging.app` | a real school, e.g. `greenfield.kowe.app` |
| `DOKPLOY_URL` | deploy | `https://ops.kowe.app` | `https://ops.kowe.app` |
| `DOKPLOY_APP_API` | deploy | Dokploy application id | Dokploy application id |
| `DOKPLOY_APP_WORKER` | deploy | " | " |
| `DOKPLOY_APP_PDF_WORKER` | deploy | " | " |
| `DOKPLOY_APP_TENANT` | deploy | " | " |
| `DOKPLOY_APP_PLATFORM` | deploy | " | " |
| `NEXT_PUBLIC_MARKETING_URL` | tenant build (optional): the login page's "Not your school? Find yours" link → `{url}/login` | `https://kowe-staging.app` | `https://kowe.app` |
| `NEXT_PUBLIC_PRIVACY_URL` | tenant and platform builds (optional): the privacy policy link in the analytics prompt. Full URL; empty = no link | empty | empty until the policy is published |
| `NEXT_PUBLIC_POSTHOG_KEY` | tenant and platform builds (optional; empty = PostHog off) | the project token `phc_...` | same token |
| `POSTHOG_PROJECT_ID` | tenant and platform builds: source-map upload (optional) | `388270` | `388270` |

An application id is in the Dokploy app's URL, or from `GET /api/project.all`.

### Secrets

| Secret | Used by | Notes |
|---|---|---|
| `DOKPLOY_API_KEY` | deploy | Generated in the Dokploy panel (profile settings, API/CLI keys). Sent as `x-api-key`. |
| `CF_ACCESS_CLIENT_ID` | deploy | Cloudflare Zero Trust service token for the `ops.kowe.app` Access app (add a **Service Auth** policy for it). |
| `CF_ACCESS_CLIENT_SECRET` | deploy | Same service token. |
| `POSTHOG_PERSONAL_API_KEY` | tenant and platform builds (optional) | Personal API key scoped to `error_tracking:write` only. Reaches the Docker build as a BuildKit secret, never a build arg, so it isn't in the image. Without it, builds skip the source-map upload. |

The build also passes `NEXT_PUBLIC_KOWE_ENVIRONMENT` (`staging`/`production`,
from the Environment) and `NEXT_PUBLIC_KOWE_RELEASE` (the 7-character sha) to
the frontends; nothing to set for those.

GHCR pushes use the built-in `GITHUB_TOKEN` (`packages: write`); nothing to add.
API runtime settings (`SECRET_KEY`, `R2_*`, …) live in Dokploy, not GitHub; see
`.env.production.example`. That includes PostHog for the API and both
workers: `POSTHOG_PROJECT_TOKEN` (the same `phc_...` token; empty = off),
`POSTHOG_HOST` (`https://eu.i.posthog.com`) and `KOWE_ENVIRONMENT`
(`staging` or `production`). The release tag comes from the image's
`GIT_SHA`.

Before the first run, check the endpoint against the installed Dokploy version
at `https://ops.kowe.app/swagger`: the workflow calls
`POST /api/application.deploy` with `{"applicationId": "<id>"}`.

## Paystack dashboard

Settings → API Keys & Webhooks, in test mode for staging and live mode for production:

| Field | Value |
|---|---|
| Webhook URL | `https://api.<domain>/api/webhooks/paystack/` |
| Callback URL | **empty** |

The callback is sent with each transaction instead (`callback_url`, plus
`metadata.cancel_action` for a cancelled checkout): the paying school's
`https://{slug}.<domain>/parent/fees/result`, built by
`finance.services.payment_return_url` from `TENANT_FRONTEND_ORIGIN_TEMPLATE`.
A single dashboard URL could not point every parent at their own school's
subdomain. The webhook and the hourly recheck credit the invoice either way;
the callback only decides where the parent lands.

## Marketing site (Cloudflare Workers Builds)

The marketing site (`EMS-frontend/apps/marketing`) is **not** deployed by
`deploy.yml`. Cloudflare's Git integration (Workers Builds) builds and deploys
it, as two Workers from the same code and `wrangler.jsonc`:

| Worker | Site | Branch | Deploy command |
|---|---|---|---|
| `kowe-ems` | `kowe.app`, `www.kowe.app` | `main` | `cd apps/marketing && npx wrangler deploy` |
| `kowe-ems-staging` | `kowe-staging.app` | `staging` | `cd apps/marketing && npx wrangler deploy --env staging` |

`kowe-ems-staging` is the `staging` environment in `wrangler.jsonc`, which
names the Worker explicitly (`env.staging.name`), so the dashboard Worker and
the config always agree. Each Worker has its own build settings and variables, so staging
never builds with production values. Settings live in the Cloudflare
dashboard: Workers & Pages → the Worker → Settings → Build.

| Setting | `kowe-ems` | `kowe-ems-staging` |
|---|---|---|
| Git repository | `aremzy03/kowe-ems` | `aremzy03/kowe-ems` |
| Root directory | `EMS-frontend` (the npm workspace root, where `package-lock.json` is) | `EMS-frontend` |
| Build command | `npm run build:marketing` | `npm run build:marketing` |
| Production branch | `main` | `staging` |
| Deploy command | `cd apps/marketing && npx wrangler deploy` | `cd apps/marketing && npx wrangler deploy --env staging` |
| Non-production branch builds | on, every branch **except `development`** | on, every branch **except `main`** |
| Non-production branch deploy command | `cd apps/marketing && npx wrangler versions upload` (preview link, `kowe.app` untouched) | `cd apps/marketing && npx wrangler versions upload --env staging` |
| Build watch paths (optional) | `EMS-frontend/apps/marketing/*`, so API-only pushes don't rebuild it | same |

The deploy and preview commands run in the root directory, so they must
`cd apps/marketing` first, where `wrangler.jsonc` is. Run from `EMS-frontend`,
Wrangler finds no config: it warns `No environment found in configuration with
name "staging"` and stops with "detection logic has been run in the root of a
workspace". (`-c apps/marketing/wrangler.jsonc` instead of the `cd` also
works.) The root stays `EMS-frontend` because `npm clean-install` needs the
workspace lockfile.

**Which Worker builds a pull request.** Workers Builds builds on pushes to
branches, not on a PR's target branch: a push to a Worker's production branch
deploys it, and a push to any other branch makes a preview build that shows as
a check on the PR. The excludes above give one check per PR:

- `development` → `staging`: only `kowe-ems-staging` builds a preview of
  `development`, with staging variables. Merging deploys `kowe-staging.app`.
- `staging` → `main`: only `kowe-ems` builds a preview of `staging`, with
  production variables, so a broken production build shows before the merge.
  Merging deploys `kowe.app`.

A push to any other branch gets a preview on both Workers; add it to an
exclude list if that's noise.

**Creating the staging Worker (once).** Build the site, then create the
Worker with a first manual deploy, and connect it to the repository with the
settings above:

```bash
cd EMS-frontend && npm run build:marketing && cd apps/marketing && npx wrangler deploy --env staging
```

(The Worker `kowe-ems-staging` already exists in the dashboard.)
Then add the custom domain `kowe-staging.app` under Settings → Domains &
Routes. The apex is free on staging: schools use `{slug}.kowe-staging.app`,
and the API and platform app have their own subdomains.

**Build variables** (Settings → Build → Variables and secrets, on each
Worker). Workers Builds does not read GitHub Environments, so these are set
here, not in GitHub:

| Variable | `kowe-ems` (production) | `kowe-ems-staging` |
|---|---|---|
| `NEXT_PUBLIC_SCHOOL_DOMAIN` | `kowe.app` | `kowe-staging.app` |
| `NEXT_PUBLIC_API_URL` | `https://api.kowe.app`; `/start` and `/login` call the API here. **Required (https) on `main` when sign-up is open** | `https://api.kowe-staging.app` |
| `NEXT_PUBLIC_KOWE_ENVIRONMENT` | `production` (the default when unset) | `staging`, so analytics are tagged as staging |
| `NEXT_PUBLIC_SIGNUP_OPEN` | `true` opens self-serve sign-up: every waitlist button becomes **Get started** → `/start`. Unset keeps the waitlist site, and `/start` only says sign-up isn't open yet. See [Self-serve school sign-up](#self-serve-school-sign-up) before turning it on | `true`, to test `/start` and `/login` |
| `NEXT_PUBLIC_TALLY_FORM_URL` | Tally embed URL, `https://tally.so/embed/…`. **Required on `main` while sign-up is closed:** the production build fails without it, so kowe.app never ships a waitlist with nowhere to sign up | optional; a placeholder shows without it |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | Turnstile site key for `/start`. **Required on `main` when sign-up is open**; unset skips the check | the same key once `kowe-staging.app` is one of the widget's hostnames, or unset to skip the check |
| `NEXT_PUBLIC_TERMS_URL`, `NEXT_PUBLIC_PRIVACY_URL` | The Terms and Privacy Policy that `/start`'s required "I agree" box links to (opened in a new tab): a path such as `/terms`, or an `https://` link. **Required on `main` when sign-up is open**; unset shows the words without links. The pages are `/terms` and `/privacy`; a build on `main` stops if either variable points to its page while `src/lib/company.ts` still marks it a draft | optional |
| `NEXT_PUBLIC_WHATSAPP_NUMBER` | `234…` (no `+`). Adds a prefilled WhatsApp link to the hero and the closing section ("join the waitlist", or "a question before I sign up" when sign-up is open) | as production |
| `NEXT_PUBLIC_CONTACT_EMAIL` | contact address. `/start` shows it (with the WhatsApp link) when a build is slow, fails or times out. **On `main` with sign-up open, set this or `NEXT_PUBLIC_WHATSAPP_NUMBER`**, or the build stops | as production |
| `NEXT_PUBLIC_SCHOOLS_LIVE` | `true` once schools can log in: shows the nav "Log in" link, the footer's "Find your school" block and the `/login` page. `NEXT_PUBLIC_SIGNUP_OPEN=true` turns all three on as well, so set this only to open logins while sign-up stays closed. With both unset, `/login` only says logins open at launch | not needed when sign-up is open |
| `NEXT_PUBLIC_POSTHOG_KEY` | PostHog project token `phc_...` (web analytics; empty = off) | leave empty, so test traffic stays out of web analytics |

The checks that stop a production build (missing API URL, Turnstile key,
Terms/Privacy links or contact) run only when `WORKERS_CI_BRANCH` is `main`
(`next.config.ts`), so the staging Worker builds without them.
`kowe-ems`'s variables also apply to its preview builds of other
branches, which therefore point at `kowe.app`; use `kowe-staging.app`, not
those previews, to test against staging. Preview builds send PostHog events
tagged `environment=production`; filter them out by host (`*.workers.dev`) if
it ever matters.

**The staging API and tenant app** must know about the staging site:

- Dokploy, staging `api`: add `https://kowe-staging.app` to
  `CORS_ALLOWED_ORIGINS`, or `/start` and `/login`'s school search fail with a
  CORS error. Set `TURNSTILE_SECRET_KEY` if the staging build has a site key.
- GitHub environment `staging`: `NEXT_PUBLIC_MARKETING_URL` =
  `https://kowe-staging.app` (the tenant login page's "Find yours" link), then
  redeploy the tenant app.

The site also has a small Worker (`apps/marketing/src/worker.ts`, `main` in
`wrangler.jsonc`) that runs only for two paths. `/ingest/*` is proxied to
PostHog EU, so ad blockers don't drop analytics. `/go/{slug}.{page}` redirects
the button in WhatsApp messages to the school's portal
(`src/school-link.ts`; the domain is `SCHOOL_DOMAIN` in `wrangler.jsonc`).
Deploy it to `kowe.app` before sending real WhatsApp messages: the approved
templates always point at `https://kowe.app/go/`, on staging too. Every other path is served straight from
the static files, with no Worker invocation. Both Workers run it.

Custom domains `kowe.app` and `www.kowe.app` are attached to `kowe-ems`
under Settings → Domains & Routes (redirect `www` to the apex with a
Cloudflare redirect rule), and `kowe-staging.app` to `kowe-ems-staging`.
Rollback: the Worker's Deployments tab → pick an earlier version → **Rollback**.

Do not run `wrangler deploy` for these Workers from GitHub Actions as well; two
pipelines deploying the same Worker race each other.

## Self-serve school sign-up

Owners create their own school at `kowe.app/start` (`EMS-Self-Serve-Signup-Playbook.md`).
It ships dark: nothing changes until the marketing build has
`NEXT_PUBLIC_SIGNUP_OPEN=true`.

**Turnstile (bot check on the first screen).** Cloudflare dashboard →
Turnstile → Add widget: name `kowe-signup`, hostnames `kowe.app`,
`kowe-staging.app` and `localhost`, mode Managed. Put the **site key** in the marketing build variable
`NEXT_PUBLIC_TURNSTILE_SITE_KEY` and the **secret key** in Dokploy as
`TURNSTILE_SECRET_KEY` on `api`. An empty secret skips the check, so never
leave it empty in production.

**API (`api` in Dokploy)**, see `.env.production.example`:

| Variable | Value |
|---|---|
| `CORS_ALLOWED_ORIGINS` | add `https://kowe.app` on production and `https://kowe-staging.app` on staging (the school regex doesn't match the apex). Signup calls send no credentials |
| `TURNSTILE_SECRET_KEY` | Turnstile secret key |
| `PLATFORM_SIGNUP_NOTIFY_EMAIL` | comma-separated addresses told about each new self-serve school |
| `SIGNUP_MAX_SCHOOLS_PER_OWNER` | default `3` |
| `SIGNUP_CODE_TTL_MINUTES`, `SIGNUP_CODE_MAX_ATTEMPTS`, `SIGNUP_RESEND_COOLDOWN_SECONDS`, `SIGNUP_TOKEN_MAX_AGE_SECONDS` | defaults `15`, `5`, `60`, `3600` |
| `SIGNUP_CHECK_THROTTLE_RATE`, `SIGNUP_CREATE_THROTTLE_RATE` | defaults `60/min`, `5/day` per IP |
| `SCHOOL_LOOKUP_THROTTLE_RATE` | default `60/min` per IP: the public `/api/schools/lookup/` that kowe.app/login uses to find a school by its address |
| `SCHOOL_SEARCH_THROTTLE_RATE` | default `40/min` per IP: the public `/api/schools/search/` behind kowe.app/login's as-you-type school name search (about one request per word typed) |

Schools are built by the `default`-queue `worker`, so it must be running; the
`purge-stale-signups` beat task clears abandoned sign-ups after 24 hours.

**Before turning it on in production:** the Terms and Privacy pages exist
(the `/start` checkbox links to them; playbook D12), both Turnstile keys are
set, and a staging run went from code email to `/admin/setup` on a phone.
The platform app's Tenants list shows each school's **Source** (Self-serve or
Platform) and filters on it.

## Nightly deletions

`beat` runs `run-retention` at 02:30. It deletes records past the periods in the
privacy policy, and any school whose scheduled deletion date has come. `beat`,
`worker` and `pdf-worker` must be running; `pdf-worker` deletes the files.

**Before the first deploy with it,** and after changing a period, run in the
`api` container and read the counts:

```bash
python manage.py run_retention --dry-run
```

Not covered by this job, so set by hand:

- **Server logs:** keep 30 days (Docker log rotation in Dokploy, and Traefik's access log).
- **PostHog:** events 1 year. When someone deletes their account, delete their person in PostHog too.
- **Tally:** delete waitlist answers six months after Kowe opens.
- **Backups:** at most 35 days. A deleted school stays in them until they expire.

## PostHog (errors, replay, analytics)

One EU project (`https://eu.posthog.com`) for every app, told apart by the
`environment` property. Each app is off when its key is empty. Plan and
decisions: `EMS-PostHog-Playbook.md`; event list: `EMS-frontend/docs/analytics.md`.

| App | Where it's set | Variables |
|---|---|---|
| `api`, `worker`, `pdf-worker` | Dokploy env (runtime) | `POSTHOG_PROJECT_TOKEN` (`phc_...`), `POSTHOG_HOST` (`https://eu.i.posthog.com`), `KOWE_ENVIRONMENT` (`staging`/`production`). Release = the image's `GIT_SHA`. |
| `tenant`, `platform` | GitHub Environment (build args) | `NEXT_PUBLIC_POSTHOG_KEY` and `POSTHOG_PROJECT_ID` variables, `POSTHOG_PERSONAL_API_KEY` secret (source maps). `NEXT_PUBLIC_KOWE_ENVIRONMENT` and `NEXT_PUBLIC_KOWE_RELEASE` come from the workflow. |
| `kowe-ems` | Cloudflare Workers Builds variables | `NEXT_PUBLIC_POSTHOG_KEY` |

**Turning PostHog off.**
- **API and workers:** clear `POSTHOG_PROJECT_TOKEN` in Dokploy and redeploy the three apps. Nothing else is needed; the SDK isn't started.
- **Frontends:** `NEXT_PUBLIC_POSTHOG_KEY` is compiled in, so clear the GitHub variable and run the deploy workflow again; for marketing, clear the Workers Builds variable and retry the latest build.
- **Faster, for every app at once:** in PostHog, project settings, turn off session replay, autocapture and exception capture (remote config). This applies on the next page load without a deploy, but the API still sends its events.
- To stop source-map uploads only, delete the `POSTHOG_PERSONAL_API_KEY` secret.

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
