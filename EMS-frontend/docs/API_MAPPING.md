# EMS Frontend ↔ API Mapping

Maps UI shell routes in **EMS-frontend** (tenant school UI) to EMS-api endpoints. Clients are implemented from prompt 01 onward — this document is the contract only.

**Sibling apps**

| App | Path | Host (local) | API scope |
|---|---|---|---|
| Tenant school UI | `EMS-frontend/` (this repo) | `{slug}.localhost:3000` | `scope: 'tenant'` → send `X-Tenant-Slug` |
| Platform admin UI | `apps/platform` (`@ems/platform`) | `platform.localhost:3001` | `scope: 'platform'` → **omit** `X-Tenant-Slug` |

Platform UI must **not** live under EMS-frontend `/platform`. Landing links should point at the platform host absolute URL.

---

## Tenant contract

### Header

| Rule | Detail |
|---|---|
| Name | `X-Tenant-Slug` |
| Value | First hostname label only (`testacademy` from `testacademy.localhost`) |
| Source | Frontend hostname — client: `window.location.hostname`; server/RSC: incoming `Host` / middleware-forwarded slug. **Never** from the API URL. **Never** in the query string. |
| Attach | Every `scope: 'tenant'` call (school auth including login, 2FA, refresh, logout; memberships; academics; assessment; attendance; finance; communications) — pre-auth and post-auth |
| Omit | `scope: 'platform'` (platform login, `/api/platform/*`). Paystack webhooks are Django-only |
| Fail closed | If tenant scope and slug cannot be derived → throw in the client; do not send a headerless school request |

### API host

- One fixed base: `NEXT_PUBLIC_TENANT_API_URL` (e.g. `http://localhost:8000`). Same for every school.
- Do **not** call `testacademy.localhost:8000` as the API base. Host on the API does not select a schema.

### Server resolution (Django HeaderTenantMiddleware)

1. Valid JWT (Bearer **or** refresh cookie) → claim `tenant_schema`. Missing/unknown → **401** `Invalid tenant claim in token.` Claim `public` stays public. JWT wins; mismatched header is ignored. Expired JWT → fall through.
2. Else `X-Tenant-Slug` → Domain/schema lookup. Unknown/inactive → **400** `Unknown tenant.`
3. Else → **400** `Tenant identification required`, except OPTIONS and public-path prefixes `/api/auth/`, `/api/platform/`, `/api/webhooks/` (public only when no JWT/header).

### Auth exemption caveat

`/api/auth/` staying public without JWT/header is for **platform** login. School login/2FA/refresh/logout **must** still send `X-Tenant-Slug`. Without it, school login runs on public schema and **401**s (no school membership) — not a 400.

`POST /api/memberships/invites/accept/` and `POST /api/memberships/parents/signup/` are **not** under the exemption; missing header → 400.

### Cookies / CSRF (local caveat)

| Piece | Behavior |
|---|---|
| Access token | JWT in JSON → memory (optional short persistence); `Authorization: Bearer`. Claims include `tenant_schema` (+ often `role`). |
| Refresh token | httpOnly cookie `refresh_token` on API host, path `/api/auth/`, SameSite=Strict. JS never reads it. |
| CSRF | `X-CSRFToken` matching `csrftoken` on `POST /api/auth/refresh/` and `POST /api/auth/logout/` |
| Credentials | `credentials: 'include'` so the API-host refresh cookie *can* be sent |
| Production | `schoola.yourapp.com` → `api.yourapp.com` is same-site; Strict cookie is sent |
| **Local** | `testacademy.localhost:3000` → `localhost:8000` is **cross-site** (localhost is a public suffix). Strict refresh cookie **will not** be sent. Host-only `csrftoken` is not readable via `document.cookie` from `*.localhost`. Do not invent CSRF/cookie JSON endpoints. |

### Env (tenant app)

