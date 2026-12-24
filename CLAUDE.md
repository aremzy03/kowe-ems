# Kowe (EMS) — Project Memory

Kowe (aka EMS, Educational Management System; from Yoruba Kọ́ wé, "write/record") is a multi-tenant SaaS school management system for Nigerian K-12 schools. It is the user's own personal project, **not** affiliated with Incel Group (the user's employer). Grounded in the user's research paper on next-generation educational management systems for Sub-Saharan Africa. Solo/small-team effort, MVP-first.

## Repo layout

Single git monorepo rooted at `ems-system/` (merged 2026-11-06 from the former separate `EMS-api` and `EMS-frontend` repos, with full history preserved under each subfolder).

- `EMS-api/` — Django backend. Phase playbooks, PRD and MVP scope live here.
- `EMS-frontend/` — npm-workspaces monorepo: `apps/tenant` (school app, `testacademy.localhost:3000`) and `apps/platform` (platform admin, `platform.localhost:3001`). See `DESIGN.md`, `PRODUCT.md`, `FRONTEND_SHELL.md`, `docs/`.

## Stack

- Backend: Django, DRF, `django-tenants`, WeasyPrint (PDFs), Paystack (payments)
- Frontend: Next.js App Router, Tailwind v4 (CSS-first config)
- Infra: Docker images built by GitHub Actions → GHCR, deployed by Dokploy (Traefik) on a Contabo VPS behind Cloudflare (DNS/proxy, Access for `ops.kowe.app`, R2 for stored documents, Workers Builds deploys the marketing site). CapRover is no longer used. Local Postgres on host port 5433.
- Notifications: WhatsApp
- Coding agents: Cursor and Claude Code, driven by phase playbooks

## Locked architecture decisions

- Schema-per-tenant multi-tenancy via `django-tenants`.
- **Option B**: subdomain routing lives only in the frontend. The API is a single host; tenant is resolved from the `X-Tenant-Slug` header or the JWT `tenant_schema` claim — never from `Host`.
- JWT auth with httpOnly cookie refresh tokens.
- Mandatory TOTP 2FA for admin and bursar roles.
- User identity in the shared public schema; role/profile data in tenant-scoped `SchoolMembership`.
- Paystack: one platform key with per-school subaccounts; `SubaccountTenantMap` (shared schema) routes all webhooks to a single endpoint.
- Open parent self-signup with school-issued student linking codes.

## Current state (verified against code 2026-12-04)

- Phases 0–5 built: foundation/multi-tenancy, RBAC/academic structure, grading/report cards, attendance, fees/payments, notifications (Celery, email, WhatsApp). Phase 5 live checks (Meta template approval, live SMTP) are still open.
- Phase 0.1 (Option B revision) is implemented: `HeaderTenantMiddleware` in the API; frontend API client injects `X-Tenant-Slug`.
- Frontend apps scaffolded; `apps/tenant/src/components/ui` has Button, Card, Badge, Input, Label, KpiCard, EmptyState.
- Onboarding playbook (`EMS-api/EMS-Onboarding-Playbook.md`) built: `/admin/setup` checklist, guardian email + contact adoption on redeem, `ParentInvite` (WhatsApp/email/printed slips) with `/admin/setup/parents`, parent signup carrying `?codes=`, class-structure preset. `kowe_parent_invite_v2` WhatsApp template still needs Meta approval.
- All data is pre-launch and disposable — no migration paths needed for architectural changes.
- Deployment playbook (`EMS-api/EMS-Deployment-Playbook.md`, spec `DEPLOYMENT_CHANGES.md`) Prompts 1–11 built on branch `deploy/r2-storage-foundation` (2026-12-06):
  - Stored documents on R2 (`documents` app: report cards, receipts and transcripts, all versioned, with a Celery `pdf` queue).
  - Health endpoints and a non-root API image.
  - CI/CD in `.github/workflows/`; runbook in `EMS-api/DEPLOYMENT.md`.
  - Still open: Part B (infrastructure runbook S1 onward) and the first green CI run.
