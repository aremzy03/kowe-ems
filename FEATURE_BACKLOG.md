# Kowe — Feature Backlog

Features and fixes for the school (tenant) app that are **not built yet**, from
the admin walkthrough of `testacademy.localhost:3000` (2026-12-01) and the
bursar, teacher and parent walkthroughs (2026-12-02). Each entry
says why it matters, what already exists to build on, and what "done" looks
like, so it can be turned into a playbook prompt later.

Last checked against the code: 2026-12-02 (branch `security/audit-fixes`).

## Already built (for reference)

Not part of the backlog; listed so nothing here is re-done:

- Staff role change confirmation and staff names (invite + profile)
- Term rollover and student promotion (`/admin/rollover`)
- Bulk student import from CSV, with optional creation of missing classes/arms
- Student profile page (`/admin/students/[id]`)
- Admin finance screens: invoices, payments, finance log, payment reversal
- Results page: recompute, publish, unpublish, report cards, broadsheet
- Lists follow every page (no 200-row cut-off); students search; duplicate
  "Fee structures" nav entry removed
- Invoice generation for one arm (the arm used to be ignored)
- Payment receipts: `RCT-<year>-<n>` numbers, A5 PDF for staff and parents
- "Check with Paystack" for stuck online payments (closes abandoned ones)
- Finance log in the bursar menu
- Collections dashboard layout on phones
- Mark entry checks each score as it's typed (number, 2 decimals, ≤ max) and
  blocks submit until bad cells are fixed
- Report-card remark belongs to the form teacher; Remarks page lists the form
  class, loads the saved remark, and explains "not computed yet" / "published"
- Unmarked subjects show "Not assessed" and stay out of the average; admin
  Results lists missing marks and publishing with gaps needs confirmation
- Parent fees: payment dates, "Not confirmed" warning and "Check payment
  status" on unconfirmed Paystack attempts; pay page warns before paying twice
- Attendance rate = days in school ÷ days the register was taken
- Item 1, account security (2026-12-02): forgot/reset password pages on the
  school app, change password and two-factor status / "Set up again" on
  Profile, admin "Reset two-factor" on Staff (`reset-2fa`, not self), and a
  `MembershipAuditLog` that also records role changes, deactivation and
  invites (feeds item 7)
- Item 2, school profile (2026-12-02): `/admin/school` for motto, address,
  phone, email, signature name/title, logo and signature (PNG/JPEG ≤ 1 MB,
  re-encoded and stored in the school's database, served only through the
  API). Report card shows logo, motto, contacts, form teacher and principal
  signature lines; receipt shows logo and contacts; emails show motto and
  contacts (no logo: mail apps block embedded images). Report card class
  now reads "JSS1 A" (the spacing half of 12c)
