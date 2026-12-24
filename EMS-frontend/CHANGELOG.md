# EMS-frontend changelog

## Portal button in WhatsApp messages (2026-12-24)

- **`kowe.app/go/{slug}.{page}`** redirects WhatsApp message buttons to the school's portal (`apps/marketing/src/school-link.ts`, run by the Worker). Only known parent pages are allowed; anything else goes to the home page. `npm test --workspace=@ems/marketing` covers it, and CI runs it.
- **Fixed:** signing in from a link kept the page but lost its query, so a payment link didn't open its invoice (`RoleGuard`).

## Deletions (2026-12-24)

- **Delete my account** in Account, for parents.
- **Staff page:** admins can delete a deactivated staff member. Staff can't delete themselves.
- **Old records** (`/admin/old-records`): delete a past term's attendance or remarks, or the contacts of parents whose children have left. It shows the count before asking.
- **Student page:** delete one student's attendance, remarks or parent contacts, or the student. A student with invoices can be deleted; the payment records stay.
- **Platform app, tenant page:** "Schedule deletion" for a school that is leaving, and cancel it.
- **Privacy policy and Terms** say how these work, and name the company, its RC number, address, privacy and support emails, and the Data Protection Officer. The effective dates, liability limit and court are still placeholders.

## Terms of Use draft (2026-12-24)

- **`kowe.app/terms`** is written, with marked placeholders for the company details, the liability limit and the court. It says Kowe is free for now. They are in `apps/marketing/src/lib/company.ts`, with what must be done before publishing.
- It has the same draft protection as the policy, tied to `NEXT_PUBLIC_TERMS_URL`. Both pages share `components/legal/LegalPage.tsx`.
- "Terms of Use" shows in the kowe.app footers once that variable is set (`components/legal/LegalLinks.tsx`).
- `TERMS_OF_USE.md` at the repo root is the same text in Markdown.

## Privacy policy draft (2026-12-24)

- **`kowe.app/privacy`** is written, with marked placeholders for the company details. Those, and what must be done before publishing, are in `apps/marketing/src/lib/company.ts`.
- While it is a draft, the page is hidden from search, a production build shows a short "still finishing" note instead, and a production build stops if `NEXT_PUBLIC_PRIVACY_URL` points to it.
- "Privacy policy" shows in the footer of every kowe.app page once `NEXT_PUBLIC_PRIVACY_URL` is set. The analytics prompt doesn't open over the policy itself.
- `PRIVACY_POLICY.md` at the repo root is the same text in Markdown.

## Analytics only after a yes (2026-12-24)

- **All three apps ask first.** PostHog doesn't start, store ids or send anything until the person accepts. The prompt gives only the purpose and links to the privacy policy. "Allow" is the primary button; "No thanks" is the same size beside it. `docs/analytics.md` has the details.
- **School and platform apps:** the answer is saved on the account, not the browser. "Help improve Kowe" is off unless they accepted, and the platform app's Account page now has it too.
- **kowe.app:** "Analytics choices" at the bottom of each page reopens the question. Clicks no longer send the text of what was clicked.
- **Fixed:** signing out used to turn analytics back on for someone who had turned them off.
- `login_failed` and `twofa_failed` are gone: they happen before anyone can have accepted.
- New optional build variable `NEXT_PUBLIC_PRIVACY_URL` (tenant, platform): the policy link in the prompt.

## Feedback loop: account email and rage clicks (2026-12-15)

- Identified persons in the tenant and platform apps now include `email` (the account email) alongside `first_name` and the internal flags. `identifyFromMe` already runs on login, session restore and profile update, so a returning user gets it on the next visit. Opt-out still drops the identify.
- `$rageclick` is turned on explicitly (`rageclick: true`, with autocapture left on) in the tenant, platform and marketing apps.
- The "Help improve Kowe" copy says the account email is included and student details stay hidden.

Status snapshot as of **2026-11-06** (evening: staff directory, guardians/linking codes, payment ledger, `/me` shell, academics U/D, assessment scheme, notifications, platform 2FA). This is the current state of the Next.js monorepo, not a release history. The school UI is wired through the Phase 5 publish gate and the same-day API gap-closure endpoints.

