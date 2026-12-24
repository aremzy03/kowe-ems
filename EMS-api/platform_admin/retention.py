"""
The nightly clean-up behind "How long we keep it" in the privacy policy.

Each period here is a promise in PRIVACY_POLICY.md and DATA_PROCESSING_MAP.md
(section 5): change them together. Attendance, remarks and parent contacts
are not here on purpose: the school decides about those
(academics/records_deletion.py).

Steps are independent. One that fails is logged and the rest still run.
``manage.py run_retention --dry-run`` counts without deleting.
"""

import logging
from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context

logger = logging.getLogger(__name__)

HISTORY = timedelta(days=730)       # staff, access and activity: 2 years
MESSAGES = timedelta(days=365)      # messages and invites: 1 year
WEBHOOKS = timedelta(days=90)       # raw Paystack notices
REMINDER = timedelta(days=7)        # before a leaving school is deleted


def _purge(querysets, dry_run) -> dict:
    counts = {}
    for name, queryset in querysets.items():
        count = queryset.count()
        if count:
            counts[name] = count
            if not dry_run:
                queryset.delete()
    return counts


def _shared_records(now, dry_run):
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    from platform_admin.models import PlatformAuditLog, WebhookLog

    with schema_context(get_public_schema_name()):
        return _purge({
            'webhooks': WebhookLog.objects.filter(received_at__lt=now - WEBHOOKS),
            # A deleted school's entry waits until its files are gone.
            'platform_history': PlatformAuditLog.objects.filter(
                created_at__lt=now - HISTORY,
            ).exclude(details__files='waiting'),
            'django_admin_history': LogEntry.objects.filter(action_time__lt=now - HISTORY),
            'expired_sessions': OutstandingToken.objects.filter(expires_at__lt=now),
        }, dry_run)


def _school_records(now, dry_run):
    """Runs in one school's schema."""
    from academics.models import ActivityLog, DataExportLog
    from assessment.models import AuditLog
    from attendance.models import AttendanceAuditLog
    from communications.models import NotificationLog, ParentInvite
    from finance.retention import purge_old_finance
    from memberships.models import MembershipAuditLog, StaffInvite

    history, messages = now - HISTORY, now - MESSAGES
    with transaction.atomic():
        counts = _purge({
            'staff_history': MembershipAuditLog.objects.filter(created_at__lt=history),
            'activity': ActivityLog.objects.filter(created_at__lt=history),
            'downloads': DataExportLog.objects.filter(created_at__lt=history),
            'score_history': AuditLog.objects.filter(timestamp__lt=history),
            'attendance_history': AttendanceAuditLog.objects.filter(timestamp__lt=history),
            'messages': NotificationLog.objects.filter(created_at__lt=messages),
            'parent_invites': ParentInvite.objects.filter(created_at__lt=messages),
            'staff_invites': StaffInvite.objects.filter(
                created_at__lt=messages, expires_at__lt=messages,
            ),
        }, dry_run)
        finance = purge_old_finance(now=now, dry_run=dry_run)
    counts.update({name: count for name, count in finance.items() if count})
    return counts


def _leaving_schools(now, dry_run):
    """Delete schools whose day has come; remind the ones a week away."""
    from platform_admin.models import PlatformAuditLog, Tenant
    from platform_admin.services import (
        drop_tenant,
        email_deletion_notice,
        queue_school_file_deletion,
    )

    today = timezone.localdate(now)
    counts = {}
    with schema_context(get_public_schema_name()):
        schools = Tenant.objects.exclude(schema_name=get_public_schema_name())
        due = list(schools.filter(deletion_due_on__lte=today))
        if due:
            counts['schools'] = [tenant.schema_name for tenant in due]
        if dry_run:
            return counts
        # Files left behind by an earlier deletion. Before today's, which
        # queue their own.
        for entry in PlatformAuditLog.objects.filter(
            action=PlatformAuditLog.Action.DELETED, details__files='waiting',
        ):
            queue_school_file_deletion(entry.pk)
        for tenant in schools.filter(deletion_due_on=today + REMINDER):
            email_deletion_notice(tenant)
        failed = []
        for tenant in due:
            try:
                drop_tenant(tenant)
            except Exception:
                logger.exception('Could not delete leaving school %s', tenant.schema_name)
                failed.append(tenant.schema_name)
        if failed:
            counts['schools_failed'] = failed
    return counts


def run(*, now=None, dry_run=False) -> dict:
    from accounts.erasure import clean_up_accounts, schools

    now = now or timezone.now()
    summary = {}

    def step(name, work):
        try:
            counts = work()
        except Exception:
            logger.exception('Retention step failed: %s', name)
            summary[name] = 'failed'
        else:
            if any(counts.values()):
                summary[name] = counts

    step('leaving schools', lambda: _leaving_schools(now, dry_run))
    step('shared records', lambda: _shared_records(now, dry_run))
    for tenant in list(schools()):
        def clean(tenant=tenant):
            with schema_context(tenant.schema_name):
                return _school_records(now, dry_run)

        step(tenant.schema_name, clean)
    step('accounts', lambda: clean_up_accounts(now=now, dry_run=dry_run))
    logger.info('Retention%s: %s', ' (dry run)' if dry_run else '', summary or 'nothing to delete')
    return summary
