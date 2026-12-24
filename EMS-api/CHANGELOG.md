# EMS-api changelog

Status snapshot as of **2026-11-11** (school-wide fees, combined Paystack checkout, generate-all-classes, pytest on SQLite). Earlier the same file recorded **2026-11-06** evening: memberships directory, guardians/linking codes, payment ledger, `/auth/me`, protected destroys, assessment scheme list filters. This is the current state of the Django API, not a release history. Phases 0–5 are implemented in code. Several exit checks are still manual or live-only.

Playbooks: `EMS-Phase0-Init-Playbook.md` through `EMS-Phase5-Init-Playbook.md`, and `EMS-Onboarding-Playbook.md`. Bruno collection: `bruno/` (Phases 0–5, Onboarding, Health).

## Portal button in WhatsApp messages (2026-12-24)

- The invoice, payment, result, fee reminder and announcement templates have a URL button instead of a link in the text. The template text changed, so submit this version to Meta (`communications/whatsapp_templates.py`).
- The button is `https://kowe.app/go/{slug}.{page}`: Meta fixes the domain at approval, and the kowe.app Worker redirects to the school. A fee reminder opens its own invoice.
- The parent invite is now `kowe_parent_invite_v2`, a new template replacing the rejected `kowe_parent_invite`. It keeps its link in the text, because it carries linking codes. The codes themselves and their expiry are no longer in the text: Meta rejected that version as an authentication template. Emails and printed slips still show them.

## Deletions (2026-12-24)

- **Nightly clean-up:** `platform_admin.tasks.run_retention` (beat, 02:30) deletes what has passed its period in the privacy policy. `python manage.py run_retention --dry-run` counts without deleting. The periods and steps are in `platform_admin/retention.py`; a failing step is logged and the rest still run.
- **Parent accounts:** `POST /api/auth/delete-account/` (password, plus the authenticator code where one is set up). Staff and platform operators are refused. Accounts in no school are erased after six months. The row is blanked, not removed (`accounts/erasure.py`).
- **Staff:** only a school admin deletes them, with `POST /api/memberships/members/{id}/delete-account/` after deactivating them. Their account goes too unless another school uses it. The nightly job leaves deactivated staff alone.
- **Students:** `DELETE /api/academics/students/{id}/` now works with invoices. It returns 200 with `payment_records_kept`. `Student.objects` hides removed students; finance uses `Student.all_students`. Their admission number can be used again.
- **School records:** `POST /api/academics/records-deletion/` deletes attendance, remarks or parent contacts. It only counts unless `dry_run` is false.
- **Schools:** `POST`/`DELETE /api/platform/tenants/{id}/scheduled-deletion/` sets or cancels a date up to 90 days away. A school with online payments can now be deleted: `PlatformTransactionLog` keeps the row with the school's name. Stored files are deleted too.
- **Invoices and payments** go six years after their last activity, unpaid ones included.

## No charge on online payments (2026-12-24)

- `PLATFORM_COMMISSION_PCT` is now `0.00` by default and in the env examples, until the business model is decided. An environment that sets it must be changed too. Schools already connected keep the percentage on their Paystack subaccount.
- With no commission, Paystack's own fee is no longer recorded as Kowe's commission.

## Current state

Schema-per-tenant (`django-tenants`). One API host. The school schema comes from the JWT `tenant_schema` claim, then `X-Tenant-Slug`. `Host` does not select a tenant (Option B / Phase 0.1).

Local settings: `config.settings.local`. Postgres for this machine is the `ems-api_db_1` container on host port **5433**. Redis is already on **6379**. Unit tests do not use that database. From `EMS-api`, `python -m pytest` loads `config.settings.test` and a temporary SQLite file (`config.db.sqlite_tenant`). **296 passed**, 4 subtests, on 2026-11-11. `manage.py test` against Postgres still cannot `CREATE DATABASE` (`dev_user` lacks `CREATEDB`).

Local schools present: `testacademy`, `testacademy2`. `testacademy` has an active admin (`admin@testacademy.local`) plus teacher, bursar, and parent accounts from the browser walks.

| Phase | Scope | Code |
|---|---|---|
| 0 | Tenants, shared `User`, JWT cookie auth, Docker Compose, CORS, auth throttle, PostHog error tracking (Sentry until 2026-12-10) | Built |
| 0.1 | `HeaderTenantMiddleware` | Built |
| 1 | RBAC, staff invites, admin/bursar TOTP, parent signup, linking codes, academic structure | Built |
| 2 | Weighted components, idempotent scores, recompute/ranking, broadsheet, WeasyPrint report cards | Built |
| 3 | Class-teacher attendance, term summary, attendance on the report card | Built |
| 4 | Bank resolve before subaccount, fees, invoices, Paystack initialize/verify, signed webhook, manual cash, platform revenue | Built |
| 5 | Notifications: Celery, email, WhatsApp, publish gate, invoice/payment signals, admin delivery API, Bruno | Built in code. Live checks below are open |

`communications` is no longer an empty app.


## Analytics consent (2026-12-24)

- `PUT /api/auth/analytics-consent/` `{granted, notice_version}`: your own answer. `/api/auth/me/` returns `analytics_consent` (null until asked).
- `accounts.AnalyticsConsentRecord` keeps every answer, read only in the Django admin. Migration `accounts.0003_analytics_consent`.
- PostHog events and errors carry a user id only for people who accepted, and never an IP address.

## Class overview (2026-12-23)

Admin only, read only. `?term=` defaults to the current term.

- `GET /api/academics/class-levels/overview/?term=`: every class with students, attendance rate, average, and what still needs a teacher.
- `GET /api/academics/class-levels/{id}/overview/?term=&arm=`: one class, with a row per arm and per subject. `arm` narrows every figure.
- `GET /api/academics/class-levels/{id}/students/?term=&arm=&search=&page=`: its students, paged.
- Averages come from the last recompute. A student with no marks is left out, not counted as 0. Attendance is present + late over days marked, without closed days. Withdrawn students are left out.

## Bank account changes no longer stop online payment (2026-12-14)

A school's current settlement account keeps taking payments until its replacement is approved. Before, releasing it for a change deleted it and turned online payment off.