- Pagination playbook (`EMS-api/EMS-Pagination-Playbook.md`) built (2026-12-08): every table pages on the server at 50 rows with a shared `<Pager>` (both UI kits) and URL list state (`useListParams`, `lib/list-params.ts`); pickers use `fetchAllPages` or the type-to-search `StudentSearchField`; enrollment, invoices and payments default to the current term. Dev seed: `seed_list_volume --schema <schema>`.
- Self-serve signup playbook (`EMS-api/EMS-Self-Serve-Signup-Playbook.md`) built (2026-12-16): owners create a school at `kowe.app/start` (email code → school → Celery provisioning → one-time hand-off to `{slug}/welcome`). It ships behind `NEXT_PUBLIC_SIGNUP_OPEN` (off = the waitlist site). `Tenant.created_via` records self-serve vs platform, and the platform Tenants list shows it as Source.
  - Still open before production: Terms and Privacy pages (D12), Turnstile keys, and a staging run on a phone.
- Marketing login playbook (`EMS-api/EMS-Marketing-Login-Playbook.md`) built (2026-12-16): `kowe.app/login` finds a school by its address through the public `GET /api/schools/lookup/` and sends the visitor to `{slug}/login`. kowe.app never takes a password. The last school is remembered in `localStorage` (`kowe.lastSchool`). It shows when `SCHOOLS_LIVE || SIGNUP_OPEN`. The tenant login page links back when `NEXT_PUBLIC_MARKETING_URL` is set.
- School name search playbook (`EMS-api/EMS-School-Name-Search-Playbook.md`) built (2026-12-16): `kowe.app/login` suggests up to three schools as you type (public `GET /api/schools/search/`, every word must match, 40/min per IP). `Tenant` gained `state`, `listed_by_name` and `search_name`. Admins set the state and can hide the school from name search on `/admin/school`; the platform sets state on create and edit. One-character words, digits included, are ignored, so "academy 2" lists every academy.
- Class pages built (2026-12-23): `/admin/classes` lists every class; `/admin/classes/[id]` shows one class for a term (arms, form teachers, subjects, attendance, averages, students), view only. API: `academics/class_overview.py`. Averages come from the last results recompute.
- Branding: name "Kowe"; logo concept C, the "Ọ Tile" (ring + subdot ọ on an indigo tile), full kit built on the Paper Brutalism palette.

Strategic note (LLM council review): real market pain exists (fee leakage, transcript delays), but over-scoping is a risk. Path: narrow wedge → real institution → then expand.

## Design system — "Paper Brutalism"

Neo-brutalism + Codecademy Gamut; flat, paper-like. Source of truth: `EMS-frontend/DESIGN.md` and `globals.css`.

- Base: warm cream `#FBF6EC` · Ink: charcoal-plum `#211F26`
- Primary: indigo-violet `#5B3DE8` · Secondary: coral `#FF7A45`
- Fonts: Space Grotesk (headings), Inter (body), JetBrains Mono (codes/IDs), Kalam (handwritten — **only** report-card signature lines and empty states)
- Border radius 8px (not 0), for approachability
- **Intensity dial**: style and shadow turned up on auth/onboarding/marketing, turned down on dashboards and dense data tables

## Ways of working

- Work is organized as phase playbooks: session primer → sequenced prompts with explicit verification steps → end-of-phase checklist. Playbooks are fed directly to Cursor or Claude Code.
- Resolve all design and architecture decisions in conversation **before** generating code prompts.
- Keep prompts modular and sequenced so each builds verifiably on the last.
- Playbook specs must reflect the actual confirmed implementation, not assumed patterns — check the code first.
- Mid-playbook corrections are expected and must propagate through the entire document, not just locally.
- Operational simplicity for a solo/small team is the primary architectural filter (this drove Option B).

## About the user

Solo/small-team developer. Prior projects on the same stack: an HRM system and an e-signature tool. Uses Cursor and Claude Code.