Apps: `apps/tenant` (`http://{slug}.localhost:3000`) and `apps/platform` (`http://platform.localhost:3001`). API host is `http://localhost:8000`. School calls send `X-Tenant-Slug`. The platform app omits it. Contract: `docs/API_MAPPING.md`, `docs/INTEGRATION.md`.

## Bank account changes no longer stop online payment (2026-12-14)

- **`/admin/payment-account`:** once the platform team releases a change, the form for the new account shows under the current one, which keeps taking payments until the new one is approved. "Keep the current account" cancels a replacement awaiting approval.
- **Platform `/bank-accounts`:** a pending replacement shows the account it replaces, on the card and in the approve dialog. Released accounts show "Being replaced".

## Fixes from staging E2E tests (2026-12-14)

- **Manual payment works for bursars again.** Its student search called the admin-only students API, so a bursar got no matches and could only record a payment from an invoice's "Record" link. `StudentSearchField` now takes `source="finance"`, which uses `/api/finance/students/` (admin and bursar).
- **`/admin/timetable` no longer scrolls sideways on phones.** The grid scrolls inside its card.
- **Full names match in every search box.** "Ada Okafor" and "Okafor, Ada" both work in the pickers, rollover, remarks and the teacher's class list (`lib/matches-search.ts`, the same rule as the API).
- Sign-in and 2FA errors are announced to screen readers (`role="alert"`) in the tenant and platform apps.

## Security fixes from staging QA (2026-12-14)

- Next.js 15.5.29 in all three apps, plus `npm audit fix`.
- Tenant and platform send security headers on every response (`securityHeaders` in each `next.config.ts`): no framing, no plugins, `nosniff`, a referrer policy, and HSTS (5 minutes for now). Script sources are not restricted yet.
- The unused `/_next/image` endpoint is off.
- `/dev/*` pages answer 404 in production builds (`src/app/dev/layout.tsx`).

## PostHog: errors, replay and product analytics (2026-12-10)

Plan and decisions: `EMS-api/EMS-PostHog-Playbook.md`. Event list and how to add one: `docs/analytics.md`.

- **Tenant and platform apps:** `posthog-js` 1.458.5, started in `src/instrumentation-client.ts` only when `NEXT_PUBLIC_POSTHOG_KEY` is set at build time. Traffic goes through `/ingest` (Next rewrites), so ad blockers don't drop it. On sign-in the user is identified by id with `first_name`, `role` and the `school` group; sign-out resets.
- **Privacy:** all replay text and inputs masked, 2FA setup and the results/marks/import pages blocked from replay, autocapture sends no text or attributes, and URLs keep only allowlisted query params (`scrubUrl`).
- **Errors:** route and global error boundaries, unhandled exceptions, and React Query failures with status 500+ or no response.
- **Events:** `report_card_downloaded`, `receipt_downloaded`, `fee_payment_started`, `fee_payment_abandoned`, `setup_step_opened`, `parent_invite_preview_opened`, `login_failed`, `twofa_failed`.
- **"Help improve Kowe"** on `/parent/account` and `/profile` turns browser analytics and replay off for this browser; parent signup says so under the submit button. An opted-out browser skips `/flags/` too.
- **Source maps** upload to PostHog in the Docker build when `POSTHOG_PERSONAL_API_KEY` (BuildKit secret) and `POSTHOG_PROJECT_ID` are set, then are deleted so they're never served. A failed upload warns instead of failing the build. The frontend images now need BuildKit.
- **Marketing site:** anonymous web analytics (no replay), `waitlist_cta_clicked` and `whatsapp_cta_clicked`, proxied by a small Worker (`apps/marketing/src/worker.ts`) that runs only for `/ingest/*`.

## Guardians drawer on the students list (2026-12-09)