```
NEXT_PUBLIC_TENANT_API_URL=http://localhost:8000
NEXT_PUBLIC_PLATFORM_API_URL=http://localhost:8000
NEXT_PUBLIC_ROOT_DOMAIN=localhost
NEXT_PUBLIC_PLATFORM_HOST=platform.localhost
```

`getTenantSlug` returns `null` for `ROOT_DOMAIN` itself and for `PLATFORM_HOST`.

### Invite path

Django emails `{TENANT_FRONTEND_ORIGIN_TEMPLATE}/accept-invite?token=` (local default `http://{slug}.localhost:3000/accept-invite?token=`). UI shell mock route is `/invite/accept` — implement or rewrite to `/accept-invite` to match emails. Tenant comes from hostname, not the token.

---

## Auth & memberships

| UI route | Method | Path | Scope | Notes |
|---|---|---|---|---|
| `/login` | POST | `/api/auth/login/` | tenant | Body: `{ email, password }`. Success: `{ access, role, requires_2fa }` or `{ requires_2fa, pre_auth_token, role, enrollment_required? }` |
| `/2fa/verify` | POST | `/api/auth/2fa/verify/` | tenant | `{ pre_auth_token, totp_code }` → access + refresh cookie |
| `/2fa/enroll`, `/2fa/setup` | POST | `/api/auth/2fa/enroll/` | tenant | Auth: pre_auth Bearer. Returns `{ secret, config_url, qr_code }` |
| `/2fa/enroll` (confirm) | POST | `/api/auth/2fa/enroll/confirm/` | tenant | Confirm TOTP; may issue full tokens |
| (client refresh) | POST | `/api/auth/refresh/` | tenant | Cookie + CSRF; returns new `access` |
| (logout) | POST | `/api/auth/logout/` | tenant | Cookie + CSRF |
| `/dev/api-ping` | POST | `/api/auth/verify/` | tenant | Body `{ token }`; ping with header visible |
| `/accept-invite` (was `/invite/accept`) | POST | `/api/memberships/invites/accept/` | tenant | `{ token, password, first_name, last_name }` — header required. Response `session` is login-shaped (access + refresh cookie, or the 2FA hand-off for admin/bursar); the page signs straight in |
| `/parents/signup` | POST | `/api/memberships/parents/signup/` | tenant | Header required |
| `/admin/staff` (invite) | POST | `/api/memberships/invites/` | tenant | Auth admin; `{ email, role }` |
| `/link-student` | POST | `/api/academics/linking-codes/redeem/` | tenant | Parent redeem linking code |

No `/me` endpoint for MVP — role comes from login/2FA JSON (and optional client persistence).

---

