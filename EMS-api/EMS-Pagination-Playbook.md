# EMS List Pagination — Coding Agent Prompt Playbook

**Purpose:** Every list that can grow past one screen pages on the server, with one shared pager, page and filters kept in the URL. This fixes two kinds of bug found in the 2026-12-08 audit:
- **Silent truncation:** some screens read only the API's first page (200 rows) and never show the rest, with no hint that rows are missing.
- **Load-everything screens:** others fetch every page up front and render thousands of rows (or a 1,000-item dropdown), getting slower every term.

**Out of scope (later):** the bank-picker/account-name lookup and signing in automatically after signup (separate playbooks); virtualised tables; sorting by column.

**Written against the code as of 2026-12-08** (branch `deploy/r2-storage-foundation`, after the Paystack callback change). Every "existing" reference below was checked against the code; re-check if the code has moved on.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| API pagination | `config/pagination.py` `StandardPagination` (`{count, next, previous, results}`, `?page=`, `?page_size=` up to `API_MAX_PAGE_SIZE` 1000, default `API_PAGE_SIZE` 200); `paginate_list()` for hand-written `APIView`s | Default stays 200 so pickers that read everything keep working. Screens ask for `page_size=50`. |
| Fetch every page | `EMS-frontend/apps/tenant/src/lib/api/paginate.ts` `fetchAllPages<T>()` (stops after 50 pages) | Right for **pickers and lookups**, wrong for **tables**. |
| First page only | `unwrapList()` in `lib/api/memberships.ts`, `lib/api/communications.ts`, `lib/api/assessment.ts` | **The source of the silent truncation.** Any list a screen relies on being complete must not use it. |
| The one good pager | `app/(staff)/admin/students/page.tsx`: `PAGE_SIZE = 50`, `academicsApi.students.page(params)` (server search + class/arm/unplaced filters), Previous / "Page n of m" / Next, `keepPreviousData` | The pattern to generalise. Page state is component state today (lost on refresh/back). |
| Infinite feed | `app/(staff)/admin/activity/page.tsx` (`useInfiniteQuery`) | Leave as is: a feed, not a table. |
| Paged batches | `app/(staff)/admin/setup/parents/page.tsx` `parentInvitesApi.list(page)` | Move onto the shared `<Pager>` for consistency; API unchanged. |
| Type-to-search picker | `components/ui/entity-search-field.tsx` (`EntitySearchField`, debounced, `EntitySearchOption` with extra match tokens) | Use for the enrollment student picker and the manual-payment student picker. |
| UI kits | `apps/tenant/src/components/ui/*`, `apps/platform/src/components/ui/*` (separate copies, no shared package) | `<Pager>` is added to **both**, same props. |
| Current term | `lib/api/academics.ts` `currentTerm(terms)` (first `is_active` term) | Default filter for enrollment, invoices, payments. |

### List-by-list state (verified)