- Item 3, fees owed and reminders (2026-12-02): "Fees owed" page for admin
  (`/admin/finance/owed`) and bursar (`/bursar/owed`) with term, class, arm,
  minimum-balance and student filters, per-class totals and guardian
  contacts; reminders by email, WhatsApp or both with a preview of who is
  left out and why. API `GET /api/finance/defaulters/` and
  `POST /api/finance/defaulters/remind/` (`dry_run` for the preview).
  Cooldown is per guardian, invoice and channel (`FEE_REMINDER_COOLDOWN_DAYS`,
  default 7; failed sends don't count). The balance is read when the
  message goes out and paid-off invoices are skipped. Each batch is in the
  finance log. WhatsApp needs the new `kowe_fee_reminder` template approved
  in WhatsApp Manager (text in `communications/whatsapp_templates.py`).
  Not done: CSV export of the list (item 5)
- Item 4, dashboard to-dos (2026-12-02): "To do for <term>" card at the top
  of the admin dashboard, hidden when nothing is left. API
  `GET /api/academics/todos/` (admin) checks: no current term or school-day
  count; students not placed this term (leavers excluded); classes with
  students but no form teacher or no subject teachers; results computed but
  not published; classes with students but no class fees; students not
  billed yet; no bank account or one awaiting approval; school profile
  missing logo, address, phone or signature. Each item is tagged Needed /
  Soon / Later and links to the page that fixes it. Computed on each
  request, nothing stored
- Item 5, CSV exports (2026-12-02): "Download CSV" on Students (admin),
  Invoices, Payments and Fees owed (admin and bursar) and Results (admin,
  one class: every component score, subject totals, average, position,
  published, remarks). Endpoints `/api/academics/exports/students/`,
  `/api/finance/exports/{invoices,payments,owed}/`,
  `/api/assessment/exports/class-results/`; each reuses its page's filters
  (the invoice, payment and fees-owed filters were moved into shared
  helpers). Streamed, UTF-8 with BOM for Excel, text cells starting with
  `= + - @` are prefixed with `'`. Every download is logged in
  `DataExportLog`; finance ones also show in the finance log as "List
  downloaded". Not done: collections by date range (needs item 10e), and
  no screen yet to browse `DataExportLog`
- Item 6, announcements to parents (2026-12-02): admin "Announcements" page
  (`/admin/announcements`) to write a notice, pick whole school / one class
  / one arm and deliver by parent app only, email, WhatsApp or both, with a
  preview of who gets it and who is left out (no guardian, no account, no
  phone), then a sent list with live delivery counts and failures per
  notice. `Announcement` model (communications); recipients are guardians
  with an account and a child actively placed in the audience for the
  term, one message per guardian per channel through `NotificationLog`
  (trigger `announcement`, so they also show on Notifications and can be
  resent there). Parents see notices for their children's classes on Home
  (latest 3) and at `/parent/announcements`. API:
  `GET/POST /api/communications/announcements/` (`dry_run` for the
  preview), `GET .../announcements/<id>/`, parent
  `GET /api/communications/my-announcements/`. WhatsApp needs the new
  `kowe_announcement` template approved in WhatsApp Manager; the message
  goes in as one parameter (line breaks become spaces, cut at 1,024
  characters). Not done: editing or withdrawing a sent notice, teachers
  sending to their own class, attachments
- Item 7, activity log (2026-12-02): admin "Activity log" page
  (`/admin/activity`) with area, person, date-range filters, "Show older"
  paging, and who / what / when / before → after, linking to the student,
  invoice, staff, results or rollover page. API `GET /api/audit/activity/`
  (admin) merges `assessment.AuditLog` (grades), `AttendanceAuditLog`,
  `FinanceAuditLog`, `MembershipAuditLog` (staff, from item 1), the new
  `academics.ActivityLog` (rollover / promotion runs, student imports,
  results published / unpublished), announcements and `DataExportLog`
  downloads. First-time score and attendance entries are hidden unless
  "Include first-time marks" is ticked. Paging is a time cursor (`before`).
- Item 8, school calendar (2026-12-02): `academics.CalendarEvent` (one day or
  a range; public holiday / mid-term break / school closure / event). School
  days = weekdays in the term minus weekdays covered by the first three
  kinds; events keep school open. `Term.total_school_days` stays as an
  override: when set it wins and the admin page shows both numbers with a
  "Use the calendar count" button. Attendance can't be marked on a closed
  day (API refuses; teacher page shows a notice), the register skips closed
  days, and marks already on a day that later becomes closed drop out of
  the percentage. Admin page `/admin/calendar`: term picker, school-day
  figures, month grid (click a day to add, an entry to edit), list with
  edit / remove. Parent page `/parent/calendar`: what's coming up plus the
  months still ahead, linked from Home and More. API:
  `GET /api/academics/calendar/?term=` and `/api/academics/calendar-events/`
  (members read, admins write; changes go to the activity log). Not done:
  repeating entries, importing public holidays, class-specific closures
- Item 9, smaller fixes (2026-12-02):
  - Payment account: "Request a change" (admin, with a reason) marks the
    approved account as change-requested and emails platform admins; it
    keeps settling fees meanwhile. Admin can withdraw. Platform Bank
    accounts page has a "Change requested" filter and "Release for new
    details", which lets the school submit new ones. The old account takes
    payments until the new one is approved (since 2026-12-14). New `FinanceAuditLog` actions;
    API `POST/DELETE /api/finance/payment-account/change-request/`,
    `POST /api/platform/payment-accounts/<schema>/release/`. Older accounts
    without the last four digits say "Not on record".
  - Students: add form moved to a modal; class / arm / "Not in a class"
    filter, search on the server, 50 per page, and a Class column (current
    term). The CSV download follows the filters.
  - Notification log: banner when messages are queued over 10 minutes
    (`GET /api/communications/notifications/stuck/`), rows flagged
    "Waiting too long".
  - Academics: tabs (Sessions / Terms / Classes & arms / Subjects) and
    tables stack as cards on phones (`Table stack`). School-days help text
    now points at the calendar; clearing the number in a term edit removes
    the override.
  - Fees overview (admin and bursar): "Overpaid invoices" list with total,
    linking to each invoice (`overpaid_invoices` on the collections API).
  - Bulk import reads Excel `.xlsx` (first sheet) as well as CSV, using
    `openpyxl` (added to requirements.txt). Date cells become dates, whole
    numbers lose ".0", and 10-digit phone numbers get their leading 0 back.
    Old `.xls` files get a "save as .xlsx" message.
- Items 10a–10c, discounts, invoice edits and unbilled fees (2026-12-02):
  - Discounts (10a): `FeeAdjustment` per student and term (discount /
    scholarship / waiver; percent or fixed; whole bill or one fee; reason).
    An admin's entry is approved at once; a bursar's is a proposal that
    emails admins and shows as a to-do. Approved adjustments become a
    negative "Discount …" line on the invoice now, or when Generate runs.
    Amounts are capped at the fee, and a total can never drop below what is
    already paid. "Discounts" page for admin and bursar (term, status tabs,
    student search, preview, approve / reject / remove / withdraw);
    "Add discount" on each invoice opens it pre-filled. API
    `/api/finance/adjustments/` (+ `approve/`, `reject/`, `remove/`) and
    `GET /api/finance/students/?search=`.
  - Invoice edits (10b): admin can cancel an invoice with no successful
    payments (status `cancelled`, reason required; dropped from totals,
    the dashboard, defaulters and the parent's list, kept for the trail;
    pending online payments are superseded), remove a line, or add an
    extra charge, each with a reason. Removed lines stay listed as
    "Removed from this invoice", and Generate does not bill them again.
    Receipts and emails skip removed lines. API
    `POST /api/finance/invoices/<id>/cancel/`, `…/lines/`,
    `…/lines/<line>/remove/`. Not done: bursar requests with admin approval
    (bursars see a note that only an admin can change an invoice).
  - Unbilled fees (10c): notice on the bursar dashboard and Fee structures
    ("School Uniform: 51 students not billed — Generate now"), and the
    admin to-do now lists each fee. API
    `GET /api/finance/fee-structures/unbilled/`.
  - Every change goes to the finance log with its own label.
- Items 10d–10i, bursar tools (2026-12-02):
  - Overpayments (10d): "Overpaid invoices" (any term) on the admin Fees page
    and bursar dashboard, and "Resolve" on the invoice. Carry the extra to
    another open invoice of the same student (a "Carried-over credit"
    payment with its own receipt) or record a refund (cash, transfer or a
    Paystack refund made in their dashboard). `OverpaymentResolution` takes
    the amount off the source invoice's paid total, so nothing is counted
    twice; a receipt whose overpayment was already moved can't be reversed.
    Admin to-do when any are unresolved. API `GET /api/finance/overpayments/`,
    `/api/finance/invoices/<id>/overpayment/` (+ `credit/`, `refund/`).
  - Collections by date (10e): page for bursar and admin (today, yesterday,
    this week or any range up to a year): cash / transfer / Paystack totals,
    by who recorded them, by day, each payment, refunds paid out and "cash
    that should be in the box". Print and CSV. Reversed receipts and
    carried-over credits are left out. API
    `GET /api/finance/reports/collections/?from=&to=[&export=csv]`.
  - Student fees (10f): "Student fees" page and a search box on the bursar
    dashboard and Invoices: any student by name or admission number, then
    every invoice, payment and receipt across terms, totals and guardians'
    phone numbers. Invoice pages link to it. API
    `GET /api/finance/students/<id>/fees/`, `?all_terms=1` on student search.
  - Earlier terms (10g): term picker on the collections overview and an
    "Owed from earlier terms" card linking to Invoices filtered to that term
    with a balance (`?balance=outstanding`, also a checkbox). API
    `GET /api/finance/dashboard/arrears/?term=`.
  - Receipts to parents (10h): the payment email now has the receipt PDF
    attached, the receipt number and the balance left; WhatsApp shows the
    receipt number next to the amount (the approved template is unchanged).
    "Send to parent" on each successful payment resends it
    (`POST /api/finance/payments/<id>/send-receipt/`).
  - Smaller items (10i):
    - Bursars "Request reversal" with a reason; admins are emailed, get a
      to-do and a "Reversal requests" list on Payments (reverse or decline).
      API `…/payments/<id>/reversal-request/`, `/api/finance/reversal-requests/`.
    - Bursar 2FA: automated test walks enrolment and code sign-in with
      `REQUIRE_ADMIN_2FA` on (`accounts/test_bursar_two_factor.py`); not yet
      tried by hand in the browser.
    - Staff without a name get a one-time "What should we call you?" prompt.
    - Pending Paystack checkouts over an hour old are re-checked hourly by
      Celery beat (`finance.recheck_pending_online_payments`, also
      `manage.py recheck_pending_payments`). Beat runs with the worker:
      `--beat` in docker-compose, `CELERY_BEAT=true` in scripts/start.sh
      (set it on exactly one worker in production).
  - Fixed on the way: the invoice CSV crashed on discount and charge lines.
- Item 11, teacher (2026-12-03):
  - Plain-English messages (11a): recompute, publish, report-card and 2FA
    errors no longer name an HTTP method or URL ("Click Recompute on the
    Broadsheet (teachers) or Results (admins) page first").
  - Broadsheet (11b): one "Class" picker built from the teacher's own
    subject and form classes, newest term first. The form teacher now sees
    every subject in their class and can Recompute it (API scope widened);
    other teachers still see only their subjects.
  - Published lock (11c): the broadsheet payload has `is_published`; Mark
    entry shows "Results for JSS1 A are published…" and read-only cells,
    with no Submit button.
  - Attendance dates (11d): the API refuses dates after today (Lagos time);
    the date input runs from term start to the earlier of today and term
    end, and says "Term hasn't started" before the first day.
  - Class list (11e): "My class" (`/teacher/class`) with search and
    tap-to-call guardian numbers; `GET /api/academics/my-class/?term=`,
    form-teacher only, no fees.
  - Home progress (11f): per subject "x of y" scored per component, status
    (not started, in progress, all marks in, ready, published); per form
    class the register today and remarks still to write.
    `GET /api/assessment/my-progress/?term=`.
  - Whole-class remarks (11g): every student on one screen with a
    "still to write" filter, search and one save for changed rows.
    `PATCH /api/assessment/results/remarks/bulk/` saves rows one by one
    (200, 207 or 400 with a reason per row).
  - Phones (11h): sticky name column on Mark entry, Broadsheet and the
    register; under 640px Mark entry shows one card per student.
  - Smaller items (11i): "Preview report card" per student on Remarks;
    a month view of the register (A/L counts, "Check in" at 3 or more);
    "Mark ready for review" on Mark entry (`MarksReady`,
    `POST/DELETE /api/assessment/marks-ready/`), shown to admins as
    "Teachers' sign-off" on Results; Enter moves down a column and pasting
    a column (or block) from Excel fills the grid.
- Item 12, parent (2026-12-03):
  - Class on every page (12a): `academics/my-students` adds
    `current_class`, `current_term`, `form_teacher` and `enrolled_terms`;
    the chip and Students card read "JSS1 A · BUILD2-PROBE".
  - Grades and class size (12b): school grading scale (`GradeBand`, default
    WAEC-style A1–F9 when none is set), edited by admins at
    `/admin/grading` (`GET/PUT /api/assessment/grading-scale/`, logged in
    the activity log). Results show Grade, a per-component Breakdown,
    "Position in class: 1st of 3" and a grade key; the report card PDF
    shows the grade per subject and the same key.
  - Report card file name (12c): `report-card-<adm>-<session>-<term>.pdf`
    from both the API and the parent page.
  - Part payments (12d): "Pay the full balance" or "Pay part now" with an
    amount checked against the balance and "Balance after this payment".
  - Home (12e): Fees (balance, Pay now, unconfirmed online payments),
    latest published result, today's register and form teacher, notices.
  - Past terms (12f): term picker on Results and Attendance (enrolled
    terms, newest first; hidden with only one term).
  - Account (12g): `/parent/account` (from More and the avatar) with name,
    WhatsApp number (`GET/PATCH /api/academics/my-contact/`, number
    checked), Email/WhatsApp message switches (`Guardian.notify_email`,
    `notify_whatsapp`, respected by both senders and by fee reminders,
    which count "opted out"), and change password.
  - Smaller items (12h): school contacts and each child's form teacher on
    More; the selected child is remembered; Fees has "Only <child>" /
    "All children"; invoice status uses the bursar labels.
- Item 13, transcripts (2026-12-03):
  - Transcript PDF (13a): `assessment/transcripts.py` builds it from
    published terms only, grouped by session: each subject's 1st/2nd/3rd
    term totals, the year average of assessed terms and its grade, each
    term's average and position, and the session average. A4 WeasyPrint
    template `assessment/transcript.html` with the school header, principal
    signature, grade key, code and QR (`segno`, added to requirements).
  - Requests (13b): `TranscriptRequest` (one waiting request per child).
    Parents ask from Results ("Request a transcript": purpose, optional
    recipient). Admins see requests waiting first, with published-term count
    and fees owed as a warning, then Preview, Issue or Decline (with reason).
    The parent gets an email (`transcript_issued` / `transcript_declined`,
    respecting 12g), and the activity log records issue, decline and revoke.
  - Issued and verification (13c): `IssuedTranscript` keeps a frozen copy
    (`data`) and an 8-character code shown as `KWE-ABCD-2345`. Public
    `GET /api/assessment/transcripts/verify/<code>/` (no login, 30/min per
    IP) answers valid, revoked or not found, never scores or the revoke
    reason. Tenant page `/verify` and `/verify/<code>`. Admins can revoke.
  - Screens (13d): admin "Transcripts" (`/admin/transcripts`, Requests and
    Issued tabs); "Transcripts" card on the student profile (Preview, Issue
    transcript for walk-ins and former students, Download); parent
    "Transcript" card on Results with status and Download.
  - Not done: WhatsApp messages for transcripts (email only), fees for
    transcripts, requests without a parent account.
- Item 14, timetable (2026-12-03):
  - Bell times (14a): `BellSchedule` and `BellPeriod` (lesson or break,
    Monday to Friday); `ClassLevel.bell_schedule`, and every school starts
    with "School day" (8 lessons, break, lunch) via migration
    `academics.0015`. Admin `/admin/timetable/bells`: edit periods (no
    overlaps; a period with lessons can't be removed or become a break), add
    schedules, choose each level's schedule (blocked while the level has
    lessons this term or later). API `/api/academics/bell-schedules/`.
  - Grid and checks (14b): `TimetableSlot` (term, arm, weekday, period,
    subject; teacher read from Assignments). `/admin/timetable`: click a slot,
    pick a subject. Blocked with a plain reason: no teacher assigned, a
    break, another class's bell times, or a teacher clash by real clock
    times ("… teaches JSS1 A Mathematics 08:00–08:40 on Monday."). Warned:
    clashes from later assignment changes (red cells), lessons a week vs
    `SubjectPeriodTarget`, more than 6 lessons a day. A Teachers view shows
    lessons per day per teacher and each teacher's week.
  - Copy forward (14c): "Copy all classes / this class from <last term>" on an
    empty grid (`POST /api/academics/timetable/copy/`), listing what was
    skipped and why; the term rollover copies it too ("Timetable" checkbox,
    on by default).
  - Views (14d): teacher "My timetable" and "Today's lessons" on Home;
    parent "Timetable" (More; one day at a time on phones) and "Today's
    lessons" on Home. Teachers see only classes they teach and their own
    week; parents only their child's class.
  - PDFs (14e): A4 landscape per class, per teacher, and all classes in one
    file (`GET /api/academics/timetable/pdf/`).

---

## Suggested order

| # | Item | Size | Why first |
|---|------|------|-----------|
| 1 | Account security for staff (change/forgot password, 2FA reset) | S–M | APIs exist; staff are locked out today if they forget a password |
| 2 | School profile and branding | M | Report cards print a "Logo" placeholder |
| 3 | Fee defaulters list and reminders | M | Goes straight at fee leakage |
| 4 | Dashboard to-dos | S | Guides a new school through setup |
| 5 | Exports (CSV) | S | Schools need their data out for meetings and audits |
| 6 | Announcements to parents | M | Notifications page is only a delivery log |
| 7 | Activity log | M | Audit tables already exist |
| 8 | School calendar | M–L | Fixes attendance percentages |
| 9 | Smaller fixes on existing pages | S each | Polish |
| 10 | Bursar and finance | S–M each | Done (2026-12-02) |
| 11 | Teacher | S–M each | Done (2026-12-03) |
| 12 | Parent | S–M each | Done (2026-12-03) |
| 13 | Transcripts | L | Done (2026-12-03) |
| 14 | Timetable | L | Done (2026-12-03) |
| — | Later candidates | L | Hold until a pilot school is live |

---

## 1. Account security for staff

**Why.** The school app has no change-password page, no "Forgot password?" on
the login page, and no way to see or reset two-factor sign-in. Admins and
bursars must use 2FA, so a lost phone currently means a locked-out account.

**Already exists.**
- API: `POST /api/auth/password/change/`, `password/reset/`,
  `password/reset/confirm/`, `2fa/enroll/`, `2fa/enroll/confirm/`, `2fa/verify/`
  (`EMS-api/accounts/urls.py`).
- The platform app already has account / forgot / reset pages to copy
  (`EMS-frontend/apps/platform/src/app/account`, `forgot`, `reset`).
- Staff profile page: `apps/tenant/src/app/(staff)/profile/page.tsx` (names only).

**Scope.**
- Profile page: "Change password" section (current + new, strength rules from
  `accounts/passwords.py`).
- Login page: "Forgot password?" link → request page → reset page from the
  emailed link (tenant slug must be carried in the link).
- Profile page: 2FA status (on/off, enrolled date) and "Set up again" for the
  user's own device.
- Admin, Staff page: "Reset two-factor" for another staff member, with a
  confirmation modal. **Needs a new API endpoint** (admin-only; clears the
  member's TOTP device so they re-enrol at next sign-in; write it to an audit
  log). An admin must not be able to reset their own 2FA this way.

**Done when.** A staff member can change and reset their password and re-enrol
2FA without platform help; an admin can reset another staff member's 2FA; API
tests cover the admin-only and not-self rules.

---

## 2. School profile and branding

**Why.** Report cards show a "Logo" box (`assessment/templates/assessment/report_card.html`,
`logo_placeholder`). Schools expect their crest, address, motto and the
principal's signature on report cards, receipts and emails.

**Scope.**
- API: school profile fields (logo image, address, phone, email, motto,
  principal name, signature image). Store them in the tenant schema or on the
  `Tenant` record; images via `ImageField` with size and type limits (PNG/JPEG,
  ≤ 1 MB), served through the API rather than a public media URL.
- Admin page `/admin/school` (or a tab under Academics): edit form with image
  previews.
- Use the profile in: report card PDF header and signature line, the payment
  receipt PDF (`finance/templates/finance/receipt.html`, header shows only the
  school name today), and email templates in `communications/templates`.

**Done when.** A report card PDF shows the school's logo, name, address, motto
and principal's signature; changing the logo updates the next generated PDF.

---

## 3. Fee defaulters list and reminders

**Why.** Fee leakage is the main money problem identified in the research.
Today a bursar can see one invoice at a time but has no "who owes what" view.

**Already exists.** Invoices with paid/outstanding totals (`finance/models.py`),
email + WhatsApp services and templates (`communications/email_service.py`,
`whatsapp_service.py`, `whatsapp_templates.py`), `NotificationLog`, guardians
linked to students.

**Scope.**
- API: `GET /api/finance/defaulters/?term=&class_level=&arm=&min_balance=`
  returning one row per student with outstanding balance, last payment date,
  and guardian contacts; totals per class.
- API: `POST /api/finance/defaulters/remind/` with a list of student IDs (or the
  same filters) and channel (email, WhatsApp, both). Queue one message per
  guardian through Celery; log each in `NotificationLog`; throttle so the same
  guardian is not reminded more than once in N days (setting).
- Admin + bursar page: filters, per-class subtotals, select all / some,
  "Send reminder" with a preview of the message and the count of guardians
  who will receive it; students with no guardian contact are flagged.
- Reminder text includes the balance and a link to pay online (Paystack) for
  parents with the app.

**Done when.** A bursar can filter to "JSS2, owes more than ₦10,000", send
one reminder to every guardian in the list, and see the deliveries in the
notifications log; re-sending within the cooldown is blocked with a clear
message.

---

## 4. Dashboard to-dos

**Why.** A new school doesn't know what to set up next, and an existing one
misses things (no form teacher, results not published).

**Scope.**
- API: `GET /api/dashboard/todos/` (admin) computing checks such as:
  - current session/term missing or dates not filled in
  - classes with no form teacher; subjects with no teacher assigned
  - students not enrolled in the current term
  - classes whose results are computed but not published
  - no payment account, or payment account awaiting approval
  - fee structures missing for the current term
- Dashboard card listing each to-do with a count and a link to the page that
  fixes it; hide the card when everything is done.

**Done when.** A fresh school sees the full setup checklist; each item
disappears once fixed.

---

## 5. Exports (CSV)

**Why.** Schools need data for staff meetings, the proprietor and auditors.

**Scope.** Download buttons, admin only (bursar for finance):
- Students (with class, arm, guardian contacts) — on Students
- Invoices and payments for a term — on Invoices / Payments
- Class results and broadsheet — on Results
- Defaulters list — on the page from item 3
- Collections by date range — on the report from item 10e

Generate server-side (`StreamingHttpResponse`, `text/csv`, Excel-friendly
UTF-8 BOM), apply the same filters as the page, and log who exported what.

**Done when.** Each list has an export that opens cleanly in Excel and matches
what the page shows.

---

## 6. Announcements to parents

**Why.** The Notifications page only shows delivery history. Schools need to
send "Resumption is on Monday" or "PTA meeting Friday" to parents.

**Scope.**
- API: `Announcement` model (title, body, audience: whole school / class /
  arm, channels, sent_by, sent_at). On send, fan out to guardians through the
  existing email/WhatsApp services and `NotificationLog`.
- Admin page: compose, choose audience, preview the recipient count, confirm,
  then see per-announcement delivery stats.
- Parent app: list of announcements for their children's classes.
- WhatsApp: free-form messages need an approved template; plan the template
  name/variables with the WhatsApp provider.

**Done when.** An admin sends to "JSS1 A" and every linked guardian gets it
by the chosen channel; the parent app shows it.

---

## 7. Activity log for school admins

**Why.** Admins need to answer "who changed this grade / reversed this payment
/ made this person an admin?"

**Already exists.** `assessment.AuditLog`, `attendance.AttendanceAuditLog`,
`finance.FinanceAuditLog` (already shown on the Finance log page).

**Scope.**
- Add an audit record for membership role changes, invites and removals, and
  for rollover runs and imports (none exist today).
- API: `GET /api/audit/activity/?area=&actor=&from=&to=` merging the audit
  tables into one paged, newest-first feed.
- Admin page with area and person filters, linking each entry to the student,
  invoice or staff member.

**Done when.** A grade change, a payment reversal and a role change all
appear in one feed with who, what, when and before/after values.

---

## 8. School calendar

**Why.** Attendance percentages divide by `Term.total_school_days`, a single
number the admin types. Holidays, mid-term breaks and closures aren't modelled.

**Scope.**
- API: `CalendarEvent` (date or range, type: holiday / mid-term / closure /
  event, title). School days = weekdays between term start and end minus
  closures; replace `total_school_days` usage in
  `attendance/services.py` and `assessment/report_cards.py`, keeping the manual
  number as an override.
- Teachers can't mark attendance on a closed day.
- Admin page: month view per term with add/edit; parent app read-only view.

**Done when.** Adding a two-day holiday reduces the term's school days by two
and every attendance percentage updates.

---

## 9. Smaller fixes on existing pages

- **Payment account:** it shows "Awaiting approval" / "Configured", but once
  approved the page says "Replacing it is not available here." Add "Request a
  change", which notifies the platform operator and shows the request as pending
  (`components/finance/PaymentAccountPanel.tsx`). Check the "account number" row
  shows the masked number for older records.
- **Students list:** add a class/arm filter and paging (search exists).
  The add-student form sits above the list; move it to a modal or its own page.
- **Notifications log:** rows can stay "Queued" for weeks with no warning
  (e.g. Celery worker down). Flag anything queued for more than ~10 minutes and
  say delivery may be stuck.
- **Academics on phones:** the session table cuts off its action buttons and
  the page is one very long scroll; use stacked cards on small screens and
  tabs/sections for sessions, classes and subjects.
- **Overpayments on the Fees page:** they show on the invoice and payment
  screens, but the Fees overview has no total or list of overpaid invoices.
- **Bulk import from Excel:** CSV only today; reading `.xlsx` directly would
  need a library such as `openpyxl` (`academics/student_import.py`).

---

## 10. Bursar and finance

From the bursar walkthrough. Defaulters and reminders are item 3; change
password is item 1; the payment account fix is in item 9.

### 10a. Discounts, scholarships and waivers

**Why.** Sibling discounts, staff-child waivers and scholarships are routine in
Nigerian schools. Today the only lever is the fee structure, which changes the
fee for every student in the class.

**Scope.**
- API: a `FeeAdjustment` per student and term (type: discount / scholarship /
  waiver; fixed amount or percentage; optional single fee item; reason;
  approved_by). Applied as a negative line item when invoices are generated,
  and to an existing unpaid invoice when added later. Admin approves;
  bursar can propose.
- Invoice detail and receipt show the adjustment line; every change goes to
  the finance log.

**Done when.** A 10% sibling discount on tuition appears on the next generated
invoice, totals and balances are right, and the log shows who approved it.

### 10b. Invoice adjustments and cancellation

**Why.** An invoice billed in error (wrong class, student left) can't be fixed;
only payments can be reversed.

**Scope.**
- API: cancel an invoice with no successful payments (status `cancelled`,
  excluded from totals, kept for the trail); remove or add a single line item
  on an unpaid/partly paid invoice with a reason. Admin only, or bursar with
  admin approval. Finance log entries for each.
- UI: actions on the invoice page with a confirmation and reason.

**Done when.** A wrongly billed invoice can be cancelled and disappears from
outstanding totals and the dashboard, with a log entry.

### 10c. Warn about fees not yet billed

**Why.** A fee added after invoices were generated (e.g. "School Uniform",
all classes, ₦50,000 on the local data) is silently missing from students'
bills until someone re-runs Generate.

**Scope.** API: count active enrollments in the current term missing a line
item for each fee structure. Show it on the bursar dashboard and Fee
structures page ("School Uniform: 1 student not billed — Generate now").
Fits the dashboard to-dos in item 4.

**Done when.** Adding a fee shows the unbilled count until Generate is run.

### 10d. Overpayment credit and refunds

**Why.** Overpayments are detected and logged but nothing can be done with
them; the receipt says the school will apply or refund it.

**Scope.**
- Apply credit: move an overpayment to another unpaid invoice of the same
  student (next term or a school-wide fee) as a `credit` payment row linked to
  the source; both invoices recompute.
- Record refund: mark the overpayment refunded (cash/transfer, reference,
  reason). Paystack refunds stay manual in the Paystack dashboard for now.
- Fees page: list of invoices with unresolved overpayments.

**Done when.** An overpayment can be applied to next term's invoice or marked
refunded, and no longer shows as unresolved.

### 10e. Collections report by date range

**Why.** End-of-day reconciliation: "what came in today / this week, by cash,
transfer and Paystack", matched against the cash box and bank statement.

**Scope.** API: successful payments between two dates grouped by day and
method (and by recorder for cash), excluding reversed. Bursar page with date
pickers, totals per method, the payment list, and CSV export.

**Done when.** The bursar can print today's cash and transfer totals and they
match the ledger.

### 10f. Student fee lookup for bursars

**Why.** The bursar can't open the student profile (admin only), so answering
"what does this child owe across terms?" means scanning invoice lists.

**Scope.** Bursar route showing the finance part of the student profile
(invoices across terms, payments, receipts, balance), from a search box on
the bursar dashboard and invoice list. The API `students/{id}/profile/` is
admin-only; add a bursar-readable finance-only endpoint rather than widening it.

**Done when.** A bursar can search a name or admission number and see that
student's full fee history.

### 10g. Previous terms and arrears on the dashboard

**Why.** The collections dashboard shows only the current term; unpaid
balances from earlier terms are invisible.

**Scope.** Term picker on the dashboard (the API already takes `term`), plus
an "Arrears from earlier terms" card: outstanding total on invoices of
previous terms, linking to a filtered invoice list.

**Done when.** The bursar can see last term's collection rate and the total
still owed from earlier terms.

### 10h. Send receipts to parents

**Why.** Receipts can be downloaded, but the parent only gets the "payment
confirmed" message without the receipt.

**Scope.** Attach the PDF (email) or include the receipt number and a link to
the parent app (WhatsApp, which needs a template) in the payment-confirmed
notification (`finance/notifications.py`); a "Send to parent" button on staff
payment rows for resends.

**Done when.** After a cash payment, the guardian receives the receipt without
the bursar downloading and forwarding it.

### 10i. Smaller items

- **Bursar can't undo a mistaken receipt.** Reversal is admin-only (by design).
  Add "Request reversal" so the bursar can flag it with a reason and the admin
  approves from a list, instead of asking out of band.
- **Test bursar 2FA locally.** `REQUIRE_ADMIN_2FA` is off in local settings, so
  bursar and admin sign-in has never gone through TOTP locally; production
  forces it. Turn it on for one session and walk enrollment + login.
- **Name prompt.** Staff without a name are greeted by email on every
  dashboard; prompt once after first sign-in to add a name.
- **Paystack checks in bulk.** "Check with Paystack" is one row at a time; a
  scheduled Celery task could re-check pending checkouts older than an hour.

---

## 11. Teacher

From the teacher walkthrough (`teacher.ada`, form teacher of JSS1 A, teaches
Mathematics in JSS1 A). Change password for teachers is item 1. Already fixed
from the same walkthrough: mark validation, remark ownership, loading the
saved remark, and the Remarks save (it sent POST to a PATCH-only endpoint).

### 11a. Plain-English "recompute first" messages

**Why.** Several API errors still tell a teacher or admin to "Run POST
/api/assessment/results/recompute/ for their class first." The Remarks page
now checks first and explains, but other screens show the raw message.

**Scope.** API: reword the messages in `assessment/report_cards.py` (report
card download, remark update), `assessment/views.py` (results/broadsheet
reads) and `assessment/services.py` (publish) to e.g. "Results for JSS1 A
haven't been calculated yet. Click Recompute on the Broadsheet (or Results)
page first." Update any tests that match the old text.

**Done when.** No user-facing error names an HTTP method or URL.

### 11b. Broadsheet lists only the teacher's classes

**Why.** The teacher Broadsheet offers every class (JSS1 to SS3) from the
class catalogue. Picking a class the teacher doesn't teach just shows "No
broadsheet data". The API already refuses them, so it's only a UI fix.

**Scope.** `teacher/broadsheet/page.tsx`: build the class/arm options from
`myAssignments` (and `myClasses` once 11e lets form teachers view their whole
class); drop the `classLevels` catalogue query for teachers; pre-select when
there's only one.

**Done when.** A teacher of JSS1 A only sees JSS1 A.

### 11c. Published-results warning on Mark entry

**Why.** Published results lock scores. Remarks now says so, but Mark entry
lets a teacher fill a whole grid and only learns on submit that every cell was
refused.

**Scope.** API: include `is_published` (any published summary for the class
and term, `class_results_published` in `assessment/services.py`) in the
broadsheet payload or `my-assignments`. UI: a notice above the grid ("Results
for JSS1 A are published; ask an admin to unpublish to change marks") and
read-only cells.

**Done when.** A published class's grid is visibly locked before any typing.

### 11d. Attendance date limits

**Why.** The register's date picker accepts any date. The API already
rejects dates outside the term (`attendance/services.py`), but it accepts
future dates inside the term, so a register can be "taken" for next week.

**Scope.** API: reject dates after today (school timezone). UI: `min`/`max`
on the date input (term start to the earlier of today and term end) and a
clear message when the term hasn't started. Test both.

**Done when.** Tomorrow's register can't be saved, from the UI or the API.

### 11e. Class list for the form teacher

**Why.** Teachers have no student list at all. A form teacher needs names,
admission numbers and guardian contacts for their class.

**Scope.** API: a read-only, form-teacher-scoped list (students in their
`ClassTeacherAssignment` class/arm/term with guardian names and phones; no
fees). UI: `/teacher/class` with search; tap-to-call on phones.

**Done when.** The form teacher of JSS1 A sees JSS1 A's students and their
guardians, and nothing from other classes (API test).

### 11f. Progress on the teacher Home page

**Why.** Every assignment card just says "Assigned". Teachers can't see
what's left to do.

**Scope.** API: per assignment, students scored per component ("32 of 40,
Exam missing"); for the form class, "register not taken today" and remarks
still to write (the remarks roster already has the data). UI: progress on
each Home card with links to the right page.

**Done when.** A teacher can tell from Home what's unfinished this term.

### 11g. Whole-class remarks

**Why.** Remarks are one student at a time: pick, type, save, repeat 40
times. The roster endpoint (`GET /api/assessment/results/remarks/?term=`)
already returns the whole class with saved remarks.

**Scope.** UI: a list of the form class with a remark box per student, a
"still to write" filter and one save for all changed rows. API: optional bulk
PATCH (one transaction, per-row errors like the bulk score upsert).

**Done when.** A form teacher can write a class's remarks on one screen.

### 11h. Mark entry on phones

**Why.** Mark entry is the page teachers are most likely to use on a phone,
and it's the weakest there: only one and a half score columns fit, Exam is
off-screen, and the names scroll away with the scores. The attendance
register and broadsheet scroll sideways inside their cards the same way.

**Scope.** A sticky student-name column on the three tables; on narrow
screens, mark entry could switch to one card per student with a field per
component. Keep the decimal keypad (`inputMode="decimal"`).

**Done when.** On a 390px screen a teacher can enter all components for a
student without losing track of the row.

### 11i. Smaller items

- **Report-card preview** for the form class before publishing. The API
  already lets teachers download (`/api/assessment/report-cards/`); add a
  button per student, or one for the class.
- **Attendance history:** a month view per student showing frequent absence
  or lateness. The register is one day at a time.
- **"Marks ready for review":** a teacher marks a subject and class as done,
  so the admin knows everything is in before recomputing and publishing.
- **Faster mark entry:** paste a column copied from Excel; Enter moves down
  to the next student.

---

## 12. Parent

From the parent walkthrough (one linked child, BuildTwo Probe, JSS1 A).
Already fixed from the same walkthrough: unmarked subjects counted as 0,
the unexplained pending payment, and the 10% attendance rate. Announcements
are item 6; "Forgot password?" on the login page (item 1) covers parents too.

### 12a. Show the class, not the admission number

**Why.** The child chip at the top of every parent page and the Students page
show "BUILD2-PROBE" where the class should be; "JSS1 A" appears nowhere.

**Scope.** `lib/parent/children.tsx` sets `className` to `admission_number`.
API: add the current enrollment's class and arm to `academics/my-students`
(or a `current_class` field on the student). UI: "JSS1 A · BUILD2-PROBE" on
the chip and the Students card.

**Done when.** Every parent page shows the child's current class.

### 12b. Class size and grades on Results

**Why.** Position reads "1" with no "of 3", and there are no grade letters.
Nigerian report cards normally show a grade per subject (A1–F9 or A–F) and
the position out of the class size.

**Scope.**
- API: `class_size` on the summary (active enrollments in the class arm);
  a per-school grading scale (bands like 75–100 A1, … 0–39 F9) with a
  sensible default, applied to each assessed subject's total. Settings page
  for the admin to edit the bands.
- Parent Results page and report card: "1st of 3", a Grade column, and the
  component breakdown per subject (it is on the PDF but not the page).

**Done when.** Results and the report card show grades and "Nth of N".

### 12c. Report card file name and class spacing

**Why.** The PDF downloads as `report-card-<database id>.pdf`, and prints the
class as "JSS1A" with no space.

**Scope.** Parent Results: name the file
`report-card-<admission no>-<session>-<term>.pdf` (the admin Results page
already uses the admission number). `assessment/report_cards.py`: join class
level and arm with a space.

**Done when.** A downloaded report card is named after the child and term and
reads "JSS1 A".

### 12d. Part payments

**Why.** Paying fees in instalments is common; the pay page only offers the
full balance. The API already accepts `amount` for a single invoice
(`initialize_invoice_payment`).

**Scope.** Pay page: "Pay full balance" / "Pay part" with an amount field
(single invoice only; ≥ a school-set minimum if needed; ≤ balance). The
combined multi-invoice checkout stays full-balance.

**Done when.** A parent can pay ₦50,000 of a ₦160,000 invoice and see the
balance fall to ₦110,000 with a receipt.

### 12e. A useful parent Home page

**Why.** Home is three links. Parents open the app to answer "do I owe
anything, how is my child doing, were they in school today?"

**Scope.** Per selected child: balance due with a Pay button, latest
published result (average, position), today's attendance mark, unconfirmed
payments, and new announcements once item 6 exists. Reuses existing
endpoints (`my-invoices`, student results, attendance summary/daily).

**Done when.** A parent sees what needs attention without opening each tab.

### 12f. Past terms

**Why.** Results, report cards and attendance follow the current term only.
After the school moves to a new term, a parent can no longer open last
term's report card.

**Scope.** A term picker on Results and Attendance (terms the child was
enrolled in, newest first, current selected). Fees already lists every
invoice; add the term filter there too if the list grows.

**Done when.** A parent can open and download any published report card from
previous terms.

### 12g. Parent account page

**Why.** Parents have no profile page: no change password, phone number, or
choice of WhatsApp/email notifications.

**Scope.** `/parent/account` (linked from More and the avatar): name, phone,
change password (`POST /api/auth/password/change/` exists), notification
channel preferences (new fields on the guardian, respected by the
`communications` senders).

**Done when.** A parent can change their password and phone, and turn
WhatsApp or email messages off.

### 12h. Smaller items

- **School contacts:** school phone, email and address, plus the form
  teacher's name, on More or Home (depends on item 2, school profile).
- **Remember the selected child:** the chip resets to the first child on
  every reload; keep the choice (localStorage) for parents with several
  children.
- **Fees wording per child:** the Fees page lists every child's invoices
  while the chip selects one; either filter by the selected child with an
  "All children" option, or hide the chip on Fees.
- **Status badges:** invoice status shows the raw value ("UNPAID"); use the
  same labels as the bursar pages ("Unpaid", "Part paid", "Paid").

---

## 13. Transcripts

**Why.** Transcripts take weeks today: the school copies every report card
by hand for a university, a new school or a visa application. This is the
transcript-delay problem from the research. Every term's subject totals are
already stored (`TermResult`, `TermResultSummary`), so the transcript is
built from data, not typed.

Decided (2026-12-03): parents and admins request; per session, term scores
plus the year average; fees owed are a warning, not a block; each issued
transcript carries a code and QR checked on a public page.

### 13a. Transcript data and PDF

**Scope.** `assessment/transcripts.py` builds the transcript for a student
from **published** terms only, grouped by session, oldest first:
- Per session: class (from the enrollment), and per subject the 1st, 2nd and
  3rd term totals ("—" when not taken or not assessed), the year average of
  the assessed terms, and its grade from the school's grading scale (12b).
- Per term: overall average and position ("1st of 32").
- Header: school name, logo, address (item 2), student name, admission
  number, date of birth, gender, dates of first and last enrollment.
- Footer: issue date, principal's name and signature line (Kalam), the
  verification code (JetBrains Mono) and a QR code to the verify page, the
  grade key, "Only published terms are shown."
- WeasyPrint template `assessment/transcript.html`, A4 portrait, one session
  per block, page breaks between blocks when needed. QR from a small library
  (`segno`, pure Python, no Pillow needed for SVG).

**Done when.** A student with three sessions renders a correct PDF, an
unpublished term is left out, and a subject taken in only two terms
averages over those two.

### 13b. Requests and approval

**Scope.** Model `TranscriptRequest` (tenant schema): student, requested_by
(user), purpose (free text, e.g. "University of Lagos admission"),
recipient (optional free text), status (`pending`, `issued`, `declined`),
decided_by, decided_at, decline_reason, created_at.

- Parent: `POST /api/assessment/transcripts/requests/` for a linked child;
  one open request per child at a time. List their own requests.
- Admin: list all requests (pending first), with the student's fee balance
  across all terms ("Owes ₦45,000" warning, not a block); **Issue** or
  **Decline** with a reason. Admins can also issue directly for any student,
  including withdrawn and graduated ones, with no parent request.
- Issuing creates an `IssuedTranscript` (13c) and notifies the parent by
  email/WhatsApp (respecting 12g preferences); declining notifies with the
  reason. Both go in the activity log.
- Bursars and teachers have no access.

**Done when.** A parent requests, the admin sees the fee warning and issues,
the parent downloads the PDF; a declined request shows the reason.

### 13c. Issued transcripts and verification

**Scope.** Model `IssuedTranscript`: request (nullable for direct issues),
student, code (unique, 8 characters, unambiguous alphabet, shown as
`KWE-7H3K-Q9MD`), sessions covered (text, e.g. "2024/2025–2026/2027"),
issued_by, issued_at, revoked_at, revoke_reason, and a stored snapshot of
the transcript data (JSON) so later grade changes do not alter an issued
transcript. The PDF is re-rendered from the snapshot on download.

- Public `GET /api/assessment/transcripts/verify/<code>/` (no login; tenant
  from `X-Tenant-Slug` as everywhere): returns school name, student name,
  admission number, sessions covered, issue date and valid/revoked. Never
  scores. Throttled (e.g. 30/min per IP) and the same "not found" answer for
  bad codes.
- Tenant app public page `/verify/<code>` (and `/verify` with a code box),
  Paper Brutalism high-intensity like auth pages: "Valid transcript" or
  "This transcript was revoked on …" or "No transcript with that code".
- Admin can **Revoke** an issued transcript with a reason.

**Done when.** The QR on a printed transcript opens the verify page and shows
"Valid"; after revoking it shows "Revoked"; a made-up code shows "not found"
and returns no student data.

### 13d. Screens

- **Admin:** "Transcripts" in the nav (`/admin/transcripts`): Requests tab
  (pending first, fee warning, Preview PDF, Issue, Decline) and Issued tab
  (code, student, date, Download, Revoke). "Issue transcript" on the student
  profile page.
- **Parent:** on Results, "Request a transcript" (purpose, optional
  recipient); a list of their requests with status and Download when issued.
- Notifications: new templates `transcript_issued` and `transcript_declined`
  (email now; WhatsApp template names to submit to Meta listed in the
  closing note).

**Not in this item:** charging a fee for transcripts, requests from former
students without a parent account, sending the PDF straight to a
university.

---

## 14. Timetable

**Why.** Schools build the timetable on paper or in Excel, and clashes (one
teacher in two rooms at once) are found on Monday morning. Teachers and
parents ask the office for copies. Each term already records which teacher
takes which subject in each class (`ClassSubjectAssignment`), so a slot only
needs a subject; the teacher comes from that.

Decided (2026-12-03): bell times per class level; a timetable per term,
copied forward; clashes blocked, load problems warned; teachers see their
week, parents see their child's class, and both print as PDF.

### 14a. Bell schedules per class level

**Scope.** `BellSchedule` (name, e.g. "Junior secondary") with ordered
`BellPeriod` rows: label ("1st", "Break", "Assembly"), start and end time,
and kind (`lesson` or `break`). Days are Monday to Friday, the same periods
each day. Each class level points to one schedule (`ClassLevel.bell_schedule`,
nullable). A new school gets one schedule, "School day", for every level.

- Admin page `/admin/timetable/bells`: create schedules, add, reorder, edit
  and remove periods, choose which class levels use each one.
- Checks: start before end; periods in a schedule don't overlap. A period
  that has lessons placed in any term can't be removed (say how many), and
  changing its times warns that every term's timetable moves with it.

**Done when.** JSS and SSS can run different bell times, and every class
level shows which schedule it follows.

### 14b. Timetable grid and clash checks

**Scope.** `TimetableSlot` (tenant schema): term, class level, arm, weekday
(1–5), bell period, subject. Unique per (term, arm, weekday, period). The
teacher is read from `ClassSubjectAssignment` at display time, so changing an
assignment updates the timetable.

- Admin page `/admin/timetable`: pick term and class (arm). Grid of weekdays
  by the class level's periods (break rows shaded, not editable). Click a
  cell, pick a subject from those assigned to this class this term (subject
  and teacher shown), or clear it.
- **Blocked** (400 with a plain reason): the subject has no teacher assigned
  for this class this term; the teacher already teaches another class at an
  overlapping time that day ("Mr Eze teaches JSS2 B Mathematics 9:20–10:00
  on Tuesday"). Overlap uses real times, so it works across different bell
  schedules. Teachers' assignment changes that create a clash later are
  shown on the grid in red (not blocked retroactively).
- **Warned** (shown beside the grid): a subject's periods per week against
  its target (`SubjectPeriodTarget`: class level, subject, periods per week,
  set on the same page); a teacher with more than 6 lessons in one day.
- A "Teachers" view of the same term: each teacher's week, to spot gaps and
  overloads.

**Done when.** The admin builds a full week for a class; placing a teacher
in two places at once is refused with who and where; per-subject counts and
targets show.

### 14c. Copy forward

**Scope.** "Copy from last term" on an empty term's grid (all classes at
once, or one class); slots whose subject has no teacher in the new term are
skipped and listed. The term rollover (`academics/rollover.py`, which already
copies subject assignments) copies the timetable too, as a checkbox on the
rollover page, default on.

**Done when.** A new term starts with last term's timetable in two clicks,
and anything that couldn't be copied is named.

### 14d. Teacher and parent views

- Teacher: "My timetable" (`/teacher/timetable`), their week across all
  classes, today's column highlighted; "Today" on the teacher Home page
  lists the day's lessons with class and time.
- Parent: "Timetable" for the selected child's class this term
  (`/parent/timetable`, in More and the bottom bar on phones if space
  allows); today's lessons on parent Home.
- API: `GET /api/academics/timetable/?term=&arm=` (admin; teacher for a class
  they teach or form-teach; parent for a linked child's class),
  `GET /api/academics/timetable/teacher/?term=` (the teacher's own, or any
  teacher for admins).

**Done when.** A teacher sees only their week; a parent sees only their
child's class; nobody else's timetable is reachable by changing an id.

### 14e. Printable PDFs

**Scope.** A4 landscape WeasyPrint PDF: one per class ("JSS1 A timetable,
2026/2027 2nd term") and one per teacher, with the school header. Admin can
download all classes as one PDF (a page per class) for the notice board.
Teachers download their own; parents their child's class.

**Done when.** Each PDF fits one page for an 8-period day.

**Not in this item:** automatic timetable generation, rooms and room clashes,
different periods on different weekdays (e.g. short Friday), substitutions
and cover for absent teachers.

---

## Later candidates

Hold until a pilot school is using the app (the "narrow wedge" principle):

- **Student ID cards:** printable cards with photo and admission number.

---

## Housekeeping (not features)

- The `security/audit-fixes` branch has two pushed commits plus uncommitted
  work since then (staff names, rollover, import, profile, finance/results
  screens, receipts, Check with Paystack, arm billing, dashboard layout,
  mark validation, form-teacher remarks, missing marks, parent payment check,
  attendance rate).
  Commit it, and open the PR when ready. Migrations `finance.0007`,
  `finance.0008` and `assessment.0005` come with it.
- `CLAUDE.md` "Current state" still says Phase 5 (notifications) is not built,
  but `communications/` has the email/WhatsApp services and `NotificationLog`.
  Bring it up to date.