## Admin

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/admin` | GET | `/api/finance/dashboard/collections/?term=` | Collections KPI (shared with bursar) |
| `/admin` | GET | `/api/attendance/admin/overview/?date=` or `?term=` | Attendance overview |
| `/admin/academics` | CRUD | `/api/academics/sessions/` | ViewSet |
| | CRUD | `/api/academics/terms/` | ViewSet; PATCH term for `total_school_days` |
| | CRUD | `/api/academics/class-levels/` | ViewSet |
| | CRUD | `/api/academics/arms/` | ViewSet |
| | CRUD | `/api/academics/subjects/` | ViewSet |
| `/admin/students` | CRUD | `/api/academics/students/` | ViewSet; each row has `parent_status` (`linked` \| `pending` \| `none`), list filter `?parent=` |
| `/admin/enrollment` | CRUD | `/api/academics/enrollments/` | ViewSet. List filters `term`, `class_level`, `arm`, `status`, `search`; paged (see "List pagination") |
| `/admin/assignments` | CRUD | `/api/academics/class-subject-assignments/` | ViewSet |
| | CRUD | `/api/academics/class-teacher-assignments/` | ViewSet |
| `/admin/staff` | POST | `/api/memberships/invites/` | Create invite only (no staff list API in MVP) |
| `/admin/attendance` | GET | `/api/attendance/admin/overview/` | `?date=` or `?term=` |
| `/admin/notifications` | GET | `/api/communications/notifications/` | School admin + confirmed TOTP. Filters: `status`, `trigger_type`, `channel`, `created_from`, `created_to`. Paged, newest first. Bursar is 403. |
| | POST | `/api/communications/notifications/{id}/resend/` | Failed rows only. Re-queues the same log (does not insert a second row). Sent/queued → 400. |
| `/admin/fees` | GET | `/api/finance/dashboard/collections/?term=` | Collections visibility |

---

## Teacher

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/teacher` | GET | `/api/academics/my-classes/` | Class-teacher assignments |
| | GET | `/api/academics/my-assignments/` | Class-subject assignments |
| `/teacher/components` | GET | `/api/assessment/my-components/` | `?subject=&class_level=&term=` |
| | POST | `/api/assessment/components/set-scheme/` | Admin/teacher scheme |
| `/teacher/marks` | POST | `/api/assessment/scores/bulk-upsert/` | Bulk scores |
| | GET | `/api/assessment/scores/` | List/filter as needed |
| `/teacher/broadsheet` | GET | `/api/assessment/broadsheet/` | `?class_level=&arm=&term=&subject=` |
| | POST | `/api/assessment/results/recompute/` | Recompute class results |
| `/teacher/remarks` | GET `?term=` / PATCH | `/api/assessment/results/remarks/` | GET: form-class roster with saved remarks. PATCH: teacher (form teacher only) / admin remarks |
| `/teacher/attendance` | GET | `/api/attendance/register/` | `?class_level=&arm=&term=&month=` |
| | POST | `/api/attendance/daily/bulk-upsert/` | Save register |
| | GET | `/api/academics/my-classes/` | Class picker |

---

## Bursar

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/bursar` | GET | `/api/finance/dashboard/collections/?term=` | Dashboard |
| `/bursar/fee-structures` | CRUD | `/api/finance/fee-structures/` | ViewSet |
| `/bursar/payment-account` | GET/PUT/PATCH | `/api/finance/payment-account/` | Bank / Paystack subaccount. `account` takes payments; `replacement` is new details awaiting approval, or null |
| `/admin/payment-account` (form) | GET | `/api/finance/banks/` | Admin. `{results: [{code, name}]}` sorted by name: Paystack's NGN banks, active only, cached 24 h. 502 if Paystack is down |
| | POST | `/api/finance/payment-account/lookup/` `{bank_code, account_number}` | Admin. Returns `{account_name, account_number, bank_code, bank_name}`; saves nothing. 10-digit number; 400 `account_number` when the bank can't find it; 409 once the school has an account, unless it was released for a change; throttled (`BANK_RESOLVE_THROTTLE_RATE`, default 30/hour per admin). The form then POSTs `/payment-account/` with `account_name` so the server re-checks the name |
| `/bursar/invoices` | — | — | **Gap:** no bursar invoice list endpoint; parent-only `my-invoices/`. UI may show generate result / empty until API adds list |
| `/bursar/invoices/generate` | POST | `/api/finance/invoices/generate/` | Generate for class/term |
| `/bursar/payments` | GET | `/api/finance/dashboard/collections/?term=` | Recent activity via dashboard if exposed |
| `/bursar/payments/manual` | POST | `/api/finance/payments/manual/` | Cash / bank transfer |

---

## Parent

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/parent` | GET | `/api/academics/my-students/` | Linked children |
| `/parent/students` | GET | `/api/academics/my-students/` | List |
| | GET | `/api/academics/my-students/<uuid>/` | Detail placeholder |
| `/parent/results` | GET | `/api/assessment/results/student/?student=&term=` | Term results; `subject_results[].is_assessed` false → "Not assessed" (left out of the average) |
| | GET | `/api/assessment/report-cards/?student=&term=` | PDF (published: stored copy, rendered and stored if missing; unpublished: live preview) |
| `/parent/attendance` | GET | `/api/attendance/summaries/student/?student=&term=` | Summary |
| | GET | `/api/attendance/parents/daily/?student=&term=` | Daily log |
| `/parent/fees` | GET | `/api/finance/my-invoices/` | Invoices |
| `/parent/fees/pay` | POST | `/api/finance/payments/initialize/` | Paystack init |
| `/parent/fees/result` | POST | `/api/finance/payments/verify/` | Verify reference |
| `/parent/more` | POST | `/api/auth/logout/` | Logout |
| `/link-student` | POST | `/api/academics/linking-codes/redeem/` | Redeem code |