| Screen | Data call today | Problem | API list view |
|---|---|---|---|
| `admin/staff` members | `membershipsApi.members.list()` → `unwrapList` | **Truncated at 200** | `SchoolMembershipViewSet` (`memberships/views.py:54`): `role`, `is_active` filters, **no search** |
| `admin/staff` invites | `membershipsApi.invites.list()` → `unwrapList` | **Truncated at 200** | `StaffInviteViewSet` (`:191`): `status` filter, **no search** |
| `admin/assignments`, `admin/activity` (pickers) | `members.list()` | **Truncated at 200**: teachers past 200 can't be assigned | same |
| `admin/notifications` | `communicationsApi.notifications.list()` → `unwrapList` | **Truncated at 200**, grows fastest | `NotificationLogViewSet` (`communications/views.py:26`): `status`, `channel`, … filters, paginated |
| `admin/finance/audit` | `financeApi.auditLogs()` with `page_size=200` | **Truncated at 200** | `FinanceAuditLogListView` (`finance/views.py:793`): `action` + filters, `paginate_list` |
| `admin/announcements` | `announcementsApi.list` (`lib/api/communications.ts:124`) → `{results}` | **Capped at 100 on the server** (`[:100]`, `communications/announcements.py` ~197) | `AnnouncementListView`: not paginated |
| `admin/enrollment` | `enrollments.list()` + `students.list()` → `fetchAllPages` | Every enrollment of **every term**, all students in one `<select>` | `EnrollmentViewSet` (`academics/views.py:357`): **no filters at all** |
| `bursar/invoices` | `listInvoices()` twice → `fetchAllPages`; the unfiltered fetch exists only to build the term dropdown | Loads every invoice, twice | `StaffInvoiceListView` (`finance/views.py:348`): `term`, `class_level`, `balance=outstanding`, paginated; **no `student`/search** |
| `bursar/payments` | `listPayments()` → `fetchAllPages` | Loads every payment | `StaffPaymentListView` (`:824`): `invoice`, `status`, `term`, paginated |
| `bursar/payments/manual` (invoice picker) | `listInvoices()` → `fetchAllPages` into a dropdown | Every invoice in one dropdown | same as invoices |
| `admin/transcripts` | `transcriptsApi.requests()` / `.issued()` | API returns **bare arrays**, unpaginated | `assessment/transcript_views.py` `TranscriptRequestListView` (`:153`) + `IssuedTranscriptListView` (`:284`). Also called by `components/transcripts/ParentTranscripts.tsx` and `StudentTranscriptsCard.tsx` |
| platform `tenants` | `fetchTenants()` | All schools at once | `platform_admin/views.py:178`: `{count, root_domain, results}`, not paginated |
| platform `webhooks` | `fetchWebhookLogs()` | Newest 100 only (`WEBHOOK_LIST_LIMIT`), no way to older rows | `platform_admin/views.py:327` |
| platform `bank-accounts` | `fetchPaymentAccounts(status)` → `results` | Reads only what's returned; view builds a list across every school schema | `platform_admin/views.py:399`, not paginated |

**Already fine, no change:** `admin/activity` (infinite), the dashboard (`/admin` shows per-class aggregates; to-dos capped), teacher screens and class results (one class each), parent screens (one family each).

---

## Decisions (settled in conversation; change here first, then everywhere below)

**D1 — One pager.** A shared `<Pager>` in both UI kits: `Showing 51–100 of 1,240` · **Previous** · `Page 2 of 25` · **Next**. Hidden when everything fits on one page (the count line still shows). Buttons disabled while fetching and at the ends. `nav` with an `aria-label` naming the list. Turned down on the intensity dial (dense data surfaces): plain secondary buttons, no shadow flourish.

**D2 — 50 rows per page.** `LIST_PAGE_SIZE = 50`, one constant per app. Screens always send `page_size=50`; the API default (200) is untouched for pickers.

**D3 — Page and filters live in the URL.** `?page=3&term=…&q=…`. Back, refresh and shared links keep position; opening an invoice and coming back returns to the same page. Changing any filter or search resets `page` to 1. Updates use `router.replace(..., { scroll: false })` (no history entry per keystroke). Search is debounced 300 ms before it reaches the URL. Pages with two lists use prefixed keys (`mpage`, `ipage`).

**D4 — Tables page on the server; pickers read everything.** Table screens call a `fetchPage` helper and render one page. Lists used as **pickers or lookups** (`members.list()` for assignments/activity, etc.) switch from `unwrapList` to `fetchAllPages`, so nothing is silently truncated. Large pickers (students, invoices) become **type-to-search** with `EntitySearchField`, never a full dropdown.

**D5 — Enrollment defaults to the current term,** with filters for term, class, arm, status and a name/admission-number search. The "enroll a student" picker is a type-to-search field.

**D6 — Invoices and payments default to the current term,** switchable to any term or "All terms". The term dropdown comes from `terms.list()`, not from invoices (the second invoice fetch is deleted). The manual-payment screen picks a **student** by search, then shows only that student's invoices.