- The steps are the same: the school requests a change, the platform team confirms and releases, the school submits new details, the platform team approves. **Release** now sets `change_released_at` and leaves the account active. **Approve** removes the old account and activates the new one in one transaction.
- A school can have one active and one pending account (migration `finance/0015`). `GET /api/finance/payment-account/` returns the active one as `account` and the pending one as `replacement`. Platform rows gain `change_released_at` and `replaces`.
- **Reject** removes only the replacement; the school can submit again. **Withdraw** also drops a replacement awaiting approval.
- A checkout started before the swap can still settle to the old account. Its webhook routing is kept.

## Sign-in limits that fit a school (2026-12-14)

Staging tests: a staff room on one connection got 5 sign-in requests a minute between them, and a 2FA sign-in uses two.

- Per IP: login and the other auth endpoints 5 → **60/min**, token refresh 30 → **300/min**. **Change `AUTH_THROTTLE_RATE` and `AUTH_REFRESH_THROTTLE_RATE` wherever they are set in the environment; they override these defaults.**
- New per-address limit on reset and signup emails (`AUTH_EMAIL_THROTTLE_RATE`, 5/hour), from any IP.
- Password change, authenticator setup and platform confirmations are limited per user (`AUTH_USER_THROTTLE_RATE`, 5/min), not per IP.
- Wrong passwords when accepting a staff invite count toward the account lockout.

## Faster marks and results (2026-12-14)

Staging load tests: recomputing one class of 50 took 19 s inside the web request, and two at once left no free API worker.

- **Recompute results** loads and saves the whole class in a fixed number of queries, whatever its size. Each subject was also being recomputed once per component; that is fixed, and `subjects` and `term_results_upserted` in the response now count each subject once.
- **Saving marks** (`scores/bulk-upsert/`) does the same. Rules, messages and audit rows are unchanged, and bad entries still fail alone. The good entries are now saved in one transaction.

## Fixes from staging E2E tests (2026-12-14)

- **Stored PDFs no longer delete each other.** The PDF task and the receipt email both stored a new receipt as `v1.pdf`; the one that lost the race deleted the shared file, leaving a record with no PDF. Every stored report card, receipt and transcript now has its own file name.
- **A missing stored PDF is written back on the next download.** Before, an identical re-render was assumed to be stored already, so the file stayed missing and every download logged `FileNotFoundError` and rendered again.
- **Search matches full names.** Every `?search=` on students, enrollments, invoices, fees owed, the student export, staff and invites now needs each word to match some field, so "Ada Okafor" and "Okafor, Ada" both work. Shared helper: `config/search.py`.
- A failed login says "Incorrect email or password." The `no_active_account` code is unchanged.

## Security fixes from staging QA (2026-12-14)

- Upgraded for published CVEs: Django 5.2.20, DRF 3.18.2, WeasyPrint 70.0, Pillow 13.0.0.
- Every PDF renders through `documents.pdf.render_pdf`, which loads only `data:` URIs (no `file://` or `http(s)://`).
- Logo and signature uploads over 25 megapixels return 400 before decoding; a tiny file declaring a huge picture used to return 500.
- The timetable tests pin today's date, because one failed once the fixture term ended (2026-12-11).

## PostHog replaces Sentry (2026-12-10)

Plan and decisions: `EMS-PostHog-Playbook.md`. Event list: `EMS-frontend/docs/analytics.md`.

- **Sentry is gone.** `sentry-sdk` is removed; `posthog==8.15.6` replaces it. Everything lives in `config/analytics.py` and is off unless `POSTHOG_PROJECT_TOKEN` is set (new settings `POSTHOG_PROJECT_TOKEN`, `POSTHOG_HOST`, `KOWE_ENVIRONMENT`; release = `KOWE_RELEASE` from the image's `GIT_SHA`). Local dev, tests and CI send nothing.
- **Errors:** `PosthogContextMiddleware` after tenant resolution, DRF's handled 5xx via `posthog.integrations.drf.exception_handler`, `logger.exception(...)` records via `PostHogErrorHandler` on the root logger, and final Celery failures via `PosthogCeleryIntegration` (lifecycle events off) in every process. Each carries the user, the `school` group and `schema_name`, and links to the browser's replay through the `X-PostHog-*` tracing headers (now allowed by CORS; analytics context only, never auth).
- **Business events** (12), sent after commit with the acting user's id and role, no child data: `school_provisioned`, `staff_invite_accepted`, `parent_signed_up`, `students_linked`, `invoices_generated`, `payment_succeeded`, `payment_reversed`, `results_published`, `attendance_marked`, `transcript_issued`, `report_card_generated`, `parent_invites_sent`. `publish_class_term_results` gained an `actor` argument.
- **Docs:** `DEPLOYMENT.md` has a PostHog section (variables per app, how to turn it off); `.env.example` and `.env.production.example` list the variables.
- Tests: `config/test_analytics.py`, `config/test_error_tracking.py` and `test_analytics_events.py` in finance, memberships, assessment, attendance, platform_admin and communications, with the shared `config/analytics_testing.AnalyticsCaptureMixin`. Full suite: 805 passed.

## Parent-link status on students (2026-12-09)

- `GET /api/academics/students/` rows (and student detail) carry `parent_status`: `linked` (a guardian with a parent account), `pending` (a guardian on file, no parent account yet), or `none` (no guardian). The list filters on it with `?parent=linked|pending|none`; other values are ignored. It is one annotated query (`academics/parent_status.py`). Tests: `academics/test_parent_status.py` (4).
## Signing up signs you in (2026-12-08)

- **`POST /api/memberships/invites/accept/`** returns `session`, the same body `POST /api/auth/login/` would, and sets the refresh cookie. Teacher: access token. Admin/bursar: `requires_2fa` + `pre_auth_token` (+ `enrollment_required`), no tokens until 2FA. The accept already checks a password for new and existing accounts.
- **`POST /api/memberships/parents/signup/confirm/`** returns `session` only when it created the account (the parent just chose a password). An existing account attached from the emailed link gets `session: null` and signs in with its password, so a signup link never works as a password-free login.
- New `accounts/session.py` (`signup_session`, `attach_refresh_cookie`). Tests: `memberships/test_signup_session.py`.

## Account lookup in Paystack test mode (2026-12-08)

- **Daily cap is no longer "account not found".** A test key resolves only 3 real bank accounts a day. Paystack's 429 used to show as "We couldn't find this account". `/payment-account/lookup/` now returns 503 with a message that names the cap (test key) or asks the admin to wait (live key).
- **Paystack Test Bank (code `001`) is in the bank list whenever the key is `sk_test_`.** It resolves any 10-digit number to `TEST ACCOUNT <number>` with no cap, so local setups can always finish the form. It is never listed with a live key or in stub mode.
- **A GET to Paystack that can't connect (for example a DNS drop) is tried once more.** Writes are never retried.

## Bank picker and account-name lookup (2026-12-08)

- **`GET /api/finance/banks/`** (school admin): banks a school can settle to, `[{code, name}]` sorted by name. Paystack's Nigerian list (`GET /bank`, cursor pages), active and not deleted, one row per code, cached for 24 hours in the default cache (a failure isn't cached). Stub mode returns a short fixed list.
- **`POST /api/finance/payment-account/lookup/`** (school admin) `{bank_code, account_number}`: the name the bank holds, from Paystack `/bank/resolve`. Saves nothing. Account numbers must be 10 digits. 400 on `account_number` when the bank can't find it, 502 when Paystack fails, 409 once the school already has an account. New throttle scope `bank_resolve` (`BANK_RESOLVE_THROTTLE_RATE`, default `30/hour` per user).
- Saving an account uses the cached bank name when Paystack's subaccount reply has none, instead of the bare code.
- Tests: `finance/test_bank_picker.py`.