---

## Platform (`apps/platform` — not the tenant app)

| UI route (platform host) | Method | Path | Scope |
|---|---|---|---|
| `/login` | POST | `/api/auth/login/` | **platform** — omit `X-Tenant-Slug` |
| `/forgot-password` | POST | `/api/auth/password/reset/` | platform — same response whether or not the email exists |
| `/reset-password?uid=&token=` | POST | `/api/auth/password/reset/confirm/` | platform — link from the reset email (`PLATFORM_FRONTEND_ORIGIN`) |
| `/` (revenue) | GET | `/api/platform/revenue/?from=&to=` | platform — optional inclusive ISO dates |
| `/tenants` | GET | `/api/platform/tenants/?search=&page=` | platform — paged; `search` on school name, schema or domain. School name, schema, slug, primary domain, `is_active`, `created_at`, plus `root_domain` beside the page fields |
| `/tenants` (New school) | POST | `/api/platform/tenants/` `{school_name, slug, admin_email}` | platform — creates schema + migrations + `{slug}.{TENANT_ROOT_DOMAIN}`, emails the first-admin invite. A few seconds |
| `/tenants/[id]` | GET | `/api/platform/tenants/{id}/` | platform — members by role, students, admins, pending admin invites, bank account, revenue, last webhook |
| `/tenants/[id]` | PATCH | `/api/platform/tenants/{id}/` `{school_name?, is_active?}` | platform — inactive locks every user out and stops webhook routing |
| `/tenants/[id]` | POST | `/api/platform/tenants/{id}/admin-invites/` `{email}` | platform — emails a school-admin invite; replaces a pending one for the same email |
| `/tenants/[id]` (Danger zone) | POST | `/api/platform/tenants/{id}/change-address/` `{new_slug, confirm_slug, password, totp_code?, keep_old_address}` | platform — `confirm_slug` must equal the current address; password (+ TOTP when the operator has a device) re-verified; wrong passwords count toward lockout. Old address kept as an alias by default; school admins emailed. Auth throttle |
| `/tenants/[id]` (Danger zone) | POST | `/api/platform/tenants/{id}/delete/` `{confirm_slug, password, totp_code?}` | platform — only for an **inactive** school with **no online payment records**; same re-verification; drops the schema. Auth throttle |
| `/bank-accounts` | GET | `/api/platform/payment-accounts/?status=pending_approval\|approved&change_requested=true\|false&page=` | platform — paged school settlement accounts across schools. The shell also polls `pending_approval` for the nav badge (reads `count`) |
| `/bank-accounts` | POST | `/api/platform/payment-accounts/{schema}/approve/` | platform — turns on online payments for that school, or swaps in the replacement (`replaces` on the pending row) |
| `/bank-accounts` | POST | `/api/platform/payment-accounts/{schema}/release/` | platform — lets a school that asked for a change submit new details; the current account stays active. 409 if not requested or already released |
| `/bank-accounts` | POST | `/api/platform/payment-accounts/{schema}/reject/` `{reason}` | platform — removes the pending account; school admins are emailed the reason |
| `/webhooks` | GET | `/api/platform/webhooks/?page=` | platform — every `WebhookLog` row, newest first, paged (the 100-row cap is gone). Truncated error and payload preview. No replay |
| `/account` | POST | `/api/auth/password/change/` | platform — signs out every session |

Paystack webhooks: `POST /api/webhooks/paystack/` on Django only — never in Next.

---

## Public / shell

