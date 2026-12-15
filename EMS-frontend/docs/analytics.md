# Analytics events

Kowe sends product events, errors and masked session replay to one PostHog EU
project. Decisions, setup and history are in
`EMS-api/EMS-PostHog-Playbook.md` (D1–D12); env vars and how to turn it off are
in `EMS-api/DEPLOYMENT.md` ("PostHog").

Every event carries `environment` (`development`, `staging`, `production`) and
`release`. Events inside a school carry the `school` group (key = tenant slug).
Platform-app and marketing events carry none. Platform operators and the
`testacademy` demo school are `is_internal` and filtered out as test accounts.

## The rule: no child data (D8)

Events describe what a school did, never which child it was about. Never put a
student's name, admission number, score, grade, remark or per-child
attendance into an event. The same goes for guardian phone numbers or emails,
linking codes, invite tokens and transcript verification codes. Counts, class
level names, term ids, ids of school-level objects, and payment amount and
gateway are fine. Autocapture already sends no element text or attributes, and
URLs are scrubbed to an allowlist of query params before they leave the browser
(`scrubUrl` in `apps/tenant/src/lib/analytics.ts`). An event property that
holds data about a child is a bug, even if PostHog masks it later.

## Server events (API)

Sent from `EMS-api` through `config/analytics.py`, only after the database
transaction commits. `distinct_id` is the acting user's id. Events without a
person (Celery, Paystack webhook with no parent) use `school:<slug>` and create
no person. `role` is the actor's role in that school, when there is one.
These are not affected by the "Help improve Kowe" opt-out: they record school
operations, not browsing.

| Event | Properties | Fires from |
|---|---|---|
| `school_provisioned` | `slug` | `platform_admin/services.py`, `provision_tenant` (also identifies the `school` group) |
| `staff_invite_accepted` | `role` | `memberships/views.py`, `StaffInviteAcceptView` |
| `parent_signed_up` | `linked_count` | `memberships/views.py`, `ParentSignupConfirmView` |
| `students_linked` | `count` | `academics/serializers.py`, `redeem_codes_for_parent` (signup with codes) and `LinkingCodeRedeemSerializer.save` (one code, `count: 1`) |
| `invoices_generated` | `term_id`, `invoice_count`, `scope` (`all` / `class`) | `finance/views.py`, `InvoiceGenerateView` |
| `payment_succeeded` | `gateway`, `method`, `amount_ngn`, `is_partial` | `finance/signals.py`, `_capture_payment_succeeded` (not for credit applied from overpayment) |
| `payment_reversed` | `amount_ngn` | `finance/services.py`, `reverse_manual_payment` |
| `results_published` | `class_level`, `term_id`, `newly_published_count` | `assessment/services.py`, `publish_class_term_results` |
| `attendance_marked` | `date`, `record_count`, `changed_count` | `attendance/views.py`, `bulk_upsert` |
| `transcript_issued` | `from_request` | `assessment/transcripts.py`, `issue_transcript` |
| `report_card_generated` | `count`, `failed_count` (school, no person) | `documents/tasks.py`, `generate_report_cards` |
| `parent_invites_sent` | `whatsapp_count`, `email_count`, `student_count` | `communications/parent_invites.py`, `queue_invites` (one per send) |

API errors go to PostHog error tracking: unhandled request exceptions, final
Celery task failures, and `logger.exception(...)` records
(`PostHogErrorHandler`).

## Browser events (tenant app)

Sent with `track()` from `apps/tenant/src/lib/analytics.ts`. Pageviews,
autocapture (masked) and replay come from the SDK itself.

| Event | Properties | Fires from |
|---|---|---|
| `report_card_downloaded` | `as_role` (`parent` / `staff`) | `lib/api/assessment.ts`, `reportCardPdf` |
| `receipt_downloaded` | `as_role` | `lib/api/finance.ts`, `receiptPdf` |
| `fee_payment_started` | `invoice_count`, `amount_ngn` | `app/(parent)/parent/fees/pay/page.tsx`, before the Paystack redirect (`trackCheckoutStarted`) |
| `fee_payment_abandoned` | `invoice_count` | `app/(parent)/parent/fees/result/page.tsx`, when Paystack returns without a payment (`trackCheckoutReturned`). Success is the server's `payment_succeeded`. |
| `setup_step_opened` | `step` | `app/(staff)/admin/setup/page.tsx` |
| `parent_invite_preview_opened` | `channel` (`email`, `whatsapp`, `email+whatsapp`, …) | `app/(staff)/admin/setup/parents/page.tsx` |
| `login_failed` | `reason` (`credentials`, `locked`, `other`) | `app/(auth)/login/page.tsx` |
| `twofa_failed` | none | `app/(auth)/2fa/verify/page.tsx` |

Browser errors: unhandled exceptions (SDK), the `error.tsx` / `global-error.tsx`
boundaries, and React Query failures with status 500+ or no response
(`components/providers.tsx`, `source: 'client'`).

The platform app sends pageviews, autocapture, replay and errors, but no
custom events.

Both apps call `identifyFromMe` with every `/api/auth/me/` payload: login,
session restore, and a profile update. The person properties are
`first_name`, `email` (the account email), `is_platform_admin` and
`is_internal`. `role` stays a super property. An opted-out browser sends
none of this. `$rageclick` is on in each app (`rageclick: true` in
`instrumentation-client.ts`, posthog-js 1.458.5): three clicks within a
second and 30 pixels, from the autocapture click handler.

## Marketing site (kowe.app)

Anonymous web analytics only: no identify, no replay. `/ingest` is proxied by
`apps/marketing/src/worker.ts`.

| Event | Properties | Fires from |
|---|---|---|
| `waitlist_cta_clicked` | `location` (`nav`, `hero`) | "Join the waitlist" links in `apps/marketing/src/app/page.tsx` |
| `whatsapp_cta_clicked` | `location` (`footer`, `waitlist`) | WhatsApp links in the same file |

Links carry `data-ph-event` and `data-ph-location`; one click listener in
`apps/marketing/src/instrumentation-client.ts` sends them.

## Adding an event

1. Ask whether a pageview, autocapture or an existing event already answers
   the question. Add an event only for something those can't see (a server
   outcome, a failure reason, a count).
2. Name it `object_verb` in the past tense, snake_case
   (`results_published`, not `PublishResults`).
3. Check every property against the rule above. Prefer counts and ids of
   school-level objects.
4. **Server:** call `analytics.capture_actor_on_commit(event, actor=...,
   properties={...}, request=request)` where the change is saved, so a
   rolled-back transaction sends nothing. Test it with
   `config.analytics_testing.AnalyticsCaptureMixin` (`assert_event`, inside
   `captureOnCommitCallbacks(execute=True)`).
5. **Browser:** call `track(event, properties)` from
   `lib/analytics.ts`. It is a no-op when PostHog is off and never throws.
   On the marketing site, add `data-ph-event` / `data-ph-location` to the
   link instead.
6. Add a row to the right table in this file.