**D7 — Staff:** members and invites each page separately; members and invites get a server-side `search` (name or email).

**D8 — Platform:** tenants page with a name/slug search; webhooks page through all rows (the 100 cap is removed); bank accounts page.

**D9 — Out-of-range pages** (e.g. `?page=40` after a filter shrank the list) fall back to the last page rather than showing an error. The API's 404 for an invalid page is caught in `fetchPage` and retried at `page=1` only when the count is unknown; otherwise the hook clamps to the last page.

**D10 — API shape stays `{count, next, previous, results}` everywhere.** Endpoints that return bare arrays or capped lists today (announcements, transcripts, platform tenants/webhooks/bank accounts) move to it; their existing callers switch to `fetchAllPages` or the pager in the same prompt so nothing breaks in between. Platform tenants keep `root_domain` alongside the page fields.

---

## Primer — paste this once at the start of the session

```
Continuing Kowe (EMS), the multi-tenant K-12 school management system
(Django + DRF + django-tenants API in EMS-api/, Next.js apps in
EMS-frontend/apps/{tenant,platform}). Tenant comes from the
X-Tenant-Slug header, never Host.

This session makes every growing list page on the server with one shared
pager, page + filters in the URL. Read EMS-api/EMS-Pagination-Playbook.md,
sections "What already exists" (including the list-by-list table) and
"Decisions" (D1-D10), before writing code. The decisions are settled;
flag anything in the code that contradicts them instead of working
around it.

Conventions: API lists return {count, next, previous, results} via
StandardPagination / paginate_list; screens send page_size=50; never use
unwrapList for a list a screen needs complete (tables use fetchPage,
pickers use fetchAllPages or EntitySearchField); every new filter is
validated server-side and covered by a test; existing permissions are
untouched. API tests: `.venv/bin/python -m pytest -q -p no:cacheprovider`
(SQLite). Frontend: typecheck + lint for both apps. Follow
EMS-frontend/DESIGN.md; data tables sit at the quiet end of the
intensity dial. After each prompt, list assumptions and what you verified.
```

---

## Prompt 1 — API: filters, search and consistent pages

```
API changes so every list in the table above can be paged and filtered
on the server (D5-D8, D10). Keep StandardPagination's defaults.

1. academics EnrollmentViewSet (academics/views.py:357): filters term,
   class_level, arm, status (validate against the model's choices; 400
   on a bad value), search (student first/last name or admission number,
   icontains); order by student last name, first name, then id.
2. memberships: `search` on SchoolMembershipViewSet (user first/last
   name or email) and StaffInviteViewSet (email, first/last name if
   stored). Existing role/is_active/status filters unchanged.
3. finance StaffInvoiceListView (finance/views.py:348): add `student`
   (uuid) and `search` (student name or admission number). Existing
   term / class_level / balance filters unchanged.
4. communications AnnouncementListView: remove the [:100] cap, return
   paginate_list (newest first). Keep the per-item payload/stats.
5. assessment transcript lists (TranscriptRequestListView and
   IssuedTranscriptListView): return paginate_list for every caller, newest first;
   keep each role's existing row scoping.
6. platform_admin: tenants GET (views.py:178) paginated with `search`
   (school name, slug, schema) and root_domain kept in the body
   (subclass the paginator's get_paginated_response or add it after);
   webhooks (:327) paginated, WEBHOOK_LIST_LIMIT removed; payment
   accounts (:399) paginate the assembled list (paginator accepts a
   list) keeping the status filter and order.

Tests for each: filter narrows, search matches name and admission
no./email, bad filter value -> 400, page_size=50 gives count/next, an
admin from school A sees only school A rows, permissions unchanged
(teacher/parent 403 where they are today). Update any existing tests
that expected bare arrays or the 100 cap.
```

**Verify:** the API suite passes. `bru`/curl against local `testacademy` shows `count`/`next` on every endpoint listed, and `?page=2&page_size=1` returns the second row.

---

## Prompt 2 — Shared pager, URL state and fetch helpers