| UI route | API |
|---|---|
| `/` | Landing — no API; platform card → absolute `https://{PLATFORM_HOST}` / local `http://platform.localhost:3001` |
| `/403` | Forbidden — no API |
| `/dev/ui` | Design kitchen sink — no API |
| `/dev/api-ping` | Tenant-scoped verify ping (prompt 01) |
| `/api/health` (route handler, tenant and platform apps) | None. Next.js liveness for the Docker `HEALTHCHECK` and smoke tests: `{"status":"ok"}` |

API health (no `X-Tenant-Slug`, no auth; used by Docker, the deploy workflow and UptimeRobot, not by the UI):

| API | Response |
|---|---|
| `GET /api/health/` | `{"status":"ok","release":"<sha7>"}`. No database query |
| `GET /api/health/ready/` | `{"status","checks":{"database","cache","storage"}}`, 200 or 503 |

---

## Bruno reference folders

| Domain | Bruno folder |
|---|---|
| Auth + invites | `EMS-api/bruno/Auth/` |
| Parent signup/link | `EMS-api/bruno/Parents/` |
| Academics CRUD | `EMS-api/bruno/Academics/` |
| Assessment | `EMS-api/bruno/Assessment/` |
| Attendance | `EMS-api/bruno/Attendance/` |
| Finance | `EMS-api/bruno/Finance/` |
| Communications | `EMS-api/bruno/Communications/` |
| Setup checklist, class preset, parent invites | `EMS-api/bruno/Onboarding/` |
| API health and readiness | `EMS-api/bruno/Health/` |

---

## Known API gaps (do not invent)

1. No bursar/admin invoice **list** — only `invoices/generate/` + parent `my-invoices/`.
2. No staff membership **list** — invite create only.
3. No platform tenant-provision wizard or webhook replay. Read lists: `GET /api/platform/tenants/` and `GET /api/platform/webhooks/`, plus `GET /api/platform/revenue/`.
4. Local cross-site cookie: refresh/CSRF may fail on `*.localhost` → `localhost:8000` until a same-site local parent domain is used.


## School admin additions (2026-12-01)

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/admin/students/import` | POST (multipart) | `/api/academics/students/import/` | `file`, `term?`, `dry_run`, `skip_invalid` |
| `/admin/students/[id]` | GET | `/api/academics/students/{id}/profile/` | One-page record |
| `/admin/rollover` | POST | `/api/academics/rollover/` | `dry_run` preview / run |
| `/admin/results` | GET | `/api/assessment/results/class/` | Per-student status; `missing_marks` summary + `rows[].missing_marks` |
| `/admin/results` | POST | `/api/assessment/results/publish/` | 400 `code: missing_marks` (with breakdown) unless `allow_missing_marks: true` |
| `/admin/results` | POST | `/api/assessment/results/recompute/`, `/publish/`, `/unpublish/` | |
| `/admin/results` | POST | `/api/assessment/report-cards/regenerate/` | "Regenerate report cards" (published classes). `{class_level, arm, term}` → `{queued}`; 400 if the class isn't published. Throttle 5/hour |
| `/admin/finance/invoices`, `/payments`, `/payments/manual` | — | same as bursar | shared screens |
| `/admin/finance/payments` | POST | `/api/finance/payments/{id}/reverse/` | admin only, `{reason}` |
| `/admin/finance/audit` | GET | `/api/finance/audit-logs/` | read-only |
| `/profile` | PATCH | `/api/auth/me/` | own name |

## Receipts and arm billing (2026-12-02)

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/bursar/invoices/generate` | POST | `/api/finance/invoices/generate/` | `term`, `class_level?`, `arm?` (arm needs class_level) |
| Payment tables, `/bursar/payments/manual` | GET | `/api/finance/payments/{id}/receipt/` | PDF; admin/bursar; `Accept: */*` |
| `/parent/fees`, `/parent/fees/result` | GET | `/api/finance/my-payments/{id}/receipt/` | PDF; parent's own children |
| `/parent/fees` | POST | `/api/finance/my-payments/{id}/check/` | "Check payment status" on own unconfirmed Paystack attempt; same outcomes as staff check-gateway |
| `/parent/fees/result` | POST | `/api/finance/payments/verify/` | response adds `receipts[]` |
| Payment tables (admin/bursar) | POST | `/api/finance/payments/{id}/check-gateway/` | Check with Paystack; returns `outcome`, `message`, `payment` |
| `/bursar/finance-log`, `/admin/finance/audit` | GET | `/api/finance/audit-logs/` | `action?`; rows include `actor_name` |

