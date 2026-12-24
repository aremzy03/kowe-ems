# EMS School Onboarding — Coding Agent Prompt Playbook

**Purpose:** Give a new school's admin one guided place to get the school running: school profile → school year → students and parent contacts → staff and their classes → fees and payment account → parents invited. Most of the building blocks already exist (school profile page, student import, staff import, admin to-dos, linking codes, WhatsApp/email delivery). This playbook joins them up and adds the one big missing piece: **inviting parents in bulk** instead of copying linking codes one at a time.

**Out of scope (later playbook):** importing opening fee balances / arrears from the old system, importing past results or transcripts.

**Written against the code as of 2026-12-04** (branch `security/audit-fixes`, after the staff import and auto-created subjects). Every "existing" reference below was checked against the code; re-check if the code has moved on.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Admin to-dos | `academics/todos.py` → `build_todos()`, `GET /api/academics/todos/` | Cheap aggregate checks, nothing stored. Keys include `no_current_term`, `students_unplaced`, `no_enrollments`, `no_form_teacher`, `no_subject_teachers`, `no_class_fees`, `payment_account_missing`, `payment_account_pending`, `school_profile_incomplete`. Reuse these checks, don't copy them. |
| School profile | `academics.models.SchoolProfile` (singleton per tenant, `SchoolProfile.load()`), page `/admin/school` | "Incomplete" = missing logo, address, phone or principal's signature (`_school_checks`). |
| Student import | `academics/student_import.py`, page `/admin/students/import` | Creates missing classes/arms (`create_missing=True`). Each row may create a `Guardian` (`user=None`, `full_name`, `phone_number`, `relationship_to_student`) and a primary `StudentGuardianLink`. **No guardian email column. No dedup:** two siblings with the same parent phone get two separate Guardian rows. |
| Staff import | `memberships/staff_import.py`, page `/admin/staff/import` | Creates missing subjects. Needs the classes to exist already, so students go before staff. |
| Linking codes | `academics.models.StudentLinkingCode` (8 chars, `expires_at` = now + `LINKING_CODE_EXPIRY_DAYS`, default 30), `Student.objects.create_with_linking_code`, `redeem_for_parent()` | **Gap:** `redeem_for_parent` does `Guardian.objects.get_or_create(user=user)`, so the parent's account gets a *new* Guardian row and the imported contact row (with the phone number) is left orphaned beside it. |
| Parent signup | `/parents/signup`, then `/link-student` | Neither page reads a code from the URL. |
| Notifications | `communications`: `NotificationLog`, `send_notification` task, `whatsapp_service` (`normalize_phone_e164`, `_deliver`, console backend), `whatsapp_schedule.reserve_pair_countdown`, `email_service` (`school_link_context`, `school_contact_context`) | **`NotificationLog.recipient` is a required FK to User**, and parents who haven't signed up aren't Users. Parent invites therefore get their own model and task (Decision D4); reuse the helpers, not the log. WhatsApp sends from the school must use **Meta-approved templates** (`whatsapp_templates.py`). |
| PDFs | WeasyPrint (`assessment/report_cards.py`, `academics/timetable_views.py`), `segno` for QR (transcripts) | Reuse for the code slips. |
| Celery in tests | `config/settings/test.py` uses `memory://` | Tests never reach the dev worker. Keep it that way. |

---

## Decisions (settled in conversation; change here first, then everywhere below)

**D1 — A setup page you can leave and come back to, not a locked wizard.** `/admin/setup` shows six steps in a fixed order. Each step links to the page that already does the job and works out its own state from real data. Nothing is "done" just because a button was clicked, except skipping and finishing.

**D2 — Steps, order and "done" rules.** States are `done`, `in_progress`, `not_started`, `waiting` (on someone outside the school, e.g. Paystack) and `skipped`.