- **`/admin/students`: Guardians opens a drawer from the row** (full screen on phones) instead of a panel at the very bottom of the page that nobody saw. It is titled with the student's name and admission number. Focus moves into it, Escape or ✕ closes it, and focus returns to the row's Guardians button. The guardians are a stacked list (name, primary and account badges, relationship, phone, email) instead of a five-column table, and the add-guardian and edit forms submit on Enter.
- **Reissuing a live code asks first** and says what it does: the current code stops working, and parents already linked keep their access. Issuing a code when none is unused goes straight through. **Unlink asks first** and says the parent loses access to the child's results, attendance and fees. Each of these, plus adding, linking, editing and making a guardian primary, ends with a toast. Errors show inside the confirm or the drawer.
- **Parent column and filter:** each row shows Linked, Code unused or No guardian, and a Parent filter (Any, Linked, Code not used yet, No guardian) sits beside "Class this term". It is kept in the URL (`?parent=`).
- **List polish:** the table no longer draws a frame inside the card; rows stay on one line at 1280px, stack on phones; "Not placed" and "Used" have readable contrast. Adding a student no longer opens the guardians view.
- **Edit opens a drawer too**, titled with the name and admission number. Enter saves, a toast confirms, and focus returns to the row's Edit button.
- **Copy is an icon** (new `CopyButton`) on the list, in the guardians drawer and in the new-student banner. It turns into a tick for two seconds and announces "Copied".
- **Edit is a pen icon** (`EditButton`, named for screen readers, e.g. "Edit Efe Abubakar") on the same tables, on calendar events and on each guardian in the guardians drawer. The calendar's "Remove" became the trash icon to match. Both buttons share one `IconButton` in `components/ui/icon-button.tsx`.
- **Delete is a red trash icon** (new `DeleteButton`, named for screen readers, e.g. "Delete Efe Abubakar") everywhere a table row had a Delete button: students, enrollment, assessment components, fee structures, and sessions, terms, classes, arms and subjects. It still opens the same confirm. With the icons, the students list's row actions fit on one line from 1280px.
- **Shared:** `Modal` has a `drawer` variant and hands focus back to its opener on close; `ConfirmDeleteModal` takes `pendingLabel` and `tone`; `Toast` shows in the top layer so it appears above an open dialog.
- Verified in headless Chromium at 1280px and 390px: open, focus in and back, reissue confirm (Escape closes only the confirm), add guardian with toast, unlink confirm and toast, and the parent filter. Typecheck and lint clean.

## Payment account page polish (2026-12-08)

- **No dead end without an authenticator.** The page checks your two-factor status first. If you have no authenticator, it says so before you fill anything in and links to Profile to set one up; the save used to fail with a 403 only after a full form and a bank lookup.
- **Save says what's missing** ("Confirm the name on the account.", "Enter the 6-digit code…") instead of sitting greyed out. The form is a real `<form>`, so Enter submits, and editing any field clears the last save error.
- **Bank search knows what people call banks:** GTB, UBA, FCMB, FBN, Stanbic, ALAT and others (`lib/finance/bank-aliases.ts`). It filters on every keystroke (262ms → 13ms to results).
- **Faster first paint of the form:** the bank list and 2FA status now load alongside the account instead of after it.
- **Saved account:** a ruled label/value list (valid `<dl>`), bank code shown beside the bank name, notes moved out of the list, and the header and card share one column so the status badge sits over the card.
- **Shared:** badges never wrap (both apps); a picked option in `EntitySearchField` uses the input colour.
- Verified in headless Chromium at 1280px and 390px: empty, typing, resolved, lookup error, no-authenticator, save error, and the awaiting-approval, configured and change-requested states. Typecheck and lint clean.

## Signing up signs you in (2026-12-08)

- **`/accept-invite`:** after accepting, staff land on their home page instead of the sign-in page. Admins and bursars go to authenticator setup (or the code step if they already have one), the same as after a password login.
- **`/parents/signup/confirm`:** a new parent lands on `/parent`. If any linking code failed, they see that note first, already signed in, with a Continue button. An email that already had a Kowe account still gets "Sign in".
- Shared `startSignupSession()` in `lib/api/auth.ts`. Verified: typecheck and lint clean, and the parent flow end to end against the dev API. Not yet clicked through in a browser.

## Bank picker on the payment account form (2026-12-08)