## School onboarding (2026-12-04)

See `EMS-api/EMS-Onboarding-Playbook.md`. All admin endpoints are 403 for teachers, bursars and parents.

| UI route | Method | Path | Notes |
|---|---|---|---|
| `/admin/setup`, dashboard `SetupCard`, sidebar | GET | `/api/academics/setup/` | Six steps (`profile`, `school_year`, `students`, `staff`, `fees`, `parents`) with `state` (`done` / `in_progress` / `not_started` / `waiting` / `skipped`), `summary`, `href`, `counts`, `locked`; plus `done`, `total`, `can_finish`, `completed_at` |
| `/admin/setup` | POST | `/api/academics/setup/skip/` | `{step, skipped?}`; only `profile`, `fees`, `parents` can be skipped (others 400). `skipped: false` undoes. Returns the checklist |
| | POST | `/api/academics/setup/finish/` | 400 with the steps left until every step is done or skipped |
| | POST | `/api/academics/setup/reopen/` | Clears `completed_at` |
| `/admin/academics` (Classes tab) | POST | `/api/academics/class-levels/preset/` | `{groups: [nursery|primary|jss|ss], arms: ["A"] | ["A","B"]}`. Adds only missing classes (names matched ignoring case/spaces); 201 when something was added, 200 when nothing was. Returns `created_levels`, `created_arms`, `skipped` |
| `/admin/setup/parents` | GET | `/api/communications/parent-invites/summary/` | `totals` and per-class `classes[]`: `linked`, `invited` (last 30 days), `failed`, `no_contact`, `not_invited` |
| | POST | `/api/communications/parent-invites/preview/` | `{class_arm_ids?, channels?, resend?}` → `groups` (one per parent), `no_contact`, `invalid` (with `reason`), `recently_invited`, `totals`. Writes nothing |
| | POST | `/api/communications/parent-invites/send/` | Same body. 201 `{…plan, batches}`; 400 when no one is left (24-hour guard unless `resend: true`) |
| | GET | `/api/communications/parent-invites/` | One entry per batch, newest first, 25 a page. `?channel=&status=&arm=&page=` |
| | POST | `/api/communications/parent-invites/{batch}/resend/` | Failed batches only; otherwise 400 |
| | GET | `/api/communications/parent-invites/slips.pdf` | `?class_arm_ids=a,b&only_without_contact=true`. PDF, `Accept: */*`; 8 slips per A4 page; records printed invites. 400 JSON when no one needs a slip |
| `/admin/students` | — | — | Header link "Invite parents" → `/admin/setup/parents` |
| `/parents/signup?codes=A,B` | POST | `/api/memberships/parents/signup/` | Optional `codes` (list or comma string, max 10, dashes ignored) ride in the signed token. An existing member gets a login link with `?codes=` |
| `/parents/signup/confirm` | POST | `/api/memberships/parents/signup/confirm/` | Response adds `linked: [{student_id, name}]` and `not_linked: [{code, reason}]`; a bad code doesn't stop the signup. `session` (login-shaped) only when the account was just created; `null` for an existing account, which signs in with its own password |
| `/login?codes=A,B` → `/parent` | POST | `/api/academics/linking-codes/redeem/` | Codes kept in sessionStorage (`kowe.pendingCodes`) and redeemed one by one by `PendingCodes` on the parent home |
| `/link-student?code=` | POST | `/api/academics/linking-codes/redeem/` | Accepts `ABCD-EFGH`; response adds `student_name` |