## List pagination and filters (2026-12-08)

Playbook: `EMS-Pagination-Playbook.md` (Prompts 1 and 9). Every list endpoint a screen pages through returns `{count, next, previous, results}`.

- **Enrollments** (`/api/academics/enrollments/`): new list filters `term`, `class_level`, `arm` (uuids), `status` (`active|withdrawn|graduated`), `search` (student first/last name or admission number). A malformed value is a 400. Ordered by student last name, first name.
- **Staff** (`/api/memberships/members/`, `/invites/`): new `search` (name or email; invites also match the stored name).
- **Staff invoices** (`/api/finance/invoices/`, and its CSV export): new `student` (uuid, 400 if malformed) and `search` (student name or admission number).
- **Announcements** (`GET /api/communications/announcements/`): paginated, newest first. The 100-row cap is gone.
- **Transcripts** (`/api/assessment/transcripts/requests/`, `/issued/`): paginated for every role (were bare arrays capped at 200). Row scoping unchanged. Issued `student` must be a uuid.
- **Platform**: `/api/platform/tenants/` pages with `search` (name, schema or domain) and keeps `root_domain` in the body; `/api/platform/webhooks/` pages through every row (`WEBHOOK_LIST_LIMIT` removed); `/api/platform/payment-accounts/` pages and gains `change_requested=true|false`.
- **`seed_list_volume --schema <schema> [--tag lv]`** (dev only, refuses when `DEBUG` is False): ~260 staff + invites, ~1,200 students enrolled in 3 terms, invoices and payments, ~600 notification logs, ~260 finance audit rows, ~120 announcements, ~60 transcript requests. A second run with the same tag adds nothing.
- Bruno: `bruno/Pagination/` (one `page_size=2` request per changed endpoint; platform ones use `platformAccessToken`).
- Tests: `finance/test_list_pagination.py`, `academics/test_seed_list_volume.py`, platform list tests. **710 passed** on 2026-12-08.

## Paystack returns parents to their school (2026-12-08)

- `POST /api/finance/payments/initialize/` (single invoice and combined checkout) now sends Paystack a per-transaction `callback_url`: `https://{slug}.<domain>/parent/fees/result` for the paying school, from `TENANT_FRONTEND_ORIGIN_TEMPLATE` (`finance.services.payment_return_url`). The same URL goes in `metadata.cancel_action`, so cancelling on the checkout page also returns the parent. Before, no callback was sent and parents stayed on Paystack's page.
- Built only from the current school, never from request headers. On the public schema no callback is sent.
- Paystack dashboard: leave the Callback URL empty; set only the Webhook URL.
- Tests in `finance/tests.py`: exact payload, combined checkout, slug-driven URL, a spoofed `Origin` is ignored, no URL on the public schema.

## Deployment: stored documents on R2, health checks, Dokploy pipeline (2026-12-05 to 2026-12-06)

Playbook: `EMS-Deployment-Playbook.md` (Prompts 1–11); spec: `../DEPLOYMENT_CHANGES.md`; runbook: `DEPLOYMENT.md`. Bruno: `bruno/Health/`, `Assessment/29`, `Communications/15`.

- **Storage.** `django-storages[s3]` + `boto3`. `STORAGE_BACKEND=filesystem|r2`; with `r2`, production requires the four `R2_*` values and fails at startup naming any that are missing. School logo and signature are stored by key (`SchoolProfile.logo_key` / `signature_key`, migration `academics.0018`) and cached as data URIs for PDFs.
- **`documents` app** (tenant). `StoredDocument` (kind `report_card` / `receipt` / `transcript`, versioned, one current per object, sha256). Keys are always prefixed with the school schema (`documents.storage.tenant_key`). Celery tasks on the new `pdf` queue: `generate_report_cards`, `store_receipt`, `store_transcript`, `delete_objects`. Queues are `default` and `pdf`; every worker must pass `-Q`.
- **Report cards** are stored when results are published, and served from storage (rendered and stored on a miss). Remark edits and printed school-profile changes after publishing regenerate them; unpublishing discards the stored copy. `POST /api/assessment/report-cards/regenerate/` (admin, 5/hour) rebuilds a published class. The printed date is `published_at`, so identical data gives identical bytes. New activity `report_cards_regenerated` (migration `academics.0019`).
- **Receipts** are stored when issued and again on reversal (`Payment.receipt_issued_at`, migration `finance.0014`); downloads and the payment email attach the stored file. **Transcripts** are stored at issue; a revoked one is rendered live and never stored.
- **Health.** `GET /api/health/` (liveness, no tenant lookup or DB query, returns the image release) and `GET /api/health/ready/` (database, cache, storage; 503 if any fails). Both skip the HTTPS redirect.
- **Production settings.** Persistent DB connections (`DB_CONN_MAX_AGE`, health-checked), `SENTRY_ENVIRONMENT` and Sentry `release`, `NUM_PROXIES=2` documented for Cloudflare → Traefik. More reserved slugs: `staging`, `ops`, `dokploy`, `cdn`, `files`, `assets`, `traefik`, `www2`.
- **Image.** Port 8000, non-root user (uid 10001, `/app` read-only to it), static files collected at build time, `HEALTHCHECK` via `scripts/healthcheck.sh`, `--build-arg GIT_SHA` → `KOWE_RELEASE`. `start.sh` roles `web`, `worker` (`CELERY_QUEUES`, `CELERY_BEAT`, `CELERY_MAX_TASKS_PER_CHILD`) and `migrate`. `.env.production.example` rewritten for Dokploy.
- **CI/CD** (repo root `.github/workflows/`): `ci.yml` (API tests, frontend lint and builds on every PR to `staging`/`main`) and `deploy.yml` (build to GHCR, Dokploy deploy in order api → workers → frontends with a release-aware readiness wait, smoke test, marketing on `main`). Replaces CapRover.
- **Tests.** `config/settings/test.py` no longer depends on a developer `.env` (placeholder secrets, pinned frontend origin). Flaky `test_time_period_filter` fixed (it used the UTC date; periods are Lagos days). Suite: **684 passed**.
- Open: the infrastructure runbook (playbook Part B), the first green CI run on GitHub, and checking the Dokploy deploy endpoint against the installed version.