- **`/admin/payment-account`:** admins pick the bank by typing its name (Paystack's list) instead of entering a bank code. Once the account number has 10 digits, the form looks up the name on the account and shows it; the admin ticks "This is the school's account" before entering their authenticator code. The saved request carries that name, so the server re-checks it.
- Clear states for a bank list that won't load (with "Try again"), an account the bank can't find, and too many lookups.
- Verified: typecheck and lint clean. Not yet checked in a browser.

## List pagination (2026-12-08)

Playbook: `EMS-api/EMS-Pagination-Playbook.md`. Contract: `docs/API_MAPPING.md` "List pagination".

- **Shared pager:** `<Pager>` in both UI kits ("Showing 51–100 of 1,240", Previous / Page n of m / Next; hidden when one page holds everything). 50 rows a page (`LIST_PAGE_SIZE`).
- **URL list state:** `useListParams` (`lib/list-params.ts`, both apps) keeps page, filters and search (debounced 300 ms) in the URL, so Back, refresh and shared links keep the position. Two lists on one page use prefixes (`mpage`/`ipage`).
- **No silent truncation:** `unwrapList` (first 200 rows only) is gone. Pickers read every page; tables read one page with `fetchPage`, which falls back to the last page when the URL asks for one past the end.
- **Tenant screens paged:** students, setup/parents sent batches, staff members and invites (each with search; role filter on members), notifications, finance log, announcements, enrollment, invoices, payments, transcripts (requests and issued separately).
- **Enrollment, invoices, payments open on the current term**, with "All terms" and earlier terms in the filter. Enrollment adds class, arm, status and search filters. The invoices term list now comes from the terms API, and the second, unfiltered invoice fetch is gone.
- **Type-to-search pickers:** enrolling a student and recording a manual payment pick the student with `StudentSearchField` (20 server matches); manual payment then lists only that student's invoices. `?invoice=` links still preselect.
- **Platform:** tenants (search + pager), webhooks (older deliveries now reachable), bank accounts ("Change requested" filters on the server).
- **Academics:** Classes & arms tab: each class expands to show its arms, with "Add arm" on any class.
- Verified: typecheck and lint (0 errors) in both apps; `next build` succeeds for tenant and platform.

## Deployment readiness (2026-12-05 to 2026-12-06)

Playbook: `EMS-api/EMS-Deployment-Playbook.md` (Prompts 4 and 9); CI/CD: repo root `.github/workflows/`.

- **Admin Results:** "Regenerate report cards" for a published class (confirm modal, toast with the number queued). `lib/api/assessment.ts` `regenerateReportCards`.
- **Health routes:** `GET /api/health` in the tenant and platform apps (`{"status":"ok"}`, `no-store`, no tenant or auth logic). Both Dockerfiles have a `HEALTHCHECK` that calls it on `$PORT`.
- **Dockerfiles:** also copy `apps/marketing/package.json`, so `npm ci` matches the lockfile's three workspaces.
- **Tenant host parsing:** `getTenantSlug` returns null for `api.`, `ops.` and `www.` under the root domain.
- **Build args:** `.env.production.example` now has production (`kowe.app`) and staging (`kowe-staging.app`) values, including the marketing site's `NEXT_PUBLIC_*`. GitHub Actions passes them from the GitHub Environment. README documents the marketing site's Cloudflare custom domains.
- Verified: both images build with `--no-cache` and report healthy; typecheck clean; lint 0 errors.

## School app: parent results, payments and attendance; missing marks on Results (2026-12-02)

- **Parent Results:** a subject with no marks shows "Not assessed" (with a note that it isn't in the average) instead of 0.00.
- **Admin Results:** a "N marks still missing" box lists each subject ("English: no marks entered yet", "Mathematics: 1 score missing (1 student)"); each row shows its missing count; **Publish** with marks missing opens "Publish with missing marks?" and sends `allow_missing_marks` only after confirming.
- **Parent Fees:** each payment shows its date; an unconfirmed Paystack attempt is labelled "Not confirmed" with "don't pay again, check its status first", a **Check payment status** button (result stays on the row) and the reference to give the bursar. The pay page warns when an invoice has an unconfirmed attempt. Page wording fixed ("Invoices for all your linked children…"); the return page no longer says "Verifies the Paystack reference with EMS-api".
- **Parent Attendance:** the rate reads "In school 1 of 1 days recorded" (days the register was taken), totals sit two per row on phones, and dates read "Wed, 11 Nov 2026". New `lib/format-date.ts` (`formatDay`, `formatDateTime`).
- `CheckGatewayButton` takes `mine`, `label`, `variant` for the parent route.

## School app: mark-entry validation; form-teacher remarks (2026-12-02)

- **Mark entry** checks each cell as you type: numbers with up to 2 decimals, no more than the component's max. Bad cells turn red with the reason under them ("Max is 100"), the footer says how many to fix, and Submit stays off until they're fixed. Bad cells no longer count as "ready".
- **Remarks** saves with PATCH. It used to send POST, which the API rejects, so remarks never saved. The page lists only your form class's students (from the new roster endpoint), opens on the current term, loads the saved remark for editing, and shows "N of M remarks written". It explains when you have no form class this term, when the class hasn't been recomputed yet, and when results are published and the remark is locked.

## School app: collections dashboard layout (2026-12-02)

- **Phones:** page titles wrap long names/emails (no sideways scroll on any dashboard); the collections summary shows Invoiced / Collected / Outstanding full width with Rate and Invoices side by side; the by-class table becomes one card per class with a collection bar; the ruled ledger margin appears only from tablet width.
- **All widths:** the by-class table no longer sits in a second bordered box inside its card (`Table bare`); summary cards go five-across only at 2xl, so large naira totals don't clip.

## School app: Check with Paystack; finance log for bursars (2026-12-02)

- **Check with Paystack** on pending and failed online payments in every payment table (admin and bursar). The result message stays on the row ("Paystack confirms the payment. The invoice has been credited."); pending Paystack rows older than a day show "Waiting N days".
- **Finance log** in the bursar menu (`/bursar/finance-log`, shares the admin page); invoice links stay in the bursar section; shows who acted by name; new "Checked with Paystack" entries and filter.
- Payment dates no longer wrap.

## School app: payment receipts; invoice generation by arm (2026-12-02)

- **Generate invoices** sends the chosen arm to the API (it used to bill the whole class) and the result names what was billed ("JSS1 B only" / "JSS1 (all arms)"). API errors are shown in full.
- **Receipts:** payment tables (ledger, invoice detail, student profile) show the receipt number and a **Receipt** download; **Manual payment** now shows a "Payment recorded" panel with the receipt number and **Download receipt** instead of a toast; parents get a receipt button on each paid entry in Fees and on the Paystack result page.

## School app: bulk import, student profile, finance and results screens (2026-12-01)

- **Import students** (`/admin/students/import`, button on Students): template download, enrol-into term (defaults to current), upload → automatic preview with row-level errors, optional "skip rows with errors", confirmation, then a results list and **Download linking codes (CSV)** to share codes with parents. When the file names classes or arms the school hasn't set up, the preview lists them and the admin can tick **Create these classes and arms during the import**; the confirmation repeats what will be created.
- **Student profile** (`/admin/students/[id]`, names on Students and Results link here): class, attendance, latest average, fees outstanding; details with linking code (issue new); guardians and whether they have the app; academic record per term with report-card download; invoices with Open / Record payment; recent payments (with Reverse for admins); enrollment history.
- **Students list**: search by name or admission number; lists now follow every page instead of stopping at 200.
- **Finance for admins**: Invoices, Payments and Finance log in the admin menu (`/admin/finance/…`), sharing the bursar screens; links stay inside each role's section. Admins can **Reverse** a manual receipt (reason required). Ledger filters Reversed; invoices show overpayments. Manual payments send an idempotency key so a double submit records once.
- **Results** (renamed from Publish results): pick class/arm/term (current term and single arms preselected), see students / computed / published, **Recompute**, **Publish**, **Unpublish** (confirmation), ranked student list with status, remarks and **Report card** download, and a show/hide **broadsheet**.
- API client can send `FormData` (file uploads).

## School app: term rollover and promotion (2026-12-01)

- New admin page **Rollover & promotion** (`/admin/rollover`, after Enrollment in the nav). Defaults to the current term → the next one.
- **Term rollover** (same session): every active student continues in the same class and arm.
- **Promotion** (into a new session): each class maps to a destination class or **Graduate**, suggested from class names (JSS1 → JSS2 … last class graduates). Arms carry over by name; unmatched arms are flagged and mapped inline.
- Per-student exceptions: Repeat class, Withdraw, Graduate. Search by name or admission number.
- Options to copy subject teachers, form teachers and assessment schemes, and to make the new term current.
- Live preview (counts, per-student outcome, conflicts) before anything runs; Run stays disabled until conflicts are resolved; confirmation dialog; results page with links to Enrollment, Assignments and Fee structures.

## School app: staff role confirmation and names (2026-12-01)

- **Staff**: changing a role, deactivating or reactivating now opens a confirmation that names the person, shows old → new role and lists what changes (admin = full control incl. the bank account; teacher → bursar loses mark entry, etc.). Extra warning before demoting your own account. The role select no longer applies on change.
- **Staff names**: rows without a name show "No name yet · Add name" (admins can fill in a missing name only). New **Profile** page (`/profile`, linked from the sidebar) where anyone sets their own name; the sidebar and dashboard greeting use it.

## Platform app: change address and delete school (2026-12-01)

- Tenant detail has a **Danger zone** with **Change web address** and **Delete school**. Both dialogs require typing the school's current address and re-entering the operator's password (plus authenticator code when the operator uses 2FA); the API enforces all of it.
- Delete is disabled, with the reason shown, until the school is deactivated, and it is never available for a school with online payment records. The dialog lists what will be deleted.
- Address change keeps the old address working as an alias by default (shown as "Also answers at"); unticking it warns that pending invite links break.
- New **History** section lists operator actions on the school.

## Platform app: school provisioning and detail page (2026-12-01)

- **New school** on Tenants: name, web address (suggested from the name, under the API's `root_domain`) and the first admin's email. The API creates the schema and domain and emails the admin an invite; the operator never sets a school password.
- **Tenant detail page** (`/tenants/[id]`): member and student counts, details, bank account, all-time revenue, school admins with pending invites, **Invite an admin**, **Edit name**, and **Deactivate / Reactivate** with a confirmation that explains the lock-out.
- Public pages no longer call token refresh on load. Both apps only try a refresh when the browser has signed in before (`*_session_hint` in localStorage) and never on sign-in, sign-up or 2FA pages.

## Platform app: approvals, password flows, mobile layout (2026-12-01)

- New **Bank accounts** page (`/bank-accounts`): pending / approved / all, with approve and reject dialogs that put the school name next to the bank-registered name. The nav shows a count of accounts awaiting approval.
- Connected the remaining platform APIs: revenue date range (`from` / `to`), forgot / reset password, and change password (new `/account` page). Login links to "Forgot password?" and shows a notice after a reset or change.
- Mobile layout: the header keeps identity and Log out on one row with a sideways-scrolling nav below; Revenue, Tenants, Webhooks and Bank accounts show cards instead of tables under the `md` breakpoint.
- Webhook outcome labels for `unknown_reference` and `rejected`.

## Security fixes and deployment (2026-12-01)

- Parent signup is two steps: the signup page emails a link, and the new `/parents/signup/confirm` page sets the password. Invite accept asks existing accounts for their current password.
- Payment-account panel takes an authenticator code, shows "Awaiting approval" until the platform approves, and is read-only for bursars.
- Dockerfiles for both apps (`apps/*/Dockerfile`, build context `EMS-frontend/`), Next.js `standalone` output when `NEXT_OUTPUT=standalone`, `.dockerignore`, and `.env.production.example` for the build args.
- `start:platform` no longer binds to `platform.localhost`; it listens on all interfaces at `$PORT` (default 3001).
- Fixed the two type errors (teacher broadsheet, marks) that made `npm run build:tenant` fail.

## Current state

| Area | State |
|---|---|
| Shell | Next.js App Router, Tailwind v4, Paper Brutalism. Shared UI includes Button, Card, Badge, Input, Label, KpiCard, EmptyState, ConfirmDeleteModal |
| Auth | Live login, 2FA verify/enroll, invite accept, parent signup, linking-code redeem, `GET /api/auth/me/` for display name + school name. Mocks remain behind `NEXT_PUBLIC_USE_MOCKS` |
| Academics | Admin screens call `lib/api/academics` with list/create/**update/delete** for sessions, terms, class levels, arms, subjects, students, enrollments. Guardians and guardian-links on the students page. Linking-code copy + reissue |
| Memberships | `lib/api/memberships.ts`. `/admin/staff` lists members, role/active PATCH, soft deactivate, pending invites + revoke |
| Assessment | Teacher mark grid, components (assignment picker), broadsheet, remarks, admin publish, **admin assessment scheme** (`/admin/components`: set-scheme / clone-scheme / edit / delete). Parent results and PDF download call the API. The PDF request sends `Accept: */*` because `application/pdf` is a 406 |
| Attendance | Teacher register is a status grid. Admin overview and parent attendance call `lib/api/attendance` |
| Finance | Fee structures L/C/U/D, invoice list + **detail with nested payments**, generate, payment account, **payment ledger**, manual payment (invoice picker), parent invoices/pay with nested payments |
| Communications | `lib/api/communications.ts`. `/admin/notifications` lists/filters delivery logs and resends failed rows (school admin only) |
| Platform | Login with 2FA challenge routing, revenue, tenants list, webhooks list. Client still omits `X-Tenant-Slug`. `/me` populates the operator name in the shell |

## Gap closure (2026-11-06 evening)

Tenant and platform UI for the API endpoints added the same evening. Verified on `testacademy.localhost:3000` / `platform.localhost:3001` where noted in the agent walks.

### Staff and memberships

- **`/admin/staff`** uses `GET /api/memberships/members/` (real directory) and `GET/DELETE /api/memberships/invites/`. Role select, deactivate/reactivate, invite create, pending-invite revoke. In-memory “recent invites” and the “no staff-list API” copy are gone.
- New client: `apps/tenant/src/lib/api/memberships.ts`.

### Students / guardians / linking codes

- Students page: **Guardians** panel (edit contact, add & link, link existing, set primary, unlink), **Reissue** linking code via `POST …/students/{id}/regenerate-linking-code/`, plus student **edit** modal and confirmed **delete** (409 if billed).
- `academicsApi` extended for guardians, guardian-links, regenerate, student update/remove.

### Finance ledger

- **`/bursar/invoices/[id]`** — invoice detail with line items + nested payments. List rows link to View.
- **`/bursar/payments`** is a real ledger (`GET /api/finance/payments/` with status/term filters), not a second collections dashboard. Collections stay on `/bursar`.
- Parent fees show nested payment rows when present.
- `financeApi`: `getInvoice`, `listPayments`, `getPayment`, fee-structure update/remove.

### Auth shell (`/me`)

- Tenant `authApi.me()`; auth provider hydrates after login/refresh; `use-app-session` live mode uses real `displayName` and `schoolName` (no more hardcoded `"School"` / `"Bursar · Bursar"`).
- Platform shell uses the same endpoint (no tenant header) for the operator name.
- Login / 2FA success may carry nested `me`; refetch remains source of truth.

### Academics and fee U/D

- **`/admin/academics`**: inline edit; sessions/terms activate/deactivate via PATCH `is_active`; confirmed delete (409 via protected destroy).
- **`/admin/enrollment`**: status select (`active` / `withdrawn` / `graduated`) + confirmed delete.
- **Fee structures** panel: edit modal + confirmed delete (409 if on invoices).
- Shared `ConfirmDeleteModal`.

### Assessment scheme

- **`/admin/components`** (nav: Assessment scheme): pick class/subject/term (or from assignment), view weights, **Save scheme** (`set-scheme`), **Clone** onto another subject/term, PATCH/DELETE single components with the 100% weight rule surfaced in errors.
- Teacher `/teacher/components` picks among assignments instead of only the first.

### Notifications

- **`/admin/notifications`** (admin nav only): filters for status / channel / trigger / date range; Resend on failed rows only. Bursar excluded (API is school-admin only).

### Platform 2FA

- Login handles `requires_2fa` + `pre_auth_token` → `/2fa/verify` or `/2fa/setup` (`/2fa/enroll` aliases setup). Password-only success unchanged.
- Live API may still return tokens immediately for platform operators until `REQUIRE_ADMIN_2FA` / role gating includes `platform_admin`. Pages match the tenant contract.

## Wired routes

School app, live API unless noted:

- Auth: `/login`, `/2fa/verify`, `/2fa/setup`, `/2fa/enroll`, `/accept-invite`, `/parents/signup`, `/link-student`
- Admin: `/admin`, `/admin/academics`, `/admin/students`, `/admin/enrollment`, `/admin/assignments` (list only; create still deferred), `/admin/components` (scheme), `/admin/results` (publish), `/admin/notifications`, `/admin/attendance`, `/admin/fees`, `/admin/staff` (directory + invites)
- Teacher: `/teacher`, `/teacher/marks`, `/teacher/components` (assignment picker; scheme is admin-written), `/teacher/broadsheet`, `/teacher/attendance`, `/teacher/remarks`
- Bursar: `/bursar`, `/bursar/fee-structures`, `/bursar/invoices`, `/bursar/invoices/[id]`, `/bursar/invoices/generate`, `/bursar/payment-account`, `/bursar/payments` (ledger), `/bursar/payments/manual`
- Parent: `/parent`, `/parent/students`, `/parent/results`, `/parent/attendance`, `/parent/fees`, `/parent/fees/pay`, `/parent/fees/result`

Platform app:

- `/login`, `/2fa/verify`, `/2fa/setup`, `/2fa/enroll`, revenue home, `/tenants`, `/webhooks`
- Tenants lists schools. Webhooks lists deliveries. Neither page creates a school or replays a webhook

## Needs doing

- **Assignment create UI.** `/admin/assignments` lists class-subject and class-teacher rows. Create is still deferred. Staff picker API is ready: `GET /api/memberships/members/?role=teacher&is_active=true` → use `user` UUID as `teacher`.
- **Staff top bar term label.** Confirm it follows the active session/term from the API (earlier it could show a mock label when mocks were off).
- **Parent results empty state.** Before publish, say the term is not published yet instead of dumping the JSON body. PDF download should expect 404 until then.
- **Platform 2FA live challenge.** Frontend is ready; enable when backend gates `platform_admin` (or turn on `REQUIRE_ADMIN_2FA` for that role).

## Needs confirming

- [x] School login on `testacademy.localhost:3000` for admin, teacher, bursar, and parent (2026-11-06 walk). Admin and bursar completed TOTP. This browser did not hit the public `refresh_token` / `no_membership` bug.
- [ ] A leftover platform `refresh_token` cookie on `localhost:8000` still makes a later login return `no_membership`. Clear the cookie for `localhost:8000` before switching between school and platform. The middleware is not fixed.
- [ ] Local refresh: `*.localhost:3000` → `localhost:8000` is cross-site. Refresh only works when the API sets `LOCAL_CROSS_SITE_COOKIES` (SameSite=None). Confirm whether the cookie is actually sent.
- [x] Clicked on `testacademy` (day walk): linking code on the students page, teacher mark grid, attendance register, `/admin/results` publish, parent results, report-card PDF, invoice list, manual cash via the invoice picker, parent balance ₦0.00.
- [x] Platform tenants and webhooks on `platform.localhost:3001` with no `X-Tenant-Slug`.
- [x] Evening gap-closure walks: staff directory/invites, guardians + reissue, payment ledger/invoice detail, `/me` school name, academics/enrollment/fee U/D, assessment set-scheme/clone, notifications list/resend, platform login password-only + 2FA page shells.
- [ ] `NEXT_PUBLIC_USE_MOCKS` stays off for any check that should hit Django.

## Not in this frontend

- WhatsApp or email sending (API and Celery). The walk’s invoice and payment emails were printed by the API worker.
- Paystack webhook handling (Django `POST /api/webhooks/paystack/` only). The platform page lists logs; it does not accept deliveries.
- Creating schools. `GET /api/platform/tenants/` is read-only. Schools still come from `create_test_tenant`.
- Assignment create forms (list-only until the create UI lands).
- Broadcast / compose notifications (delivery log + resend only).