Bruno: `EMS-api/bruno/Onboarding/`, run with `scripts/run-onboarding.sh`.

---

## List pagination (2026-12-08)

Playbook: `EMS-api/EMS-Pagination-Playbook.md`. Every list a screen shows as a table pages on the server.

**Shape everywhere:** `{count, next, previous, results}` (`StandardPagination`; `?page=`, `?page_size=` up to 1000, default 200). Table screens always send `page_size=50` (`LIST_PAGE_SIZE` in `lib/api/paginate.ts`, one per app). Pickers and lookups read every page with `fetchAllPages`; `unwrapList` (first page only) is gone from the tenant app.

**Frontend plumbing (both apps):**
- `components/ui/pager.tsx` `<Pager label page pageSize count onPage busy noun>`: "Showing 51–100 of 1,240" · Previous · Page n of m · Next. Controls hide when one page holds everything.
- `lib/list-params.ts` `useListParams({ prefix?, defaults })`: page and filters in the URL (`router.replace`, `scroll: false`), search (`q`) debounced 300 ms, filter changes reset to page 1, prefixes for two lists on one page (`mpage`/`ipage`). Pages using it render under `<Suspense>`. `useClampPage` fixes the URL when `fetchPage` clamped an out-of-range page.
- `fetchPage(path, params)` returns `{count, results, page}`; an out-of-range page (API 404) falls back to the last page.
- `components/academics/StudentSearchField.tsx`: type-to-search student picker (20 server matches on name or admission number). `EntitySearchField` gained `onQueryChange` for server search.

| UI route | Path | Filters / notes |
|---|---|---|
| `/admin/students` | `/api/academics/students/` | `q`, `class` (or `unplaced`), `arm`, `parent` in the URL |
| `/admin/staff` | `/api/memberships/members/`, `/api/memberships/invites/` | **New `search`** (name or email) on both. Members: `mq`, `mrole`, `mpage`; invites: `iq`, `ipage` |
| `/admin/enrollment` | `/api/academics/enrollments/` | **New filters** `term`, `class_level`, `arm`, `status`, `search` (400 on a bad value). Defaults to the current term; `?term=all` for every term. Enroll picker is `StudentSearchField` |
| `/admin/notifications` | `/api/communications/notifications/` | `status`, `channel`, `trigger`, `from`, `to` in the URL |
| `/admin/finance/audit` | `/api/finance/audit-logs/` | `action`; the hard `page_size=200` is gone |
| `/admin/announcements` | `/api/communications/announcements/` | **Now paged** (was the newest 100). Sending returns to page 1 |
| `/admin/transcripts` | `/api/assessment/transcripts/requests/`, `/issued/` | **Now paged** (were bare arrays capped at 200). `rpage` / `ipage`; the waiting count comes from `?status=pending` `count`. Issued `student` must be a uuid (400) |
| `/bursar/invoices` | `/api/finance/invoices/` | **New** `student` (uuid) and `search` (student name or admission number); term defaults to the current term (`?term=all`), `class`, `balance=outstanding`, `q`. The term list comes from `terms.list()` |
| `/bursar/payments` | `/api/finance/payments/` | `term` (current by default; all terms when opened for one `invoice`), `status`, `invoice` |
| `/bursar/payments/manual` | `/api/finance/invoices/?student=` | Pick the student (`StudentSearchField`), then that student's invoices. `?invoice=` preselects both |
| Parent transcripts, student profile card | `/api/assessment/transcripts/requests/`, `/issued/?student=` | Read every page (`fetchAllPages`) |
| platform `/tenants`, `/webhooks`, `/bank-accounts` | see Platform | `q` + page; page; `show` + page |

Seed data for checking pagers (dev only): `python manage.py seed_list_volume --schema testacademy`. Bruno: `EMS-api/bruno/Pagination/`.

