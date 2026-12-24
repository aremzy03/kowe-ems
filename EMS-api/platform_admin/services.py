"""
Public-schema platform services (cross-tenant; no school schema iteration).
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date

from platform_admin.models import PlatformTransactionLog

_ZERO = Decimal('0.00')
_MONEY = Decimal('0.01')
_MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


class InvalidRevenuePeriod(Exception):
    """``from`` / ``to`` query params were not ISO dates or were inverted."""


def _money(value):
    if value is None:
        return _ZERO
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(_MONEY)


def parse_revenue_period(from_raw, to_raw):
    """
    Inclusive calendar dates in the current timezone → aware [start, end).

    ``from_raw`` / ``to_raw`` are ISO date strings (YYYY-MM-DD) or empty.
    """
    start = None
    end_exclusive = None
    if from_raw:
        from_date = parse_date(from_raw)
        if from_date is None:
            raise InvalidRevenuePeriod('from must be an ISO date (YYYY-MM-DD).')
        start = timezone.make_aware(datetime.combine(from_date, time.min))
    if to_raw:
        to_date = parse_date(to_raw)
        if to_date is None:
            raise InvalidRevenuePeriod('to must be an ISO date (YYYY-MM-DD).')
        end_exclusive = timezone.make_aware(
            datetime.combine(to_date + timedelta(days=1), time.min)
        )
    if start is not None and end_exclusive is not None and start >= end_exclusive:
        raise InvalidRevenuePeriod('from must be on or before to.')
    return start, end_exclusive


def revenue_overview(*, from_raw='', to_raw=''):
    """
    Aggregate ``PlatformTransactionLog`` across all tenants.

    Returns totals plus a per-school breakdown. Does not enter tenant schemas.
    """
    start, end_exclusive = parse_revenue_period(from_raw, to_raw)
    qs = PlatformTransactionLog.objects.select_related('tenant').all()
    if start is not None:
        qs = qs.filter(timestamp__gte=start)
    if end_exclusive is not None:
        qs = qs.filter(timestamp__lt=end_exclusive)

    totals = qs.aggregate(
        gross_amount=Coalesce(Sum('gross_amount'), Value(_ZERO), output_field=_MONEY_FIELD),
        commission_amount=Coalesce(
            Sum('commission_amount'), Value(_ZERO), output_field=_MONEY_FIELD
        ),
        net_to_school=Coalesce(
            Sum('net_to_school'), Value(_ZERO), output_field=_MONEY_FIELD
        ),
        transaction_count=Count('id'),
    )

    by_school_qs = (
        # A deleted school's rows have no tenant, only the name copied onto them.
        qs.annotate(name=Coalesce('tenant__school_name', 'school_name'))
        .values('tenant_id', 'name', 'tenant__schema_name')
        .annotate(
            gross_amount=Coalesce(
                Sum('gross_amount'), Value(_ZERO), output_field=_MONEY_FIELD
            ),
            commission_amount=Coalesce(
                Sum('commission_amount'), Value(_ZERO), output_field=_MONEY_FIELD
            ),
            net_to_school=Coalesce(
                Sum('net_to_school'), Value(_ZERO), output_field=_MONEY_FIELD
            ),
            transaction_count=Count('id'),
        )
        .order_by('name')
    )

    by_school = [
        {
            'tenant_id': str(row['tenant_id']) if row['tenant_id'] else None,
            'school_name': row['name'],
            'schema_name': row['tenant__schema_name'],
            'gross_amount': _money(row['gross_amount']),
            'commission_amount': _money(row['commission_amount']),
            'net_to_school': _money(row['net_to_school']),
            'transaction_count': row['transaction_count'],
        }
        for row in by_school_qs
    ]

    return {
        'period': {
            'from': from_raw or None,
            'to': to_raw or None,
        },
        'totals': {
            'gross_amount': _money(totals['gross_amount']),
            'commission_amount': _money(totals['commission_amount']),
            'net_to_school': _money(totals['net_to_school']),
            'transaction_count': totals['transaction_count'],
        },
        'by_school': by_school,
    }


# ---------------------------------------------------------------------------
# Tenant provisioning and maintenance (platform operator)
# ---------------------------------------------------------------------------

import logging
import re
from types import SimpleNamespace

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django_tenants.utils import get_public_schema_name, schema_context, schema_exists, tenant_context
from config import analytics

logger = logging.getLogger(__name__)

# Subdomain label: becomes the school's web address and (hyphens → _) its
# Postgres schema. Short, lowercase, starts with a letter.
_SLUG_RE = re.compile(r'^[a-z][a-z0-9-]{1,38}[a-z0-9]$')
# Hosts the platform itself uses, plus Postgres-reserved schema names.
RESERVED_SLUGS = frozenset(
    {
        'www', 'api', 'app', 'admin', 'platform', 'mail', 'static', 'media',
        'help', 'support', 'status', 'docs', 'blog', 'public', 'postgres',
        'information-schema', 'information_schema', 'test',
        # Infrastructure hosts under the root domain (deployment).
        'staging', 'ops', 'dokploy', 'cdn', 'files', 'assets', 'traefik', 'www2',
    }
)


def _audit(action, tenant, actor, **details):
    from platform_admin.models import PlatformAuditLog

    try:
        PlatformAuditLog.record(
            getattr(PlatformAuditLog.Action, action), tenant=tenant, actor=actor, **details,
        )
    except Exception:
        logger.exception('Could not write PlatformAuditLog %s for %s', action, tenant)


def _primary_domain(tenant):
    domain = (
        tenant.domains.filter(is_primary=True).first()
        or tenant.domains.order_by('domain').first()
    )
    return domain.domain if domain else ''


def tenant_root_domain() -> str:
    """Parent domain for school subdomains (``{slug}.{root}``)."""
    return (getattr(settings, 'TENANT_ROOT_DOMAIN', '') or 'localhost').strip().lower().strip('.')


def normalize_slug(raw) -> str:
    return str(raw or '').strip().lower()


def _validate_slug_format(slug: str) -> str:
    """Format and reserved-name rules shared by provisioning and address change."""
    if not _SLUG_RE.match(slug) or '--' in slug:
        raise ValidationError(
            {
                'slug': (
                    '3–40 characters: lowercase letters, digits and hyphens, '
                    'starting with a letter and not ending with a hyphen.'
                )
            }
        )
    schema_name = slug.replace('-', '_')
    if (
        slug in RESERVED_SLUGS
        or schema_name in RESERVED_SLUGS
        or schema_name == get_public_schema_name()
        or schema_name.startswith('pg_')
    ):
        raise ValidationError({'slug': 'This address is reserved. Choose another.'})
    return schema_name


def validate_new_slug(slug: str, *, held_by=None) -> str:
    """
    Return the schema name for a new school slug, or raise ValidationError.

    A slug held by a self-serve signup that is still being created is taken
    too (EMS-Self-Serve-Signup-Playbook.md, D7); ``held_by`` is the signup
    allowed to use its own hold.
    """
    from platform_admin.models import Domain, SchoolSignup, Tenant

    schema_name = _validate_slug_format(slug)
    domain = f'{slug}.{tenant_root_domain()}'
    held = SchoolSignup.objects.filter(
        slug=slug, status__in=SchoolSignup.HOLDING_STATUSES,
    )
    if held_by is not None:
        held = held.exclude(pk=held_by.pk)
    if (
        Tenant.objects.filter(schema_name=schema_name).exists()
        or schema_exists(schema_name)
        or Domain.objects.filter(domain__iexact=domain).exists()
        or held.exists()
    ):
        raise ValidationError({'slug': 'A school already uses this address.'})
    return schema_name


def _validate_address_for(tenant, slug: str) -> str:
    """
    New address for an existing school. Returns the full domain.

    The school may move back to one of its own aliases, but not onto an
    address (or schema name) another school uses.
    """
    from platform_admin.models import Domain, Tenant

    schema_name = _validate_slug_format(slug)
    domain = f'{slug}.{tenant_root_domain()}'
    if Domain.objects.filter(domain__iexact=domain).exclude(tenant=tenant).exists() or (
        Tenant.objects.filter(schema_name=schema_name).exclude(pk=tenant.pk).exists()
    ):
        raise ValidationError({'new_slug': 'A school already uses this address.'})
    return domain


def _send_admin_invite(tenant, *, email, invited_by):
    """
    Create (or replace) a pending admin StaffInvite in ``tenant`` and email it.

    Returns ``(invite, sent)``. A mail failure is logged and reported, never
    raised: the school exists either way and the invite can be resent.
    """
    from memberships.emails import send_staff_invite_email
    from memberships.models import SchoolMembership, StaffInvite

    with tenant_context(tenant):
        if SchoolMembership.objects.filter(
            user__email__iexact=email, is_active=True,
        ).exists():
            raise ValidationError(
                {'email': 'This email already has an active membership at this school.'}
            )
        with transaction.atomic():
            StaffInvite.objects.filter(
                email__iexact=email, status=StaffInvite.Status.PENDING,
            ).update(status=StaffInvite.Status.EXPIRED)
            invite = StaffInvite.objects.create(
                email=email,
                role=StaffInvite.Role.ADMIN,
                invited_by=invited_by,
            )
        try:
            send_staff_invite_email(
                request=SimpleNamespace(tenant=tenant),
                invite=invite,
                school_name=tenant.school_name,
            )
            sent = True
        except Exception:
            logger.exception('Could not email admin invite for %s', tenant.schema_name)
            sent = False
    return invite, sent


def clean_state(state) -> str:
    """A state from NG_STATES, or '' for none (EMS-School-Name-Search-Playbook.md, D1)."""
    from platform_admin.states import NG_STATES

    state = (state or '').strip()
    if state and state not in NG_STATES:
        raise ValidationError({'state': 'Choose a state.'})
    return state


def _clean_school_name(school_name) -> str:
    school_name = (school_name or '').strip()
    if not school_name:
        raise ValidationError({'school_name': 'Enter the school name.'})
    return school_name


def create_school(
    *, school_name, slug, actor, created_via, state='', audit_details=None, signup=None,
):
    """
    Create a school: schema (with tenant migrations) and primary domain
    ``{slug}.{TENANT_ROOT_DOMAIN}``. Audited and sent to analytics with
    ``source = created_via`` (plus ``audit_details``). Returns the tenant.

    Shared by the platform path (``provision_tenant``, which then invites the
    first admin) and self-serve signup (which makes the owner admin itself).
    On failure the partial tenant is dropped and the error re-raised.
    ``signup`` is the self-serve signup holding ``slug``, if any.
    """
    from platform_admin.models import Domain, Tenant

    if created_via not in Tenant.CreatedVia.values:
        raise ValueError(f'Unknown created_via: {created_via!r}')
    created_via = Tenant.CreatedVia(created_via).value
    school_name = _clean_school_name(school_name)
    state = clean_state(state)
    slug = normalize_slug(slug)
    schema_name = validate_new_slug(slug, held_by=signup)

    tenant = Tenant(
        schema_name=schema_name, school_name=school_name, is_active=True, created_via=created_via,
        state=state,
    )
    try:
        # auto_create_schema: creates the schema and runs tenant migrations.
        tenant.save()
        Domain.objects.create(
            domain=f'{slug}.{tenant_root_domain()}', tenant=tenant, is_primary=True,
        )
    except Exception:
        logger.exception('Provisioning %s failed; removing partial tenant', schema_name)
        if tenant.pk and Tenant.objects.filter(pk=tenant.pk).exists():
            tenant.delete(force_drop=True)
        raise

    _audit(
        'PROVISIONED', tenant, actor,
        address=_primary_domain(tenant), source=created_via, **(audit_details or {}),
    )
    # Runs on the public schema: name the new school's group explicitly.
    analytics.group_identify_school(tenant)
    analytics.capture_actor_on_commit(
        'school_provisioned',
        actor=actor,
        properties={'slug': slug, 'source': created_via},
        groups={analytics.SCHOOL_GROUP: slug},
    )
    return tenant


def provision_tenant(*, school_name, slug, admin_email, invited_by, state=''):
    """
    Platform path: create a school (``create_school``) and email an invite to
    its first admin.

    The operator never sets a school user's password; the admin accepts the
    invite and chooses their own. Returns ``(tenant, invite_sent)``.
    """
    from django.contrib.auth import get_user_model

    from platform_admin.models import Tenant

    # Check every field before creating anything, as before the split.
    school_name = _clean_school_name(school_name)
    state = clean_state(state)
    slug = normalize_slug(slug)
    validate_new_slug(slug)
    admin_email = get_user_model().objects.normalize_email((admin_email or '').strip())
    if not admin_email:
        raise ValidationError({'admin_email': 'Enter the first admin\'s email.'})

    tenant = create_school(
        school_name=school_name, slug=slug, actor=invited_by, state=state,
        created_via=Tenant.CreatedVia.PLATFORM, audit_details={'admin_email': admin_email},
    )
    _invite, sent = _send_admin_invite(tenant, email=admin_email, invited_by=invited_by)
    return tenant, sent


def invite_tenant_admin(tenant, *, email, invited_by):
    from django.contrib.auth import get_user_model

    email = get_user_model().objects.normalize_email((email or '').strip())
    if not email:
        raise ValidationError({'email': 'Enter an email address.'})
    result = _send_admin_invite(tenant, email=email, invited_by=invited_by)
    _audit('ADMIN_INVITED', tenant, invited_by, email=email)
    return result


def update_tenant(tenant, *, school_name=None, is_active=None, state=None, actor=None):
    fields = []
    events = []
    if school_name is not None:
        school_name = school_name.strip()
        if not school_name:
            raise ValidationError({'school_name': 'Enter the school name.'})
        if school_name != tenant.school_name:
            events.append(('RENAMED', {'from': tenant.school_name, 'to': school_name}))
        tenant.school_name = school_name
        fields.append('school_name')
    if state is not None:
        # For finding the school by name (EMS-School-Name-Search-Playbook.md, D5).
        tenant.state = clean_state(state)
        fields.append('state')
    if is_active is not None and bool(is_active) != tenant.is_active:
        tenant.is_active = bool(is_active)
        fields.append('is_active')
        events.append(('REACTIVATED' if tenant.is_active else 'DEACTIVATED', {}))
    if fields:
        tenant.save(update_fields=fields)
    for action, details in events:
        _audit(action, tenant, actor, **details)
    return tenant


def tenant_detail(tenant):
    """Everything the platform detail page shows for one school."""
    from django.db.models import Count, Max

    from academics.models import Student
    from finance.models import SchoolPaymentAccount
    from memberships.models import SchoolMembership, StaffInvite
    from platform_admin.models import PlatformTransactionLog, WebhookLog

    data = {'members': {}, 'admins': [], 'pending_admin_invites': [], 'payment_account': None}
    if schema_exists(tenant.schema_name):
        with tenant_context(tenant):
            counts = (
                SchoolMembership.objects.filter(is_active=True)
                .values('role')
                .annotate(n=Count('id'))
            )
            data['members'] = {row['role']: row['n'] for row in counts}
            data['student_count'] = Student.objects.count()
            data['admins'] = [
                {
                    'email': m.user.email,
                    'name': m.user.get_full_name(),
                    'is_active': m.is_active,
                    'joined_at': m.joined_at,
                }
                for m in SchoolMembership.objects.select_related('user')
                .filter(role=SchoolMembership.Role.ADMIN)
                .order_by('-is_active', 'joined_at')
            ]
            for invite in StaffInvite.objects.filter(
                role=StaffInvite.Role.ADMIN, status=StaffInvite.Status.PENDING,
            ).order_by('-created_at'):
                if invite.mark_expired_if_needed() == StaffInvite.Status.PENDING:
                    data['pending_admin_invites'].append(
                        {
                            'email': invite.email,
                            'created_at': invite.created_at,
                            'expires_at': invite.expires_at,
                        }
                    )
            # The one taking payments, if a replacement is also waiting.
            account = SchoolPaymentAccount.objects.order_by('-is_active').first()
            if account is not None:
                data['payment_account'] = {
                    'bank_name': account.bank_name,
                    'account_number': account.masked_account_number,
                    'account_name': account.account_name,
                    'approval_status': account.approval_status,
                    'approved_at': account.approved_at,
                }
    else:
        data['student_count'] = 0

    revenue = PlatformTransactionLog.objects.filter(tenant=tenant).aggregate(
        gross_amount=Sum('gross_amount'),
        commission_amount=Sum('commission_amount'),
        transaction_count=Count('id'),
    )
    data['revenue'] = {
        'gross_amount': _money(revenue['gross_amount']),
        'commission_amount': _money(revenue['commission_amount']),
        'transaction_count': revenue['transaction_count'],
    }
    data['last_webhook_at'] = WebhookLog.objects.filter(tenant=tenant).aggregate(
        last=Max('received_at')
    )['last']
    data['schema_ready'] = schema_exists(tenant.schema_name)
    data['domains'] = [
        {'domain': d.domain, 'is_primary': d.is_primary}
        for d in tenant.domains.order_by('-is_primary', 'domain')
    ]
    data['can_delete'] = not tenant.is_active
    data['delete_blocked_reason'] = 'Deactivate the school first.' if tenant.is_active else None
    from platform_admin.models import PlatformAuditLog

    data['history'] = [
        {
            'action': entry.action,
            'label': entry.get_action_display(),
            'actor_email': entry.actor_email,
            'details': entry.details,
            'created_at': entry.created_at,
        }
        for entry in PlatformAuditLog.objects.filter(tenant=tenant)[:20]
    ]
    return data



# ---------------------------------------------------------------------------
# Destructive operations: step-up verification, address change, deletion
# ---------------------------------------------------------------------------


def verify_operator_step_up(user, *, password, totp_code=''):
    """
    Re-check the operator before a destructive action.

    Password always; the authenticator code too when the operator has a
    confirmed TOTP device. Wrong passwords count toward the account lockout,
    so this endpoint cannot be used to guess passwords.
    """
    from accounts.lockout import clear_failures, is_locked_out, record_failure
    from accounts.two_factor import get_confirmed_totp_device

    if is_locked_out(user.email):
        raise ValidationError(
            {'password': 'Too many failed attempts. Try again in a few minutes.'}
        )
    if not password or not user.check_password(password):
        record_failure(user.email)
        raise ValidationError({'password': 'Incorrect password.'})
    device = get_confirmed_totp_device(user)
    if device is not None:
        code = (totp_code or '').strip()
        if not code:
            raise ValidationError({'totp_code': 'Enter the code from your authenticator app.'})
        if not device.verify_token(code):
            raise ValidationError({'totp_code': 'Invalid authentication code.'})
    clear_failures(user.email)


def _check_typed_confirmation(tenant, typed):
    expected = (tenant_slug_or_schema(tenant) or '').lower()
    if (typed or '').strip().lower() != expected:
        raise ValidationError(
            {'confirm_slug': f'Type the school\'s current address, {expected}, to confirm.'}
        )


def tenant_slug_or_schema(tenant):
    domain = _primary_domain(tenant)
    return domain.split('.')[0] if domain else tenant.schema_name.replace('_', '-')


def _notify_school_admins(tenant, *, subject, body):
    from django.core.mail import send_mail

    from memberships.models import SchoolMembership

    with tenant_context(tenant):
        emails = sorted(
            {
                e
                for e in SchoolMembership.objects.filter(
                    role=SchoolMembership.Role.ADMIN, is_active=True,
                ).values_list('user__email', flat=True)
                if e
            }
        )
    if not emails:
        return
    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            recipient_list=emails,
            fail_silently=False,
        )
    except Exception:
        logger.exception('Could not email admins of %s', tenant.schema_name)


def change_tenant_address(
    tenant, *, new_slug, confirm_slug, password, totp_code='', keep_old_address=True, actor,
):
    """
    Move a school to ``{new_slug}.{TENANT_ROOT_DOMAIN}``.

    The schema name never changes. Signed-in users keep working (their
    tokens carry the schema). With ``keep_old_address`` the old domain stays
    as a non-primary alias, so links in earlier emails still resolve.
    """
    from platform_admin.models import Domain

    _check_typed_confirmation(tenant, confirm_slug)
    new_slug = normalize_slug(new_slug)
    new_domain = _validate_address_for(tenant, new_slug)
    old_domain = _primary_domain(tenant)
    if new_domain.lower() == (old_domain or '').lower():
        raise ValidationError({'new_slug': 'This is already the school\'s address.'})
    verify_operator_step_up(actor, password=password, totp_code=totp_code)

    with transaction.atomic():
        Domain.objects.filter(tenant=tenant, is_primary=True).update(is_primary=False)
        target = Domain.objects.filter(tenant=tenant, domain__iexact=new_domain).first()
        if target is None:
            target = Domain(tenant=tenant, domain=new_domain)
        target.is_primary = True
        target.save()
        if not keep_old_address and old_domain:
            Domain.objects.filter(tenant=tenant, domain__iexact=old_domain).delete()

    _audit(
        'ADDRESS_CHANGED', tenant, actor,
        from_address=old_domain, to_address=new_domain,
        old_address_kept=keep_old_address,
    )
    from platform_admin.tenancy import frontend_origin_for_tenant

    _notify_school_admins(
        tenant,
        subject=f'{tenant.school_name} has a new web address',
        body=(
            f'The platform team changed the web address for {tenant.school_name}.\n\n'
            f'New address: {frontend_origin_for_tenant(tenant)}\n'
            + (
                f'The old address ({old_domain}) keeps working for now.\n'
                if keep_old_address
                else f'The old address ({old_domain}) no longer works.\n'
            )
            + '\nShare the new address with your staff and parents.\n'
        ),
    )
    return tenant


# "Within 90 days" in the privacy policy and the Terms.
MAX_DELETION_DAYS = 90


def schedule_tenant_deletion(tenant, *, due_on, confirm_slug, password, totp_code='', actor):
    """
    A school is leaving: delete it on ``due_on``, at most 90 days away.

    It keeps working until then, so its admins can export their records.
    They are emailed now and a week before.
    """
    today = timezone.localdate()
    if not today < due_on <= today + timedelta(days=MAX_DELETION_DAYS):
        raise ValidationError(
            {'due_on': f'Choose a date from tomorrow up to {MAX_DELETION_DAYS} days from now.'}
        )
    _check_typed_confirmation(tenant, confirm_slug)
    verify_operator_step_up(actor, password=password, totp_code=totp_code)
    tenant.deletion_due_on = due_on
    tenant.save(update_fields=['deletion_due_on'])
    _audit('DELETION_SCHEDULED', tenant, actor, due_on=due_on)
    email_deletion_notice(tenant)
    return tenant


def email_deletion_notice(tenant):
    _notify_school_admins(
        tenant,
        subject=f'{tenant.school_name} will be deleted from Kowe on {tenant.deletion_due_on:%-d %B %Y}',
        body=(
            f'{tenant.school_name} is leaving Kowe. On {tenant.deletion_due_on:%-d %B %Y} we will '
            'delete everything the school stores with us: students, results, attendance, '
            'invoices, payments and files. This cannot be undone.\n\n'
            'Before then, sign in and download the records you need to keep, '
            'including your payment records.\n\n'
            'If this is a mistake, contact us before that date.\n'
        ),
    )


def cancel_tenant_deletion(tenant, *, actor):
    if tenant.deletion_due_on is None:
        return tenant
    due_on = tenant.deletion_due_on
    tenant.deletion_due_on = None
    tenant.save(update_fields=['deletion_due_on'])
    _audit('DELETION_CANCELLED', tenant, actor, due_on=due_on)
    _notify_school_admins(
        tenant,
        subject=f'{tenant.school_name} will not be deleted from Kowe',
        body=f'The deletion of {tenant.school_name} was cancelled. Nothing was deleted.\n',
    )
    return tenant


def delete_tenant(tenant, *, confirm_slug, password, totp_code='', actor):
    """
    Permanently delete a school now.

    Guards: the school must already be inactive; the operator types the
    address and re-enters their password (and TOTP code).
    """
    if tenant.is_active:
        raise ValidationError(
            {'detail': 'Deactivate the school before deleting it.'}
        )
    _check_typed_confirmation(tenant, confirm_slug)
    verify_operator_step_up(actor, password=password, totp_code=totp_code)
    return drop_tenant(tenant, actor=actor)


def drop_tenant(tenant, *, actor=None):
    """
    Delete a school: its schema (all its records), files and sign-up.

    Callers have checked that it should go. Two things stay: Kowe's own
    ledger of online payments (reference, amounts, date and school name), and
    people's accounts, which may belong to other schools. The nightly
    clean-up erases accounts left in no school after six months.
    """
    from platform_admin.models import PlatformAuditLog, PlatformTransactionLog, SchoolSignup

    snapshot = {
        'school_name': tenant.school_name,
        'schema_name': tenant.schema_name,
        'address': _primary_domain(tenant),
    }
    with schema_context(get_public_schema_name()), transaction.atomic():
        PlatformTransactionLog.objects.filter(tenant=tenant).update(school_name=tenant.school_name)
        SchoolSignup.objects.filter(tenant=tenant).delete()
        entry = PlatformAuditLog.record(
            PlatformAuditLog.Action.DELETED, tenant=tenant, actor=actor,
            address=snapshot['address'], files='waiting',
        )
        tenant.delete(force_drop=True)
        transaction.on_commit(lambda: queue_school_file_deletion(entry.pk), robust=True)
    logger.warning(
        'School %s (%s) deleted by %s', snapshot['school_name'], snapshot['schema_name'],
        getattr(actor, 'email', None) or 'schedule',
    )
    return snapshot


def queue_school_file_deletion(audit_id):
    from documents.tasks import delete_school_files

    delete_school_files.delay(str(audit_id))