```
Frontend plumbing in BOTH apps (tenant and platform) (D1-D4, D9).

1. components/ui/pager.tsx in each app, exported from ui/index.ts:
   <Pager label="Invoices" page={n} pageSize={50} count={total}
          onPage={(n) => ...} busy={isFetching} />
   Renders "Showing a–b of N" (or "No rows" / "N rows" when one page),
   Previous / "Page n of m" / Next; nav aria-label from `label`; buttons
   disabled when busy or at the ends; number formatting with
   toLocaleString('en-NG'). Quiet styling per DESIGN.md (secondary
   buttons, no extra shadow). Stack sensibly on phones.
2. lib/list-params.ts (each app): useListParams({ prefix?, defaults })
   built on useSearchParams/useRouter/usePathname. Returns
   { page, filters, setPage, setFilter, setSearch } where setFilter /
   setSearch reset page to 1, search is debounced 300 ms, writes use
   router.replace(url, { scroll: false }), defaults are omitted from
   the URL. Prefix supports two lists on one page (mpage/ipage).
   Every page using it must render under a <Suspense> boundary
   (Next 15 build requirement for useSearchParams) — add a tiny
   wrapper pattern and document it in the file header.
3. lib/api/paginate.ts: add fetchPage<T>(path, params) -> {count,
   results, page} that always sends page_size=LIST_PAGE_SIZE, and the
   D9 clamp (an invalid-page 404 retries at the last valid page once
   the count is known). Export LIST_PAGE_SIZE = 50 from one place.
4. Replace unwrapList with fetchAllPages in every list() helper that a
   picker or lookup relies on (memberships members/invites list,
   communications, assessment) so none silently stops at 200. Tables
   move to fetchPage in later prompts.
5. Move admin/students onto <Pager> + useListParams (q, class_level,
   arm, placement, page) with no behaviour change other than URL state.
   Same for admin/setup/parents' sent-batches table.

Unit-test the pure parts if the app has a test setup (range text,
clamp); otherwise note the manual checks.
```

**Verify:** typecheck and lint are clean in both apps; `next build` succeeds for both (catches a missing Suspense boundary). On `admin/students`: go to page 3, open a student, press Back, and you're on page 3 with the same filters; a refresh keeps it; typing a search resets to page 1.

---

## Prompt 3 — Staff: members and invites

```
admin/staff (D7). Members table: fetchPage on /api/memberships/members/
with role (existing filter UI), is_active, q (new search box) and
mpage. Invites table: fetchPage on /api/memberships/invites/ with its
status filter and ipage. Each table gets its own <Pager>. Mutations
(role change, deactivate, revoke, resend) invalidate only the affected
query and keep the current page; if a page empties after a deactivate
or revoke, step back one page. admin/assignments and admin/activity keep
members.list() (now fetchAllPages, Prompt 2) for their pickers.
```

**Verify:** with more than 50 staff (seed them, below), both pagers appear; search finds a member on page 3; revoking the last invite on a page steps back a page; the assignments teacher picker lists all of them.

---

## Prompt 4 — Notifications, finance audit, announcements

```
Page the three log screens.
- admin/notifications: fetchPage with its existing filters (status,
  channel, ...) in the URL; the "stuck" panel is unchanged. Resend keeps
  the page.
- admin/finance/audit: fetchPage with `action` (+ its other filters) in
  the URL; drop the hard page_size=200.
- admin/announcements: fetchPage on the now-paginated endpoint; creating
  or sending an announcement returns to page 1 so the new one is visible.
Each gets a <Pager>.
```

**Verify:** each screen shows "Showing 1–50 of N" with N above 200 (seed data), and page 5 shows rows that were invisible before.

---

## Prompt 5 — Enrollment

