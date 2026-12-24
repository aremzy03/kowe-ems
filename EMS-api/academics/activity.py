"""
Admin activity log: one newest-first feed over every audit table.

``GET /api/audit/activity/?area=&actor=&from=&to=&include_first=&before=``
(school admin only).

Sources, by ``area``:

- ``grades``      assessment.AuditLog            score changes
- ``attendance``  attendance.AttendanceAuditLog  register changes
- ``finance``     finance.FinanceAuditLog        payments, reversals, fees, bank account
- ``staff``       memberships.MembershipAuditLog roles, access, invites, two-factor
- ``school``      academics.ActivityLog          rollover, import, results publishing
- ``messages``    communications.Announcement    announcements sent
- ``downloads``   academics.DataExportLog        CSV exports

Score and attendance tables also record the first time a mark is entered.
Those are hidden unless ``include_first=true``, so the feed shows changes.

Paging is a time cursor: each response's ``next`` is passed back as
``before`` and the feed continues from there. Each source returns at most
one page of rows older than the cursor; the merged list is cut to a page.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from memberships.permissions import IsSchoolAdmin

PAGE_SIZE = 50
AREAS = ('grades', 'attendance', 'finance', 'staff', 'school', 'messages', 'downloads')


def _n(count, word, plural=None):
    count = int(count or 0)
    return f'{count} {word if count == 1 else (plural or word + "s")}'


def _person(user):
    if user is None:
        return None
    # get_full_name() falls back to the email; the page shows the email itself.
    name = f'{user.first_name} {user.last_name}'.strip()
    if user.erased_at:
        return {'id': str(user.pk), 'name': name or 'Deleted account', 'email': ''}
    return {'id': str(user.pk), 'name': name, 'email': user.email}


def _student_name(student):
    return f'{student.first_name} {student.last_name}'.strip()


def _entry(*, area, key, at, action, label, actor, summary, before=None, after=None, link=None):
    return {
        'id': f'{area}:{key}',
        'area': area,
        'action': action,
        'action_label': label,
        'actor': _person(actor),
        'at': at,
        'summary': summary,
        'before': before,
        'after': after,
        'link': link,
    }


def _window(qs, field, f):
    """Apply actor / date / cursor filters common to every source."""
    if f['actor']:
        qs = qs.filter(**{f"{f['actor_field']}_id": f['actor']})
    if f['from']:
        qs = qs.filter(**{f'{field}__gte': f['from']})
    if f['to']:
        qs = qs.filter(**{f'{field}__lt': f['to']})
    if f['before']:
        qs = qs.filter(**{f'{field}__lt': f['before']})
    return qs.order_by(f'-{field}')[: f['limit']]


# --- sources -----------------------------------------------------------------


def _grades(f):
    from assessment.models import AuditLog

    qs = AuditLog.objects.select_related(
        'student', 'assessment_component__subject', 'assessment_component__term__session',
        'changed_by',
    )
    if not f['include_first']:
        qs = qs.exclude(old_value__isnull=True)
    for row in _window(qs, 'timestamp', {**f, 'actor_field': 'changed_by'}):
        comp = row.assessment_component
        first = row.old_value is None
        yield _entry(
            area='grades', key=row.pk, at=row.timestamp,
            action='score_entered' if first else 'score_changed',
            label='Score entered' if first else 'Score changed',
            actor=row.changed_by,
            summary=(
                f'{comp.subject.name} {comp.name} for {_student_name(row.student)} '
                f'({comp.term.session.name} {comp.term.name} term)'
            ),
            before=None if first else str(row.old_value),
            after=str(row.new_value),
            link={'href': f'/admin/students/{row.student_id}', 'label': _student_name(row.student)},
        )


def _attendance(f):
    from attendance.models import AttendanceAuditLog, DailyAttendance

    labels = dict(DailyAttendance.Status.choices)
    qs = AttendanceAuditLog.objects.select_related('student', 'changed_by')
    if not f['include_first']:
        qs = qs.exclude(old_status__isnull=True)
    for row in _window(qs, 'timestamp', {**f, 'actor_field': 'changed_by'}):
        first = row.old_status is None
        yield _entry(
            area='attendance', key=row.pk, at=row.timestamp,
            action='attendance_marked' if first else 'attendance_changed',
            label='Attendance marked' if first else 'Attendance changed',
            actor=row.changed_by,
            summary=f'{_student_name(row.student)} on {row.date:%a %d %b %Y}',
            before=None if first else labels.get(row.old_status, row.old_status),
            after=labels.get(row.new_status, row.new_status),
            link={'href': f'/admin/students/{row.student_id}', 'label': _student_name(row.student)},
        )


def _naira(value):
    if value in (None, ''):
        return None
    from communications.email_service import format_naira

    return format_naira(value)


def _finance_summary(row):
    d = row.details or {}
    a = row.action
    if a in ('manual_payment_recorded', 'payment_reversed', 'overpayment_detected', 'gateway_checked'):
        bits = [_naira(row.amount), d.get('reference'), d.get('method')]
        if d.get('reason'):
            bits.append(f'“{d["reason"]}”')
        if d.get('outcome'):
            bits.append(f'outcome: {d["outcome"]}')
        return ' · '.join(b for b in bits if b)
    if a.startswith('fee_structure_'):
        return d.get('name') or 'Fee'
    if a.startswith('payment_account_'):
        bits = [d.get('account_name'), d.get('bank_name'), d.get('account')]
        if d.get('reason'):
            bits.append(f'“{d["reason"]}”')
        return ' · '.join(b for b in bits if b)
    if a == 'reminders_sent':
        return f'{_n(d.get("messages"), "message")} to {_n(d.get("guardians"), "guardian")} by {d.get("channel", "email")}'
    return ''


def _finance(f):
    from finance.models import FinanceAuditLog

    labels = dict(FinanceAuditLog.Action.choices)
    # Downloads are listed under "downloads" from DataExportLog.
    qs = FinanceAuditLog.objects.select_related('actor').exclude(
        action=FinanceAuditLog.Action.DATA_EXPORTED,
    )
    for row in _window(qs, 'created_at', {**f, 'actor_field': 'actor'}):
        d = row.details or {}
        before = after = None
        if row.action == FinanceAuditLog.Action.FEE_STRUCTURE_UPDATED:
            before, after = _naira(d.get('previous_amount')), _naira(row.amount)
        elif row.action == FinanceAuditLog.Action.PAYMENT_REVERSED:
            before, after = 'Paid', 'Reversed'
        link = None
        if row.invoice_id:
            link = {'href': f'/admin/finance/invoices/{row.invoice_id}', 'label': 'Invoice'}
        elif row.action.startswith('fee_structure_'):
            link = {'href': '/admin/fee-structures', 'label': 'Fee structures'}
        elif row.action.startswith('payment_account_'):
            link = {'href': '/admin/payment-account', 'label': 'Payment account'}
        elif row.action == FinanceAuditLog.Action.REMINDERS_SENT:
            link = {'href': '/admin/finance/owed', 'label': 'Fees owed'}
        yield _entry(
            area='finance', key=row.pk, at=row.created_at, action=row.action,
            label=labels.get(row.action, row.action), actor=row.actor,
            summary=_finance_summary(row), before=before, after=after, link=link,
        )


def _staff(f):
    from memberships.models import MembershipAuditLog, SchoolMembership

    labels = dict(MembershipAuditLog.Action.choices)
    roles = dict(SchoolMembership.Role.choices)
    qs = MembershipAuditLog.objects.select_related('actor')
    for row in _window(qs, 'created_at', {**f, 'actor_field': 'actor'}):
        d = row.details or {}
        before = after = None
        if row.action == MembershipAuditLog.Action.ROLE_CHANGED:
            before, after = roles.get(d.get('before'), d.get('before')), roles.get(d.get('after'), d.get('after'))
        elif row.action == MembershipAuditLog.Action.DEACTIVATED:
            before, after = 'Active', 'Removed'
        elif row.action == MembershipAuditLog.Action.REACTIVATED:
            before, after = 'Removed', 'Active'
        role = roles.get(d.get('role')) if d.get('role') else None
        summary = row.target_email + (f' ({role})' if role and not before else '')
        if row.action == MembershipAuditLog.Action.STAFF_IMPORTED:
            summary = (
                f"{d.get('invited', 0)} invited, {d.get('assigned', 0)} given classes"
                + (f" ({d['file_name']})" if d.get('file_name') else '')
            )
        if row.action == MembershipAuditLog.Action.ACCOUNT_DELETED:
            summary = f"{d.get('name') or 'Someone'} ({role or 'Member'})"
        if d.get('skipped'):
            summary += " · couldn't assign: " + ', '.join(d['skipped'])
        yield _entry(
            area='staff', key=row.pk, at=row.created_at, action=row.action,
            label=labels.get(row.action, row.action), actor=row.actor,
            summary=summary, before=before, after=after,
            link={'href': '/admin/staff', 'label': 'Staff'},
        )


def _term_text(term):
    if not term:
        return ''
    return f"{term.get('session', '')} {term.get('name', '')} term".strip()


def _school(f):
    from academics.models import ActivityLog

    labels = dict(ActivityLog.Action.choices)
    qs = ActivityLog.objects.select_related('actor')
    for row in _window(qs, 'created_at', {**f, 'actor_field': 'actor'}):
        d = row.details or {}
        before = after = None
        link = None
        if row.action in (ActivityLog.Action.ROLLOVER_RUN, ActivityLog.Action.PROMOTION_RUN):
            totals = d.get('totals', {})
            summary = (
                f"{totals.get('enroll', 0)} placed, {totals.get('graduate', 0)} graduated, "
                f"{totals.get('withdraw', 0)} withdrawn"
            )
            before, after = _term_text(d.get('source_term')), _term_text(d.get('target_term'))
            link = {'href': '/admin/rollover', 'label': 'Rollover'}
        elif row.action == ActivityLog.Action.STUDENTS_IMPORTED:
            summary = f"{_n(d.get('created'), 'student')} from {d.get('file_name') or 'a CSV file'}"
            if d.get('skipped_rows'):
                summary += f" ({_n(d['skipped_rows'], 'row')} skipped)"
            link = {'href': '/admin/students', 'label': 'Students'}
        elif row.action in (
            ActivityLog.Action.CALENDAR_ADDED,
            ActivityLog.Action.CALENDAR_CHANGED,
            ActivityLog.Action.CALENDAR_REMOVED,
        ):
            start, end = d.get('start_date', ''), d.get('end_date', '')
            dates = start if start == end else f'{start} to {end}'
            summary = f"{d.get('title', '')} ({d.get('kind', '')}), {dates}"
            if d.get('before'):
                before, after = d['before'].replace('–', ' to '), dates
            link = {'href': '/admin/calendar', 'label': 'Calendar'}
        elif row.action in (
            ActivityLog.Action.TRANSCRIPT_ISSUED,
            ActivityLog.Action.TRANSCRIPT_DECLINED,
            ActivityLog.Action.TRANSCRIPT_REVOKED,
        ):
            who = f"{d.get('student', '')} ({d.get('admission_number', '')})"
            if row.action == ActivityLog.Action.TRANSCRIPT_ISSUED:
                summary = f"{who}, {d.get('sessions', '')}, code {d.get('code', '')}"
                if d.get('purpose'):
                    summary += f" for “{d['purpose']}”"
            elif row.action == ActivityLog.Action.TRANSCRIPT_REVOKED:
                summary = f"{who}, code {d.get('code', '')}: {d.get('reason', '')}"
            else:
                summary = f"{who}: {d.get('reason', '')}"
            link = {'href': '/admin/transcripts', 'label': 'Transcripts'}
        elif row.action == ActivityLog.Action.STUDENT_DELETED:
            summary = f"Admission number {d.get('admission_number', '')}"
            if d.get('payment_records_kept'):
                summary += ', payment records kept'
            link = {'href': '/admin/students', 'label': 'Students'}
        elif row.action == ActivityLog.Action.RECORDS_DELETED:
            summary = f"{d.get('what', '')}, {d.get('scope', '')} ({_n(d.get('count'), 'record')})"
        elif row.action == ActivityLog.Action.REPORT_CARDS_REGENERATED:
            summary = f"{d.get('class_label', '')}, {d.get('term_label', '')} ({_n(d.get('students'), 'student')})"
            link = {'href': '/admin/results', 'label': 'Results'}
        else:
            summary = f"{d.get('class_label', '')}, {d.get('term_label', '')} ({_n(d.get('students'), 'student')})"
            published = row.action == ActivityLog.Action.RESULTS_PUBLISHED
            before, after = ('Hidden', 'Visible to parents') if published else ('Visible to parents', 'Hidden')
            link = {'href': '/admin/results', 'label': 'Results'}
        yield _entry(
            area='school', key=row.pk, at=row.created_at, action=row.action,
            label=labels.get(row.action, row.action), actor=row.actor,
            summary=summary, before=before, after=after, link=link,
        )


def _messages(f):
    from communications.models import Announcement

    channels = dict(Announcement.Channels.choices)
    qs = Announcement.objects.select_related('sent_by', 'class_level', 'arm__class_level')
    for row in _window(qs, 'sent_at', {**f, 'actor_field': 'sent_by'}):
        yield _entry(
            area='messages', key=row.pk, at=row.sent_at, action='announcement_sent',
            label='Announcement sent', actor=row.sent_by,
            summary=(
                f'“{row.title}” to {row.audience_label} '
                f'({_n(row.recipient_count, "guardian")}, {channels.get(row.channels, row.channels).lower()})'
            ),
            link={'href': '/admin/announcements', 'label': 'Announcements'},
        )


def _downloads(f):
    from academics.models import DataExportLog

    kinds = dict(DataExportLog.Kind.choices)
    qs = DataExportLog.objects.select_related('actor')
    for row in _window(qs, 'created_at', {**f, 'actor_field': 'actor'}):
        yield _entry(
            area='downloads', key=row.pk, at=row.created_at, action='data_exported',
            label='List downloaded', actor=row.actor,
            summary=f'{kinds.get(row.kind, row.kind)} ({_n(row.row_count, "row")})',
        )


SOURCES = {
    'grades': _grades,
    'attendance': _attendance,
    'finance': _finance,
    'staff': _staff,
    'school': _school,
    'messages': _messages,
    'downloads': _downloads,
}


# --- view --------------------------------------------------------------------


def _day_start(value):
    return timezone.make_aware(datetime.combine(value, time.min))


class ActivityFeedView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        p = request.query_params
        errors = {}

        area = (p.get('area') or '').strip()
        if area and area not in AREAS:
            errors['area'] = [f'Choose one of: {", ".join(AREAS)}.']

        actor = (p.get('actor') or '').strip() or None
        if actor:
            import uuid

            try:
                actor = uuid.UUID(actor)
            except ValueError:
                errors['actor'] = ['Unknown person.']

        date_from = date_to = None
        if p.get('from'):
            parsed = parse_date(p['from'])
            if parsed is None:
                errors['from'] = ['Use a date like 2026-12-01.']
            else:
                date_from = _day_start(parsed)
        if p.get('to'):
            parsed = parse_date(p['to'])
            if parsed is None:
                errors['to'] = ['Use a date like 2026-12-31.']
            else:
                date_to = _day_start(parsed + timedelta(days=1))  # whole "to" day

        before = None
        if p.get('before'):
            try:
                before = parse_datetime(p['before'])
            except (ValueError, DjangoValidationError):
                before = None
            if before is None:
                errors['before'] = ['Invalid cursor.']
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        filters = {
            'actor': actor,
            'from': date_from,
            'to': date_to,
            'before': before,
            'include_first': str(p.get('include_first', '')).lower() in ('1', 'true', 'yes'),
            'limit': PAGE_SIZE + 1,
        }
        entries = []
        for name in ([area] if area else AREAS):
            entries.extend(SOURCES[name](filters))
        entries.sort(key=lambda e: e['at'], reverse=True)
        page = entries[:PAGE_SIZE]
        more = len(entries) > PAGE_SIZE
        return Response({
            'results': page,
            'next': page[-1]['at'].isoformat() if more and page else None,
        })
