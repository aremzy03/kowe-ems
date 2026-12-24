"""
Erase a person's Kowe account.

School records (marks, attendance, receipts) point at the ``User`` row with
PROTECT, across every school's schema, so the row can't be deleted. Erasing
empties it instead: no email, password, two-factor device, sessions or
consent history, and no membership or parent link at any school.

Parents can erase their own account. Staff can't: a school admin deletes them
(``delete_staff_member``), and nothing erases them while they are on a
school's staff list, active or not. Their name stays on the row for two years,
because it is the only thing that says who made a change in the school's
history. Then the nightly clean-up blanks that too.
"""

import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.utils import (
    get_public_schema_name,
    get_tenant_model,
    schema_context,
    schema_exists,
)
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

logger = logging.getLogger(__name__)

# "6 months" and "2 years" in the privacy policy.
UNLINKED_FOR = timedelta(days=183)
STAFF_NAME_FOR = timedelta(days=730)


class ErasureBlocked(Exception):
    """The account can't be erased yet. The message is for the person."""


def schools():
    public = get_public_schema_name()
    for tenant in get_tenant_model().objects.exclude(schema_name=public).order_by('schema_name'):
        if schema_exists(tenant.schema_name):
            yield tenant


def linked_user_ids() -> set:
    """
    Everyone a school still holds: active members, and staff even after
    their access is removed, because only the school deletes its staff.
    Deactivated schools count too.

    Raises if any school can't be read: a partial answer would make its
    people look unlinked.
    """
    linked = set()
    for tenant in schools():
        with schema_context(tenant.schema_name):
            from memberships.models import SchoolMembership

            linked.update(
                SchoolMembership.objects.filter(
                    Q(is_active=True) | Q(role__in=SchoolMembership.STAFF_ROLES),
                ).values_list('user_id', flat=True)
            )
    return linked


def is_operator(user) -> bool:
    return user.is_platform_admin or user.is_superuser or user.is_staff


def erase_user(user, *, now=None, requested=False, keep_name=False):
    """
    Erase ``user`` everywhere. ``requested``: they asked for it themselves,
    which staff can't, and their schools are told. ``keep_name``: they
    worked for a school, so its history needs the name for now.
    """
    from memberships.audit import log_membership_action
    from memberships.models import MembershipAuditLog, SchoolMembership

    if is_operator(user):
        raise ErasureBlocked('Platform operator accounts can’t be deleted here.')

    now = now or timezone.now()
    with transaction.atomic():
        for tenant in schools():
            with schema_context(tenant.schema_name):
                from academics.models import Guardian

                membership = SchoolMembership.objects.filter(user_id=user.pk).first()
                if membership is not None:
                    if requested and membership.role in SchoolMembership.STAFF_ROLES:
                        raise ErasureBlocked(
                            f'{tenant.school_name} manages your account because you are on its '
                            'staff list. Ask a school admin to delete it.'
                        )
                    if requested:
                        log_membership_action(
                            MembershipAuditLog.Action.ACCOUNT_DELETED,
                            details={'role': membership.role},
                        )
                    membership.delete()
                # The contact is the school's record: it stays, unlinked.
                Guardian.objects.filter(user_id=user.pk).update(user=None)

        with schema_context(get_public_schema_name()):
            TOTPDevice.objects.filter(user_id=user.pk).delete()
            OutstandingToken.objects.filter(user_id=user.pk).delete()
            user.analytics_consent_records.all().delete()
            user.email = f'deleted-{user.pk}@deleted.invalid'
            user.set_unusable_password()
            user.is_active = False
            user.analytics_consent = None
            user.last_login = None
            user.erased_at = now
            user.unlinked_since = user.unlinked_since or now
            if not keep_name:
                user.first_name = user.last_name = ''
            user.save()
    return user


def delete_staff_member(membership, *, actor) -> bool:
    """
    A school admin deletes someone who worked there (access already removed).
    Runs in the school's schema. Their account is erased too, unless another
    school or the platform still uses it. Returns whether it was.
    """
    from memberships.audit import log_membership_action
    from memberships.models import MembershipAuditLog, SchoolMembership, StaffInvite

    user = membership.user
    with transaction.atomic():
        log_membership_action(
            MembershipAuditLog.Action.ACCOUNT_DELETED,
            actor=actor,
            details={
                'role': membership.role,
                'name': f'{user.first_name} {user.last_name}'.strip(),
            },
        )
        StaffInvite.objects.filter(email__iexact=user.email).delete()
        membership.delete()
        if is_operator(user):
            return False
        for tenant in schools():
            with schema_context(tenant.schema_name):
                if SchoolMembership.objects.filter(user_id=user.pk).exists():
                    return False
        erase_user(user, keep_name=True)
        return True


def clean_up_accounts(*, now=None, dry_run=False) -> dict:
    """Nightly: note who belongs to no school, and erase them after six months."""
    User = get_user_model()
    now = now or timezone.now()
    linked = linked_user_ids()
    with schema_context(get_public_schema_name()):
        people = User.objects.filter(
            erased_at__isnull=True, is_platform_admin=False, is_superuser=False, is_staff=False,
        )
        unlinked = people.exclude(pk__in=linked)
        due = unlinked.filter(unlinked_since__lte=now - UNLINKED_FOR)
        old_names = User.objects.filter(
            erased_at__isnull=False, unlinked_since__lte=now - STAFF_NAME_FOR,
        ).exclude(Q(first_name='') & Q(last_name=''))
        counts = {'accounts': due.count(), 'staff_names': old_names.count()}
        if dry_run:
            return counts
        people.filter(pk__in=linked, unlinked_since__isnull=False).update(unlinked_since=None)
        due = list(due)
        unlinked.filter(unlinked_since__isnull=True).update(unlinked_since=now)
        old_names.update(first_name='', last_name='')
    for user in due:
        erase_user(user, now=now)
    return counts