## School onboarding: setup checklist, parent invites, class preset (2026-12-04)

Playbook: `EMS-Onboarding-Playbook.md` (Prompts 1–9). Bruno: `bruno/Onboarding/`, `scripts/run-onboarding.sh`.

- **Setup checklist.** `SchoolProfile` gains `setup_completed_at`, `setup_completed_by`, `setup_skipped` (migration `academics.0016`). `academics/setup.py`: `GET /api/academics/setup/` works out six steps from real data (profile, school year, students, staff, fees, parents; `done` / `in_progress` / `not_started` / `waiting` / `skipped`; steps 3–6 locked until a term is active). `POST setup/skip/` (profile, fees and parents only; `skipped: false` undoes), `setup/finish/` (400 until every step is done or skipped), `setup/reopen/`.
- **Guardian email.** `Guardian.email` (migration `academics.0017`), the `guardian_email` student-import column (aliases `parent_email`, `email`, …) and the contact forms. Redeeming a linking code now **adopts** the school-held contact (`user=None`): it becomes the parent's guardian, or merges into the parent's existing guardian (links moved, blank phone/email filled). A contact shared with siblings only passes on the redeemed child.
- **Parent invites.** `ParentInvite` (migration `communications.0005`; one row per student × channel × send, grouped by `batch`). `communications/parent_invites.py` groups one message per parent (E.164 phone for WhatsApp, lower-case email), skips linked students, regenerates expired codes and extends codes with under 14 days left. Celery task `send_parent_invite`; WhatsApp template `kowe_parent_invite` (needs Meta approval) and email templates. API under `/api/communications/parent-invites/`: `summary/`, `preview/`, `send/` (24-hour guard unless `resend`), list, `<batch>/resend/` (failed only), `slips.pdf` (8 per A4 page with a QR code; records printed invites). `prepare_codes` runs in its own transaction (the slips view raised `TransactionManagementError`).
- **Signup with codes.** `POST /api/memberships/parents/signup/` takes optional `codes` (max 10; dashes and case ignored), carried in the signed token; confirm redeems them and returns `linked` / `not_linked` (a bad code doesn't stop the signup). An existing member gets a login link with `?codes=`. The redeem endpoint accepts `ABCD-EFGH` and returns `student_name`.
- **Class preset.** `POST /api/academics/class-levels/preset/` `{groups, arms}` adds the missing Nursery 1–2 / Primary 1–6 / JSS1–3 / SS1–3 levels and A (or A and B) arms in one transaction; names match ignoring case and spaces. 201 when something was added, 200 when nothing was.
- Tests: `academics/test_setup.py` (10), `test_guardian_adopt.py` (6), `test_class_preset.py` (5), `communications/test_parent_invites.py` (10), `test_parent_invite_api.py` (10), `memberships/test_parent_signup_codes.py` (8). Suite: **603 passed**.
- Open: submit `kowe_parent_invite` in WhatsApp Manager; restart Celery workers so they register `send_parent_invite`.

## Missing marks, parent payment check, attendance rate (2026-12-02)

- **Unmarked subjects leave the average.** `TermResult.is_assessed` (migration `assessment.0005`, backfills existing rows) is false when the student has no score in any component of the subject. Recompute averages assessed subjects only (a never-marked English used to count as 0 and halve the average). A partly marked subject still counts missing scores as 0. `is_assessed` is in `TermResultSerializer` (student results) and the report card prints "Not assessed (no marks entered; not in the average)".
- **Publish gate.** `GET /api/assessment/results/class/` adds `missing_marks` (`missing_scores`, `students_affected`, per-subject `missing_scores`/`students_missing`/`unmarked`, `message`) and `rows[].missing_marks`. `POST /api/assessment/results/publish/` with scores missing returns **400** `code: missing_marks` plus the breakdown unless `allow_missing_marks: true`. Services: `class_missing_marks`, `missing_marks_message`, `MissingMarksError`.
- **Attendance rate** is now attended (present + late) ÷ days the register was taken (`days_marked`), not present ÷ `Term.total_school_days`: mid-term, or when registers were skipped, unmarked days counted as absences (one present day of ten showed 10%). New `days_attended` in the summary; the report card shows "Days recorded N of M school days" and explains the %.
- **`POST /api/finance/my-payments/{id}/check/`** (parent, own children only, `gateway_check` throttle): the staff "Check with Paystack" for a parent's unconfirmed attempt, so they can see it credited instead of paying twice. Other families' payments 404; logged with the parent as actor.
- Tests: `assessment/test_missing_marks.py` (4), parent check (3, staff/parent share `_GatewayCheckBase`), attendance % test updated. Suite: **416 passed**.

## Report-card remarks belong to the form teacher (2026-12-02)

- `PATCH /api/assessment/results/remarks/`: a teacher may write `teacher_remark` only as the **form teacher** (`ClassTeacherAssignment`) of the student's class/arm/term. A subject teacher who merely teaches the class used to be able to overwrite it; now gets **403** "Only the form teacher of JSS1 A can write the class teacher's remark…". Admins unchanged (both remarks, any student).
- New `GET /api/assessment/results/remarks/?term=<uuid>`: the students whose remark the caller may write (teacher: their form classes; admin: the whole term) with `class_name`, the saved `teacher_remark`/`admin_remark`, `has_summary`, `is_published`, `can_edit`. Form teachers no longer need a subject assignment in the class to see its students.
- Tests: `assessment/test_remark_ownership.py` (8). Suite: **409 passed**.

## Check with Paystack; finance log for bursars (2026-12-02)

- `POST /api/finance/payments/{id}/check-gateway/` (admin, bursar): re-verifies an online payment that is pending (or failed) through the same `verify_and_apply_payment` as the redirect and webhook, so a paid checkout is credited once and gets a receipt. If Paystack still says `abandoned` and the checkout is over 24 h old (`ABANDONED_AFTER`), it is marked failed (with its combined-checkout siblings) so it stops showing as pending; a late success is still credited. Mismatches are marked failed, never credited. Returns `{outcome: paid|failed|abandoned|pending|mismatch|already_paid, gateway_status, message, payment}`. Manual/reversed payments: 400. Throttle scope `gateway_check` (20/min).
- Every check writes a `gateway_checked` finance log entry (before/after status, outcome, Paystack status). Migration `finance.0008` (choices only).
- Finance log rows include `actor_name`.
- Tests: `finance/test_gateway_check.py` (6); 401 passing.

## Payment receipts; invoice generation by arm (2026-12-02)

- **Fix:** `POST /api/finance/invoices/generate/` now accepts `arm`. Before, the arm picked on the Generate page was ignored and the whole class was billed. The arm must belong to `class_level` and needs a class (400 otherwise).
- **Receipts:** every successful payment gets `receipt_number` (`RCT-<year>-<00001>`, sequential per school and year, locked counter `ReceiptSequence`). It is assigned in `Payment.save()` on the move to success, so manual receipts, Paystack verify and the webhook are all covered; reversed payments keep their number. Migration `finance.0007` adds the field and numbers existing successful/reversed payments in paid order.
- `GET /api/finance/payments/{id}/receipt/` (admin, bursar) and `GET /api/finance/my-payments/{id}/receipt/` (parent, own children only; 404 otherwise): A5 PDF with school, receipt number, student/class/term, amount in figures and words, method, teller/slip number, who received it, invoice lines, and paid-to-date and balance **as at that payment**. Reversed payments render stamped REVERSED with the reason. Pending/failed: 404. Throttle scope `receipt` (`RECEIPT_THROTTLE_RATE`, 60/min).
- `receipt_number` added to staff and parent payment serializers, the manual-payment response, and `receipts[]` to the Paystack verify response.
- Tests: `finance/test_receipts.py` (5), arm generation (2), verify receipt (1); 395 passing.

## Bulk import, student profile, class results status (2026-12-01)

- `POST /api/academics/students/import/` (multipart, school admin): CSV with forgiving headers ("Admission No", "DOB", "Sex", …), day-first dates, M/F. Preview (`dry_run`, default) reports per-row errors: missing fields, duplicates in the file or school, bad dates/gender/relationship, unknown class/arm. Import is all-or-nothing, or `skip_invalid=true` imports only the valid rows. Creates students with linking codes, optional guardian contact, and enrollment into `term` for rows with a class. Up to 2,000 rows / 2 MB. `GET` on the same URL returns the template.
- `GET /api/academics/students/{id}/profile/`: details and guardians, current class, enrollment history, per-term results summary and attendance, invoices with paid/outstanding/overpaid, and recent payments.
- `GET /api/assessment/results/class/?class_level=&arm=&term=` (admin): per-student summary, average, position, published flag and remarks, for the Results page.
- Import: `create_missing=true` (admin opt-in) creates classes/arms the file names that the school hasn't set up, once each and only those used by imported rows, in the same transaction. The preview always lists them under `missing`; the result lists `created_classes` / `created_arms`. A new class still needs an arm in the file. Relationships other than mother/father (aunt, uncle, …) are now saved as guardian with a warning instead of failing the row.
- Tests: `academics/test_import_profile.py` (9); 387 passing.

## Term rollover and promotion (2026-12-01)

- `POST /api/academics/rollover/` (school admin), logic in `academics/rollover.py`. Same body for preview (`dry_run: true`, default) and run (`dry_run: false`, one transaction).
- Same session = term rollover (same class/arm). Later session = promotion: `class_map` `[{from, to|null, arm_map}]`; the preview fills unmapped classes with a natural-order suggestion, and a run requires the full map. Arms match by name; unmatched arms are conflicts that block the run.
- `student_actions`: `repeat`, `withdraw` (source enrollment → withdrawn), `graduate` (→ graduated); default `promote`.
- Copies subject-teacher assignments, form teachers (active teachers only) and complete (100%) assessment schemes class-for-class; existing target rows are kept. `make_target_current` switches the current term and session.
- Re-runnable: students already enrolled in the target term are skipped. Students with no active enrollment in the source term (new admissions) are not touched.
- Tests: `academics/test_rollover.py` (10); 378 passing. Full browser run checked against a throwaway Postgres.

## Staff names (2026-12-01)

- `PATCH /api/auth/me/` `{first_name?, last_name?}`: anyone sets their own name.
- `PATCH /api/memberships/members/{id}/` accepts `first_name` / `last_name`, but only to fill in a blank name. A name the person already set can only be changed by them, because the name lives on the shared `User` across schools.
- Tests: `memberships/test_staff_names.py`; 368 passing.

## Tenant address change and deletion (2026-12-01)

- `POST /api/platform/tenants/{id}/change-address/` and `POST /api/platform/tenants/{id}/delete/`, both behind step-up verification: the typed current address, the operator's password (failures count toward the login lockout), and the TOTP code when the operator has a confirmed device. Both use the 5/min auth throttle.
- Address change moves the primary `Domain`; the schema never changes, so signed-in users keep working. The old domain stays as an alias unless `keep_old_address=false`. Active school admins are emailed the new address.
- Delete requires an inactive school with no `PlatformTransactionLog` rows (the commission ledger would cascade), then `tenant.delete(force_drop=True)`. Shared users are kept.
- `PlatformAuditLog` (public schema, migration `platform_admin.0005`) records provision, rename, (de)activation, admin invites, address changes and deletions, with a school-name/schema snapshot that survives deletion. Tenant detail returns `domains`, `history`, `can_delete`, `delete_blocked_reason`.
- 364 tests passing. Checked on Postgres: both addresses resolve after a change; delete drops the schema and keeps the four audit entries.

## Platform tenant management (2026-12-01)

- `POST /api/platform/tenants/` provisions a school (schema, tenant migrations, primary domain `{slug}.{TENANT_ROOT_DOMAIN}`, emailed first-admin invite). Slugs are 3–40 lowercase letters/digits/hyphens; platform hostnames (`api`, `platform`, `www`, …) are reserved. A failed provision drops the partial schema.
- `GET` / `PATCH /api/platform/tenants/{id}/` (detail; edit `school_name`, `is_active`) and `POST /api/platform/tenants/{id}/admin-invites/`.
- New settings: `TENANT_ROOT_DOMAIN` (default `localhost`) and `AUTH_REFRESH_THROTTLE_RATE` (default `30/min`). Token refresh now has its own throttle bucket instead of sharing the 5/min login limit.
- Tests: `platform_admin/test_tenant_management.py`; 354 passing. Real provisioning was checked against a throwaway Postgres (schema + 31 tables in ~3.4 s, invite email with the school link).

## Deployment setup (2026-12-01)

- `scripts/start.sh` is the image entrypoint. `SERVICE_ROLE=web` (default) runs `migrate_schemas`, `collectstatic`, then gunicorn on `$PORT`; `SERVICE_ROLE=worker` runs the Celery worker. Both default to `config.settings.production`. `RUN_MIGRATIONS=false` skips migrations on extra web replicas.
- WhiteNoise serves static files (`whitenoise==6.11.0`). Middleware order is now SecurityMiddleware → WhiteNoise → HeaderTenantMiddleware, so `/static/` needs no tenant header. Production uses `CompressedManifestStaticFilesStorage`.
- `.env.production.example` lists every production variable.
- Frontend Dockerfiles live in `EMS-frontend/apps/{tenant,platform}/Dockerfile`.

## Security audit fixes (2026-11-30)

Every finding in `SECURITY_AUDIT.md` has a code fix on branch `security/audit-fixes`. `python -m pytest`: **345 passed**, 4 subtests (49 new or rewritten, most in `platform_admin/test_security_audit.py`). Migrations `academics.0007`, `finance.0006`, `platform_admin.0004` are **not yet applied** to the local Postgres. `finance.0006` drops `SchoolPaymentAccount.account_number`; existing rows keep no last-4 digits (data is disposable).

API contract changes the frontends must follow:

- Parent signup is two steps. `POST /api/memberships/parents/signup/ {email, first_name?, last_name?}` returns **202** and emails a link; `POST …/parents/signup/confirm/ {token, password?}` creates the account. `confirm_url` is echoed only when `DEBUG`.
- Staff invite accept for an email that already has an account requires that account's current `password`. A deactivated member can be re-invited.
- `accept_url` is returned on invite create only when `DEBUG`.
- `POST /api/finance/payment-account/` is school-admin only and needs `totp_code` (confirmed device, even when `REQUIRE_ADMIN_2FA` is off). The account is stored `is_active=false`, `approval_status=pending_approval` until a platform admin approves it (`/api/platform/payment-accounts/…/approve|reject/` or `manage.py approve_payment_account`). Only the last four digits of the account number are stored.
- All DRF ViewSet lists and the staff invoice / payment / parent invoice lists are paginated: `{count, next, previous, results}`, `?page_size=` up to 1000 (default 200).
- Parent invoice payments no longer include staff IDs, emails, or notes.
- New: password reset/change (`/api/auth/password/…`), manual payment `idempotency_key` and `POST /api/finance/payments/{id}/reverse/` (admin), `GET /api/finance/audit-logs/`, `POST /api/assessment/results/unpublish/` (admin). Published results block score entry, recompute, and teacher remarks.
- A Bearer token whose school differs from `X-Tenant-Slug` is 401. Login, signup, and invite accept ignore the refresh cookie and use the header only.
- Pre-2FA tokens are rejected everywhere except 2FA enroll / enroll-confirm. Platform admins go through the same TOTP flow as school admins when 2FA is on.

Production settings now force `REQUIRE_ADMIN_2FA` and OTP on the Django admin, require `JWT_SIGNING_KEY`, use Redis for throttles and the login lockout, trust `X-Forwarded-For` through `NUM_PROXIES` (default 1) only, and set HSTS. New env vars are listed in `.env.example`.

## Finance billing (2026-11-11)

Migration `finance.0005_schoolwide_fees_and_combined_checkout` is applied on the app database (public schema and each tenant schema).

### School-wide fees

- `FeeStructure.class_level` is nullable. Empty means the fee applies to every class in that term (textbook, uniform, bus, excursion).
- Class fees for one class and term are still one itemized invoice. Each school-wide fee is its own invoice, so it can be paid alone or in a combined checkout.
- Uniqueness: the existing `(class_level, term, name)` constraint, plus a partial unique constraint on `(term, name)` where `class_level` is null. The serializer rejects a second school-wide fee with the same term and name (Postgres treats those nulls as distinct).
- `Invoice` no longer has a unique `(student, term)` constraint. A student can have several invoices in one term.
- Generation is idempotent by fee line item, not by “any invoice for the term”. Active enrollment rows are locked with `select_for_update`. A re-run bills only new students or new fees.

### Generate for every class

- `POST /api/finance/invoices/generate/` still takes `class_level` + `term` for one class. Admin or bursar with confirmed TOTP.
- Omit `class_level`, or send null, to bill every class with active enrollments in that term. Classes run in name order inside one transaction. A class with no class fees and no school-wide fee is skipped. A school-wide fee already billed to a student is not billed again. **400** when no enrolled class has anything to bill. The response shape is unchanged: `created_count`, `skipped_count`, `skipped_student_ids`, `invoices`.

### Combined Paystack checkout

- Initialize accepts either `invoice` (optional partial `amount`, in naira) or `invoices` (at least two ids). A bundle rejects `amount` and pays each invoice’s full outstanding.
- One `PaymentCheckout` (`reference` `pay_{uuid}`, total amount) and one pending `Payment` per invoice, linked by `Payment.checkout`.
- The parent must be linked to every student on the bundle. Otherwise **404** and nothing is created.
- `verify_and_apply_payment` is still the only Paystack apply path. A checkout reference marks each child payment, recomputes each invoice, and writes one `PlatformTransactionLog` for the checkout total. Verifying the same reference again does not call Paystack. A kobo mismatch fails the checkout and its non-success children.
- Starting a new checkout for an invoice that already has a pending Paystack payment fails that checkout and its sibling pending rows.

### Settlement account

- `SchoolPaymentAccountView` permission is `IsAdminOrBursar`. A bursar with confirmed TOTP can onboard. A teacher still gets **403**. A second onboard is still **409**.

## Gap closure (2026-11-06 evening)

Work that closed the earlier “Not in this API” / incomplete-CRUD gaps. Live smoke on `testacademy`. The suites below now run with `python -m pytest` on SQLite (they do not need `CREATEDB`).

### Memberships and invites

- **Staff directory.** `GET/PATCH/PUT/DELETE /api/memberships/members/` (`SchoolMembershipViewSet`). School admin + TOTP when `REQUIRE_ADMIN_2FA` is on. Default list is staff roles only (admin / teacher / bursar); parents omitted unless `?role=` is set. Also `?is_active=true|false`. Response includes membership `id`, `user` (User UUID for assignment pickers), email, names, `role`, `is_active`, `joined_at`.
- **Soft deactivate.** `DELETE` sets `is_active=false` and does not delete the public `User`. Last active admin cannot be demoted or deactivated.
- **Invite inbox.** `GET /api/memberships/invites/` (pending by default; `?status=` for accepted/expired). `GET …/{id}/`. `DELETE …/{id}/` revokes pending → `status=expired`. Raw invite **token is withheld** on list/retrieve. Create + accept are unchanged (`POST /invites/`, `POST /invites/accept/`). Stale pending invites are marked expired on list.
- Create membership still happens only via invite-accept / parent signup (no unrestricted membership create).

### Guardians and linking codes

- **Guardians.** `GET/POST /api/academics/guardians/`, `GET/PATCH/PUT/DELETE /api/academics/guardians/{id}/`. Admin only. `Guardian` has no email column; linked parent email is read-only `user_email` after signup/redeem. Delete is **409** while any `StudentGuardianLink` exists (API refuses cascade wipe).
- **Links.** `GET/POST /api/academics/guardian-links/` (`?student=`, `?guardian=`), `PATCH` for `is_primary_contact` (promoting one demotes others), `DELETE` to unlink.
- **Regenerate linking code.** `POST /api/academics/students/{id}/regenerate-linking-code/` marks unused codes used (`used_by=null`) and issues a new unused code via `Student.generate_unused_linking_code()`. Redeem is unchanged. Student list/retrieve still expose the current unused `linking_code`; create/retrieve also return nested `guardian_links`.

### Finance ledger

- **Payments.** `GET /api/finance/payments/` and `GET /api/finance/payments/{id}/` for admin/bursar + TOTP. `{ count, results }`. Filters: `?invoice=`, `?status=` (`pending`/`success`/`failed`), `?term=` via invoice FK. `DELETE` → **405**. Create remains initialize / verify / manual.
- **Invoice retrieve.** `GET /api/finance/invoices/{id}/` with nested `payments`. Staff list is unchanged.
- **Parent invoices.** `GET /api/finance/my-invoices/` now includes nested `payments`. Invoice `status` / `amount_paid` still count **SUCCESS** only; pending Paystack rows stay `pending` with `paid_at: null`.

### Auth profile

- **`GET /api/auth/me/`.** Authenticated; any active school member (not admin-only, not 2FA-gated). Tenant from JWT / `X-Tenant-Slug` (Option B). Returns `id`, `email`, `first_name`, `last_name`, `role`, `membership_id`, `is_active`, `tenant_schema`, `tenant_slug`, `school_name`. Platform admin on the public schema gets `role: platform_admin`, null membership/slug/school_name. Unauthenticated → 401; no active membership in the resolved tenant → 403.
- Successful login and 2FA token responses also include a nested `"me"` object. The shell still refetches `me` after refresh as source of truth.

### Academics destroy behaviour

- **`ProtectedDestroyMixin`** on sessions, terms, class levels, arms, subjects, students, enrollments so PROTECT FK conflicts return **409** with a readable message instead of 500 (aligned with fee-structure destroy).

### Assessment scheme filters

- **Component list** accepts `?subject=`, `?class_level=`, `?term=` so an admin UI can load one scheme. `POST …/set-scheme/` and `POST …/clone-scheme/` were already present; destroy still blocked unless remaining weights are 0 or 100%.

## Phase 5 (2026-11-06)

- **NotificationLog** (tenant schema): recipient, channel `email` / `whatsapp`, trigger `invoice_generated` / `payment_confirmed` / `result_published`, status `queued` / `sent` / `failed`.
- **Celery** app `ems`, `docker-compose` worker, task `send_notification(notification_log_id, schema_name)`. Eager mode is off. Transient failures retry (3 attempts). Permanent failures fail immediately.
- **Email** queues on the task. Local backend is console. Production is generic SMTP env vars. Result mail links to `/parent/results` and does not include scores.
- **WhatsApp** queues on the same task. Local `WHATSAPP_BACKEND=console`. Production calls the Cloud API with `requests` (no BSP SDK). Bulk sends are spaced 6 seconds apart. A bad number fails that log only.
- **Publish gate.** `TermResultSummary.is_published` defaults to false. `POST /api/assessment/results/publish/` (school admin with confirmed TOTP). Until publish, a parent’s results payload is empty and the report-card PDF is 404. Staff can still read unpublished results. Publish queues email and WhatsApp once, on commit.
- **Signals.** A new invoice, and a payment whose status becomes `success`, queue email after commit. WhatsApp is included when `Guardian.phone_number` is non-blank. A later save does not send again. Result alerts are not sent from these signals.
- **Admin API.** `GET /api/communications/notifications/` and `POST /api/communications/notifications/{id}/resend/`. Resend is only for `failed`, and it re-queues the same row.

Tests recorded during the build: communications 66 passed after the admin API; finance + communications + publication **169 passed** after the signals. Bruno parsed the 14 new `bruno/Communications/` requests.

## Same-day additions (2026-11-06, after Phase 5, before gap closure)

- **Staff invoices.** `GET /api/finance/invoices/` for admin or bursar. Optional `?term=` and `?class_level=`. Response is `{ count, results }` using `InvoiceSerializer`. Parent `my-invoices/` was later enriched with nested payments (see Gap closure).
- **Platform directory reads.** `GET /api/platform/tenants/` (schools only; the public-schema row is omitted) and `GET /api/platform/webhooks/` (newest 100 `WebhookLog` rows; `error_message` clipped to 280 characters, `payload_preview` to 200; raw `payload` is not returned). Both are `IsPlatformAdmin` and stay on the public schema. They do not provision a school or replay a delivery. Revenue and `POST /api/webhooks/paystack/` are unchanged.
- **Term reads.** `GET /api/academics/terms/` list and retrieve are any active school member. Writes stay admin-only. Class level, arm, and subject list/retrieve stay admin or teacher.
- **Django admin.** `http://127.0.0.1:8000/admin/` was already mounted. `/admin` and `/admin/` are public-path prefixes, so they do not 400 for a missing `X-Tenant-Slug`. Public-schema requests set `request.tenant` to the public `Tenant` row, or to django-tenants’ `FakeTenant` when that row is missing, because the admin index calls `is_public_schema` and crashes on `None`. Every concrete model in accounts, platform_admin, memberships, academics, assessment, attendance, finance (including `InvoiceLineItem`), communications, and `otp_totp.TOTPDevice` is registered. Secrets stay off the changelist. School-schema rows resolve only when the connection is that tenant. Login requires `is_staff`; a school admin is not enough. `platform_admin.test_tenant_resolution`: 22 passed (`--keepdb`) after the tenant bind. `manage.py check`: no issues.

A browser walk on `testacademy` the same day published JSS1 A (1st term, 2026/2027), downloaded the report-card PDF (200, 15,680 bytes), and recorded a ₦50,000 cash payment. A Celery worker moved `invoice_generated` and `payment_confirmed` email rows to **sent** (console backend). Publish did not queue a notification because it ran before the parent account existed. The worker was shut down afterward; it is not left running.

## Needs doing

- Submit the three Utility templates in WhatsApp Manager before live Cloud API sends: `kowe_invoice_generated`, `kowe_payment_confirmed`, `kowe_result_published` (`communications/whatsapp_templates.py`).
- Set production `EMAIL_*` and `WHATSAPP_ACCESS_TOKEN` / `WHATSAPP_PHONE_NUMBER_ID` when those channels go live.
- Run a Celery worker in any environment where rows should leave `queued`.
- Point `bruno/.env` at the `testacademy` admin (`admin@testacademy.local` plus that user’s TOTP secret) and rerun `bruno/scripts/run-phase5.sh`. The earlier live run stopped at login with **401** when the schema had no memberships. That membership now exists. The Bruno suite has not been rerun.
- Update `bruno/Assessment/20` so `run-phase2.sh` does not expect a parent PDF with HTTP 200 before publish. Phase 5 covers that PDF in `Communications/07` (404) and `Communications/10` (200).
- `manage.py test` on Postgres still needs `CREATEDB` or an existing `test_ems_db`. The pytest suite does not: it uses SQLite and does not open the app database.
- Optionally gate `platform_admin` behind `REQUIRE_ADMIN_2FA` the same way school admin/bursar are. The platform frontend now handles `requires_2fa`; the live API still returns tokens immediately for platform operators when that flag is off / role is outside the 2FA set.

## Needs confirming

- [ ] Phase 5 exit list in the playbook, against a running API and worker: nothing sends inside the request; parent results stay hidden until publish; a bad phone does not abort email; bulk WhatsApp stays spaced; admin list and resend work.
- [ ] `run-phase5.sh` end to end, after the Bruno admin user exists on `testacademy`.
- [x] A local Celery worker moved `invoice_generated` and `payment_confirmed` from `queued` to `sent` on the console email backend (2026-11-06 walk). WhatsApp for that parent was not expected to send: redeeming a linking code creates a guardian with a blank phone. SMTP and Cloud API are still unconfirmed. The worker is not running now.
- [ ] Meta approval of the three templates.
- [ ] Paystack: live test-card checkout, and platform commission in `PlatformTransactionLog` matching the Paystack dashboard. Tests and Bruno use the stub gateway and a fixture HMAC secret.
- [ ] Two-schema isolation and “no secrets committed” were not re-audited on 2026-11-06.
- [ ] Login bug, already reproduced: a leftover platform `refresh_token` (`tenant_schema: public`) is applied before `X-Tenant-Slug`, so school login returns `no_membership` even when the admin membership exists. Clear the cookie for `localhost:8000`, or fix the middleware so a public refresh cookie does not pin a school login.
- [x] Gap-closure live smoke on `testacademy` (memberships, guardians/regenerate, payment ledger empty-state + 403/405 paths, `/auth/me`, assessment set-scheme/clone-scheme). Those modules now run under `python -m pytest` on SQLite (full suite **296 passed** on 2026-11-11).
- [ ] School-wide fees, all-class generate, and combined Paystack checkout on a live `testacademy` walk (bursar onboard, one charge for two invoices, generate with no `class_level`). Covered by pytest; not yet clicked through in the browser. The open browser session on 2026-11-11 was not a bursar, so `/bursar/invoices/generate` did not render the form.

## Not in this API

- Creating or editing a school over HTTP. `GET /api/platform/tenants/` is read-only. Schools are still created with `create_test_tenant`.
- Replaying a Paystack webhook. `GET /api/platform/webhooks/` is a read of `WebhookLog`. `POST /api/webhooks/paystack/` is unchanged.
- A score-entry pending dashboard. Attendance overview reports register status. There is no “which subjects still have no scores” route.
- Phase 6+ product work (not written).
