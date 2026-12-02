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
| 10 | Bursar and finance | S–M each | From the bursar walkthrough; 10a–10c first |
| 11 | Teacher | S–M each | From the teacher walkthrough; 11a–11d first (small fixes) |
| 12 | Parent | S–M each | From the parent walkthrough; 12a–12c first (small fixes) |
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

## Later candidates

Hold until a pilot school is using the app (the "narrow wedge" principle):

- **Transcripts:** multi-year academic transcripts as PDF, with a request and
  approval flow (the transcript-delay problem from the research).
- **Timetable:** periods, subjects and teachers per arm, with clash checks.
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