| # | Key | Title | Done when | In progress when | Can skip? |
|---|---|---|---|---|---|
| 1 | `profile` | School profile | no `school_profile_incomplete` to-do | some fields filled | yes |
| 2 | `school_year` | School year and current term | an active `Term` exists | sessions/terms exist but none active | **no** |
| 3 | `students` | Students and parent contacts | active enrollments exist this term **and** no `students_unplaced` | students exist but unplaced, or no enrollments | **no** |
| 4 | `staff` | Staff and their classes | at least one teacher (member or pending invite) **and** no `no_form_teacher` / `no_subject_teachers` | some teachers or some assignments | **no** |
| 5 | `fees` | Fees and payment account | no `no_class_fees` **and** payment account active | some fees or account started. `waiting` when only `payment_account_pending` remains | yes (schools that don't collect online yet) |
| 6 | `parents` | Invite parents | every active student has a linked parent account **or** a parent invite sent/printed in the last 30 days | some invites sent or parents linked | yes |

Steps 3–6 need step 2 (they're about the current term), so they show as locked until a term is active. Steps don't otherwise block each other; the order is a recommendation (students first because the student import creates the classes the staff import needs).

**D3 — Setup state is stored on `SchoolProfile`:** `setup_completed_at` (nullable), `setup_completed_by` (FK, nullable), `setup_skipped` (JSON list of step keys). Nothing else is stored. "Finish setup" is allowed once every step is `done` or `skipped`. A finished school can reopen the page any time, and a step that falls back out of "done" just shows its state again.

**D4 — Where the admin lands.** While setup isn't finished, opening `/admin` (the dashboard) sends the admin to `/admin/setup` **on the first visit of the browser session only** (sessionStorage flag), so they can still reach the dashboard. Deep links are never redirected. The dashboard shows a "Setup: 4 of 6 done" card at the top until setup is finished. "School setup" in the nav also gets a "Setup checklist" link while unfinished.

**D5 — Parent invites get their own model, `ParentInvite`** (tenant, `communications` app). One row is one student × one channel × one send. Rows from the same message share a `batch` UUID. Fields: `batch`, `student` (FK), `guardian` (FK, nullable, `on_delete=SET_NULL`: a printed slip may have no contact, and redeeming a code deletes a contact that gets merged into the parent's own record, per D9), `channel` (`whatsapp` / `email` / `print`), `to` (phone in E.164, email, or blank for print), `status` (`queued` / `sent` / `failed`), `error_message`, `sent_by` (FK User), `sent_at`, `created_at`. A Celery task `send_parent_invite(batch_id, schema_name)` delivers one batch. Not `NotificationLog`, because its recipient must be a User.

**D6 — One message per parent, not per child.** Contacts are grouped by normalised phone (E.164) for WhatsApp and lower-cased email for email. A parent with three children gets one message listing three codes. Students whose parent account is already linked are left out. Codes are never regenerated just to send: a code that has expired is regenerated, and a code with fewer than 14 days left has its `expires_at` pushed out to the full expiry period, so a code the parent may already have keeps working.

**D7 — Channels.** WhatsApp to the guardian phone. Email to a new `Guardian.email` field, filled from a new optional `guardian_email` column in the student import and from the contact form. Printed slips for everyone else (or anyone). The admin picks the channels per send. The default is WhatsApp where there's a phone, else email, and the rest are listed as "needs a printed slip".

**D8 — One link that does it all.** Messages and slips carry `/parents/signup?codes=K7P2QX9M,4HD8LQ2W`. The signup page keeps the codes through sign-up or sign-in, then redeems them all and lands the parent on `/parent`. A parent who already has an account just signs in and the codes are redeemed.

**D9 — Redeeming a code adopts the imported contact.** When a parent redeems a code and the student's link points at a contact Guardian with `user=None`:
- If the parent has no Guardian yet: set `user` on that contact row (keeps phone, name, relationship).
- If the parent already has a Guardian (a sibling linked earlier): move the contact's links onto the parent's Guardian, copy the phone/email if theirs is blank, then delete the contact if it has no links left.
This fixes the orphaned-contact gap and keeps WhatsApp working for the linked parent. Data is pre-launch, so no backfill.

**D10 — Message wording** (template text for Meta; the email and slips have their own wording and also show the codes).

WhatsApp template `kowe_parent_invite_v2`, category UTILITY, language `en`, footer `Kowe`:

> Hello {{1}}, {{2}} has you listed as a parent or guardian of {{3}}. Please finish setting up your parent account to see fees, results and school notices: {{4}} If the link has stopped working, please ask the school for a new one.

Parameters, in order: `parent_name` (guardian `full_name`, else "Parent"), `school_name`, `children` (e.g. `Ada Obi (JSS1 A), Tunde Obi (Primary 4 B)`: no newlines, Meta rejects them), `signup_url` (carries the codes). The first version listed the codes and their 30-day expiry in the text, and Meta rejected it as an authentication template (December 2026). The body doesn't start or end with a variable. **Submit this template in WhatsApp Manager before Prompt 4 is tested end to end; approval has lead time.** Risk: Meta may class it as MARKETING; if so, resubmit with the "account update" wording and keep the console backend until it's approved.

Email: subject `Set up your parent account for {school}`. Body: the invitation, one line per child with the code in mono, a button "Create parent account" to the signup link, and the school's contact details (`school_contact_context`).

Slip (A4, 8 per page in a 2×4 grid with dashed cut lines, grouped by class arm, sorted by surname):

> **{School name}** (logo if set) · Parent access for **{Student name}**, {Class}
> Linking code: **K7P2 QX9M** (mono, grouped in 4s for reading aloud)
> 1. Go to **{short signup URL}** or scan the QR code. 2. Create your account. 3. The code is filled in for you.
> Code works until {date}.

**D11 — Class-structure preset (optional, last prompt).** On the Academics page, an empty school can apply a preset: Nursery 1–2, Primary 1–6, JSS1–3, SS1–3 (multi-select), each with arms A (and B optionally). It only adds what's missing, so running it twice is harmless.

---

## Primer — paste this once at the start of the session

```
Continuing Kowe (EMS), the multi-tenant K-12 school management system
(Django + DRF + django-tenants API in EMS-api/, Next.js tenant app in
EMS-frontend/apps/tenant). Tenant comes from the X-Tenant-Slug header,
never Host. Phases 0-5 are built, plus bulk student import, bulk staff
import (creates missing subjects), and admin to-dos (academics/todos.py).

This session builds school onboarding: a /admin/setup page that walks a
new school's admin through six steps (profile, school year, students,
staff, fees, parents), and bulk parent invites by WhatsApp, email and
printed slips. Read EMS-api/EMS-Onboarding-Playbook.md, sections "What
already exists" and "Decisions" (D1-D11), before writing code. The
decisions are settled; flag anything in the code that contradicts them
instead of working around it.

Conventions: reuse existing helpers (to-do checks, WhatsApp/email
helpers, WeasyPrint, segno); every new admin endpoint uses
IsSchoolAdmin; sends happen in Celery, never in the request; tests run
with `.venv/bin/python -m pytest -q -p no:cacheprovider` on SQLite.
Frontend follows EMS-frontend/DESIGN.md (Paper Brutalism; onboarding
gets the louder end of the intensity dial). Plain, specific UI copy.
After each prompt, list assumptions and what you verified.
```

---

## Prompt 1 — Setup progress API

```
In academics, add setup state and a progress endpoint (Decisions D2, D3).

1. SchoolProfile: add setup_completed_at (DateTimeField, null),
   setup_completed_by (FK to User, null, SET_NULL), setup_skipped
   (JSONField, default list). Migration.

2. New module academics/setup.py with build_setup(). Refactor
   academics/todos.py only as far as needed so the setup code can call
   the same checks (e.g. expose a function returning the to-do keys and
   counts) — do not duplicate the queries. Return:
     {
       "completed_at": iso|null,
       "steps": [ {key, title, state, summary, href, can_skip,
                   locked, counts{...}} ... in D2 order ],
       "done": n, "total": 6, "can_finish": bool
     }
   summary is one plain sentence, e.g. "214 students, 3 still need a
   class." / "2 classes have no form teacher." / "Waiting on Paystack
   to approve the payment account." hrefs: /admin/school,
   /admin/academics, /admin/students/import (or /admin/enrollment when
   students exist but are unplaced), /admin/staff/import (or
   /admin/assignments when staff exist), /admin/fee-structures (or
   /admin/payment-account when only the account is missing),
   /admin/setup/parents.
   The parents step needs ParentInvite (Prompt 4); until then compute it
   from linked parents only and leave a TODO that Prompt 5 removes.

3. Endpoints (IsSchoolAdmin):
   GET  /api/academics/setup/
   POST /api/academics/setup/skip/    {step, skipped: bool}  (400 for a
        step with can_skip false)
   POST /api/academics/setup/finish/  (400 unless can_finish)
   POST /api/academics/setup/reopen/  (clears completed_at)

Tests (academics/test_setup.py): an empty school (all not_started,
school_year not locked, students-staff-fees-parents locked); each
step reaching done from real data; fees "waiting" with a pending
account; skip rules; finish refused then allowed; teacher gets 403.
```

**Verify:** tests pass; `GET /api/academics/setup/` on `testacademy` returns sensible states for the dev data (it's partly set up, so expect a mix).

---

## Prompt 2 — Setup page and landing

```
Tenant app. Build /admin/setup (D1, D4) from GET /api/academics/setup/.

- Header: "Set up {school name}". One line under it: "Work through
  these in order. You can leave and come back; each step updates as
  you go." A progress meter "4 of 6 done".
- Six numbered step cards, in order. Each: number, title, state badge
  (Done / In progress / Not started / Waiting / Skipped), the summary
  sentence, one main button ("Start", "Continue", "Review"), and "Skip
  for now" / "Undo skip" where can_skip. Locked steps are dimmed with
  "Set the current term first". The first step that isn't done or
  skipped is visually the current one.
- When can_finish: a "Finish setup" button (no confirm dialog: "Reopen
  checklist" undoes it in one click). After
  finishing: a done state with links to the dashboard and Invite
  parents.
- Landing (D4): on /admin, if setup isn't finished and the
  sessionStorage key "kowe.setup.seen" is unset, set it and
  router.replace("/admin/setup"). Dashboard: a compact card at the top
  "Setup: n of 6 done · Continue setup" until finished.
- Nav: add "Setup checklist" as the first item of the School setup
  section while setup isn't finished (staff-nav.ts sections + icon).
- Invalidate the setup query whenever the imports, profile, academics,
  assignments, fee or payment-account mutations succeed (the
  ["academics"] key already covers most; check the rest).

Use existing UI components; onboarding styling may be louder than the
dashboards (DESIGN.md intensity dial), but keep it within the system.
```

**Verify:** typecheck + lint; in the browser as admin: fresh session lands on `/admin/setup` once, dashboard reachable after; skip/undo works; nav item shows; a step changes state after doing the work on its page (e.g. upload the profile logo).

---

## Prompt 3 — Guardian email, import column, and adopting the contact on redeem

```
academics:
1. Guardian.email (EmailField, blank). Migration. Expose it in the
   guardian contact serializers (admin create/update) and validate it.
2. Student import: optional column guardian_email (aliases: parent_email,
   email). Validate; a bad email is a row error. Store on the Guardian.
   Update the template and the page's column help.
3. D9: change StudentLinkingCode.redeem_for_parent so the student's
   contact Guardian (user=None) is adopted instead of orphaned:
   - parent has no Guardian -> set user on the contact (if the student
     has one), else create as today;
   - parent already has a Guardian -> move the contact's
     StudentGuardianLinks to it (skip duplicates), copy phone/email
     when the parent's are blank, delete the contact if it has no links
     left.
   Keep the primary-contact rule (one primary per student).
Tests: import with guardian_email; redeem adopts the contact (phone
kept, one guardian on the student); sibling case merges into one
Guardian; existing redeem tests still pass.
```

**Verify:** full API suite passes; in the browser, link a test student with the parent account and confirm the student page shows one guardian with the phone kept.

---

## Prompt 4 — ParentInvite model, grouping and delivery

```
communications (D5, D6, D7, D10):
1. ParentInvite model as in D5, with indexes on (student, created_at)
   and batch. Migration.
2. communications/parent_invites.py:
   - plan_invites(student_ids=None, channels=("whatsapp","email")):
     active students this term with no linked parent account; for each,
     the primary contact; group by E.164 phone (whatsapp) or lower-cased
     email; return groups [{channel, to, parent_name, students[...]}]
     plus "no_contact" students (need a slip) and "invalid" contacts
     (bad phone/email, with the reason). Pure: writes nothing.
   - prepare_codes(students): D6 code rule (regenerate expired, extend
     < 14 days left). Returns {student_id: code}.
   - queue_invites(groups, sent_by): creates ParentInvite rows (one batch
     per group), then enqueues send_parent_invite(batch, schema) on
     transaction.on_commit, using reserve_pair_countdown for WhatsApp.
   - signup_url(codes): school origin (school_link_context) +
     /parents/signup?codes=A,B
3. Task send_parent_invite(batch_id, schema_name) in communications
   tasks: schema_context, same retry policy as send_notification
   (Transient -> backoff, Permanent -> failed). Builds the message from
   the batch's students (current codes) and sends:
   - WhatsApp: template kowe_parent_invite_v2 via the existing _deliver
     (console backend prints in dev). Add the template text and
     PARAMETERS to whatsapp_templates.py exactly as in D10.
   - Email: new templates communications/parent_invite.{txt,html},
     same base layout as the other emails.
   Marks every row in the batch sent/failed.
Tests: grouping (siblings -> one group, linked students left out, no
contact -> slip list, bad phone -> invalid); code expiry rule; task
sends once per batch and marks rows; transient retry; permanent fail.
Mock the task in tests that only queue.
```

**Verify:** tests pass; with the dev worker running, queue a batch for a test student and see the WhatsApp console print and the email in the console backend.

---

## Prompt 5 — Parent invite API and code slips

```
Endpoints under /api/communications/parent-invites/ (IsSchoolAdmin):
- GET  summary/   counts: active students, parents linked, invited
       (sent in last 30 days, not yet linked), not invited, no contact,
       failed; plus per-class rows with the same counts.
- POST preview/   {class_arm_ids?, channels[]} -> plan_invites output
       with message counts ("38 WhatsApp messages to 41 students").
- POST send/      same body -> queues; returns batches created. Refuse
       (400) students invited in the last 24 hours unless resend=true.
- GET  /          list of invites (filter: status, channel, class),
       newest first, for the "Sent" table.
- POST {batch}/resend/  re-queue a failed batch.
- GET  slips.pdf?class_arm_ids=...&only_without_contact=bool  -> D10
       slip PDF via WeasyPrint + segno QR of the signup URL with that
       student's code; records ParentInvite rows with channel=print.
Remove the Prompt 1 TODO: the parents step now uses invites too (D2).
Tests for each endpoint, the 24-hour guard, and the PDF (status, content
type, one page holds 8 slips).
```

**Verify:** tests pass; open the slips PDF for one class and check it prints cleanly on A4 with readable codes and a scannable QR.

---

## Prompt 6 — Parent signup with prefilled codes

```
Tenant app auth flow (D8). The confirm email opens in a new tab, often on
another device, so sessionStorage alone would lose the codes on signup.
Codes ride in the signed signup token instead.

API:
- academics/serializers.py: clean_linking_codes(values) (list or comma
  string; strips dashes/spaces, uppercases, 8 letters/digits, max 10,
  de-duplicated) and redeem_codes_for_parent(user, codes) -> (linked
  [{student_id, name}], not_linked [{code, reason}]). Each code is
  locked with select_for_update; one bad code doesn't stop the others;
  the reason is always the generic "Invalid or already used linking code."
- ParentSignupSerializer accepts optional `codes`; they are not checked
  at signup (no oracle). make_parent_signup_token stores them under 'c'.
- ParentSignupConfirmSerializer.create redeems them after creating the
  membership. Confirm response adds `linked` and `not_linked`.
- An existing member who signs up again gets the "already have an
  account" email with {origin}/login?codes=...
- Redeem endpoint: accepts ABCD-EFGH (max_length 12, dashes/spaces
  stripped) and returns `student_name`.

Frontend:
- lib/parent/linking-codes.ts: normalizeCode, parseCodes, formatCode,
  save/read/clearPendingCodes (sessionStorage "kowe.pendingCodes").
- /parents/signup?codes=A,B: shows the codes as chips, copy "Your school
  sent you 2 linking codes. Create your account and we'll link your
  children for you." (no school name: there is no public school-name
  endpoint), sends `codes`, and the Sign in link keeps ?codes=.
- /parents/signup/confirm: on success shows "Your account is ready",
  "Linked Ada Obi and Tunde Obi." and any failed codes, then a Sign in
  button (no auto-redirect).
- /login?codes=: note "Sign in and we'll link your children"; on a parent
  sign-in the codes go to sessionStorage; the signup link keeps them.
- Parent home renders <PendingCodes/>: redeems stored codes one at a
  time, clears storage, refreshes ["academics","my-students"], shows
  "Linked …" and failed codes with a link to /link-student. On 429
  (10/hour throttle) the remaining codes stay stored for the next visit.
- /link-student?code= prefills (formatted ABCD-EFGH) and shows the
  child's name on success.
```

**Verify:** tests in `memberships/test_parent_signup_codes.py`. In the browser: open `/parents/signup?codes=…` with two codes, sign up, open the DEBUG `confirm_url`, set a password, see both children linked; then `/login?codes=<code>,ZZZZZZZZ` as an existing parent lands on `/parent` with one linked and one failed.

---

## Prompt 7 — Invite parents page

```
Tenant app: /admin/setup/parents (linked from the setup step and from
the Students page header as "Invite parents").
- Top: the summary as a meter ("126 of 214 students have a parent
  signed up") and boxes: Signed up, Invited, Not invited, No contact,
  Failed.
- Per-class table with the same counts and a checkbox per class.
- Send panel: channels (WhatsApp, Email), "Check" -> preview with the
  message count, the invalid contacts list (with links to fix the
  contact), and the no-contact count with a "Print slips for these"
  button. Then "Send n messages" with a confirm modal showing the
  WhatsApp text from D10 filled in for one example parent.
- "Print slips" for selected classes (all, or only those with no
  contact).
- Sent table: newest batches, status, Resend for failed.
Invalidate setup and summary queries after a send.
```

Built as: `app/(staff)/admin/setup/parents/page.tsx` + `parentInvitesApi` in `lib/api/communications.ts`. Class selection empty = every class. Preview clears when classes or channels change; the 24-hour guard shows as a "message them again" tick box that re-runs the preview with `resend`. The confirm modal's example uses the first parent in the preview with the codes shown as dots (codes are prepared at send time). On phones each class is one line ("1 of 3 signed up · 2 invited"). Fix found here: `prepare_codes` now opens its own transaction (its `select_for_update` raised TransactionManagementError from the slips view, which tests missed because they run inside a transaction).

**Verify:** typecheck + lint; in the browser, run a full preview → send → console output → summary updates; print slips for one class; the setup page's parents step moves to In progress (or Done once everyone is invited).

---

## Prompt 8 (optional) — Class-structure preset

```
Academics page, shown when the school has no class levels (and as a
smaller "Add standard classes" action otherwise): D11 presets with
multi-select groups and an arms choice (A, or A and B). POST
/api/academics/class-levels/preset/ {groups[], arms[]} creates only
what's missing in one transaction and returns what it created. Tests
for idempotency.
```

Built as: `academics/class_preset.py` (`apply_preset`, names matched ignoring case, spaces, dots and dashes, so "JSS 1" is JSS1), `ClassLevelViewSet.preset` (201 when something was created, 200 when nothing was), tests in `academics/test_class_preset.py`. Frontend `components/academics/ClassPreset.tsx`: `ClassPresetPanel` replaces the empty state on the Classes tab; `ClassPresetButton` ("Add standard classes") opens the same form in a modal. No section is ticked by default; arms are "One arm (A)" or "Two arms (A and B)". The result goes to the page's status line ("Added 2 class levels and 4 arms. 9 already existed and were left alone.").

**Verify:** apply twice; the second run creates nothing.

---

## Prompt 9 — Bruno collection and docs

```
Add Bruno requests for the setup and parent-invite endpoints (existing
bruno/ layout). Update EMS-frontend/docs/API_MAPPING.md with the new
endpoints and pages. Add a CHANGELOG entry.
```

Built as: `bruno/Onboarding/` (16 requests: checklist, skip/undo, finish refused, preset twice, invite summary/preview/send/list/resend/slips, signup with codes → confirm, bad codes) and `bruno/scripts/run-onboarding.sh` (admin login, then the folder; safe to rerun). New Local env vars: `parentInviteBatch`, `codesParentEmail`, `codesSignupToken`. Docs: `bruno/README.md`, `EMS-frontend/docs/API_MAPPING.md` ("School onboarding"), `CHANGELOG.md`, `CLAUDE.md` current state.

**Verify:** `bru run Onboarding --env Local --sandbox=developer` against `testacademy` with an admin token: 16/16 requests, 26 assertions, 10 tests passing.

---

## After completing this playbook

- [ ] `kowe_parent_invite_v2` template submitted in WhatsApp Manager and approved (or the console backend stays on until it is).
- [ ] Full API suite passes; tenant typecheck and lint clean.
- [ ] End to end on `testacademy`: new admin session lands on setup → every step reaches Done or Skipped → Finish setup → dashboard card gone.
- [ ] Parent invite end to end: preview → send → console WhatsApp/email → signup link → children linked → summary shows them as signed up.
- [ ] Siblings get one message; an already-linked student is never messaged; an expired code is regenerated before sending.
- [ ] Redeeming a code leaves one guardian on the student (contact adopted, phone kept).
- [ ] Slips PDF prints 8 per A4 page with working QR codes.
- [ ] Teachers, bursars and parents get 403 on every new admin endpoint.
- [ ] CLAUDE.md "Current state" updated.