```
admin/enrollment (D5).
- Table: fetchPage on /api/academics/enrollments/ with term (default:
  currentTerm(); "All terms" option), class_level, arm, status, q, page
  in the URL. The arm filter only lists arms of the chosen class.
- "Enroll a student": replace the all-students <select> with
  EntitySearchField backed by academicsApi.students.page({search,
  page_size: 20}); options show name, admission number and current
  class. Sessions/terms/class levels/arms stay full lists (small).
- After enrolling or changing a status, invalidate the enrollment query
  and keep the page.
Remove the students.list() and enrollments.list() calls from this page.
```

**Verify:** the page loads only the current term's first 50 enrollments (check the network panel: one request, `page_size=50`); switching to last term works; finding and enrolling a student by admission number works without loading every student.

---

## Prompt 6 — Invoices, payments, manual payment

```
bursar/invoices, bursar/payments, bursar/payments/manual (D6).
- Invoices: one fetchPage query with term (default currentTerm(),
  "All terms" option), class_level, outstanding-only and q (student
  name/admission no.) in the URL. Term options from
  academicsApi.terms.list(). Delete the unfiltered allInvoices query and
  the termOptions-from-invoices memo.
- Payments: fetchPage with term (default current), status, and the
  existing invoice filter; <Pager>.
- Manual payment: pick the student with EntitySearchField (students.page
  search), then load that student's invoices via
  listInvoices({ student }) (all pages; a student has few). The rest of
  the form is unchanged.
Totals or summary cards on these pages must come from the API (an
existing summary endpoint), never from summing one page; flag any that
currently sum the loaded rows.
```

**Verify:** the invoices page makes one list request on load; "All terms" pages through older invoices; recording a manual payment for a student found by search works end to end; no summary number changes when you move between pages.

---

## Prompt 7 — Transcripts

```
admin/transcripts: page the requests table and the issued table
separately (rpage / ipage), each with its existing filters in the URL.
components/transcripts/ParentTranscripts.tsx and StudentTranscriptsCard.tsx
switch to fetchAllPages (their lists are per child and short), so the
shape change from Prompt 1 doesn't break them.
```

**Verify:** admin tables page; the parent transcripts screen and the student profile card still show every row.

---

## Prompt 8 — Platform app

```
apps/platform (D8): tenants list with a search box and <Pager>
(root_domain read from the same response); webhooks list with <Pager>
(older deliveries now reachable); bank-accounts with <Pager>, keeping
the status tabs (the "change requested" tab filters on the server if
the API supports it; otherwise add `change_requested=true` to the API in
this prompt rather than filtering one page on the client).
```

**Verify:** typecheck, lint and `next build` for platform; with more than 50 seeded schools the tenants pager and search work.

---

## Prompt 9 — Seed data, docs, changelog

```
1. A management command `seed_list_volume --schema <schema>` (dev only,
   refuses when DEBUG is False) that adds enough rows to exercise every
   pager: ~260 staff memberships + invites, ~1,200 students with
   enrollments across 3 terms, invoices + payments, ~600 notification
   logs, ~260 finance audit rows, ~120 announcements, ~60 transcript
   requests. Idempotent per run tag.
2. EMS-frontend/docs/API_MAPPING.md: new filters/search params and the
   paginated shapes. Both CHANGELOGs. CLAUDE.md current state (shared
   Pager, URL list state).
3. Bruno: one request per changed endpoint with page_size=2.
```

**Verify:** `python manage.py seed_list_volume --schema testacademy` runs twice without duplicating; the docs list every changed endpoint.

---

## After completing this playbook

- [ ] No screen uses `unwrapList` for a list it needs complete (`grep -rn unwrapList apps/*/src` shows only intentional single-page reads, each commented).
- [ ] Every table screen in the list-by-list table shows `<Pager>`, sends `page_size=50`, and keeps page + filters across Back and refresh.
- [ ] Enrollment, invoices and payments open on the current term.
- [ ] No full-school dropdowns remain: student and invoice pickers are type-to-search.
- [ ] With seed data, every screen that used to stop at 200 now reaches the last row.
- [ ] API suite passes; tenant and platform typecheck, lint and `next build` are clean.
- [ ] Phone width (390 px): pagers and filters wrap without horizontal scroll.
