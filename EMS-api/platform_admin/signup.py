"""
Self-serve school signup (EMS-Self-Serve-Signup-Playbook.md).

Public schema only. A ``SchoolSignup`` row carries a school owner from
kowe.app/start through: start (details + emailed 6-digit code) → verify
(code → signed ``signup_token``) → create → provisioning → ready.

Nothing here creates a ``User`` before the email is proved (D4).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from platform_admin.models import SchoolSignup

logger = logging.getLogger(__name__)

TOKEN_SALT = 'kowe.school-signup'
TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'

WRONG_CODE = "That code isn't right."
EXPIRED_CODE = 'That code has expired. Send a new one.'
DEAD_CODE = 'Too many wrong tries. Send a new code.'


class SignupEmailError(Exception):
    """The code email could not be sent (the row exists; the owner can resend)."""


# --- settings ---------------------------------------------------------------


def _code_ttl() -> timedelta:
    return timedelta(minutes=getattr(settings, 'SIGNUP_CODE_TTL_MINUTES', 15))


def _max_attempts() -> int:
    return getattr(settings, 'SIGNUP_CODE_MAX_ATTEMPTS', 5)


def _resend_cooldown() -> timedelta:
    return timedelta(seconds=getattr(settings, 'SIGNUP_RESEND_COOLDOWN_SECONDS', 60))


def _token_max_age() -> int:
    return getattr(settings, 'SIGNUP_TOKEN_MAX_AGE_SECONDS', 60 * 60)


# --- input checks -----------------------------------------------------------


def verify_turnstile(token, remote_ip=None) -> None:
    """
    Check a Cloudflare Turnstile token (D10). An empty ``TURNSTILE_SECRET_KEY``
    skips the check (local, CI, tests). Fails closed if Cloudflare can't be
    reached.
    """
    secret = (getattr(settings, 'TURNSTILE_SECRET_KEY', '') or '').strip()
    if not secret:
        return
    token = (token or '').strip() if isinstance(token, str) else ''
    if not token:
        raise ValidationError({'turnstile_token': 'Complete the check that you are human.'})
    data = {'secret': secret, 'response': token}
    if remote_ip:
        data['remoteip'] = remote_ip
    try:
        response = requests.post(TURNSTILE_VERIFY_URL, data=data, timeout=5)
        ok = bool(response.json().get('success'))
    except Exception:
        logger.exception('Turnstile verification could not be reached')
        ok = False
    if not ok:
        raise ValidationError(
            {'turnstile_token': "We couldn't confirm you're human. Try the check again."}
        )


def normalize_signup_phone(raw) -> str:
    """A Nigerian mobile number in E.164 (+234 and 10 digits), or ValidationError."""
    from communications.exceptions import PermanentNotificationError
    from communications.whatsapp_service import normalize_phone_e164

    message = 'Enter a Nigerian phone number, e.g. 0803 123 4567.'
    try:
        phone = normalize_phone_e164(raw)
    except PermanentNotificationError:
        raise ValidationError({'phone': message})
    if not phone.startswith('+234') or len(phone) != 14:
        raise ValidationError({'phone': message})
    return phone


# --- codes and tokens -------------------------------------------------------


def _new_code() -> str:
    return f'{secrets.randbelow(10**6):06d}'


def _code_hash(signup_id, code: str) -> str:
    """HMAC-SHA256 keyed on SECRET_KEY, bound to the signup row."""
    message = f'{signup_id}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def signup_token_for(signup) -> str:
    return signing.dumps({'sid': str(signup.pk)}, salt=TOKEN_SALT)


def signup_from_token(token, *, for_update=False):
    """The ``SchoolSignup`` a token names, or None if it is bad, expired or gone."""
    if not isinstance(token, str) or not token:
        return None
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=_token_max_age())
    except signing.BadSignature:
        return None
    queryset = SchoolSignup.objects.all()
    if for_update:
        queryset = queryset.select_for_update()
    return queryset.filter(pk=data.get('sid')).first()


def _send_code_email(signup, code: str) -> None:
    ttl_minutes = int(_code_ttl().total_seconds() // 60)
    context = {
        'subject': f'Your Kowe code: {code}',
        'first_name': signup.first_name,
        'code': code,
        'ttl_minutes': ttl_minutes,
    }
    message = EmailMultiAlternatives(
        subject=context['subject'],
        body=render_to_string('platform_admin/email/signup_code.txt', context).strip() + '\n',
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@ems.local'),
        to=[signup.email],
    )
    message.attach_alternative(
        render_to_string('platform_admin/email/signup_code.html', context), 'text/html',
    )
    try:
        message.send(fail_silently=False)
    except Exception as exc:
        logger.exception('Could not email signup code for signup %s', signup.pk)
        raise SignupEmailError from exc


def _issue_code(signup) -> str:
    code = _new_code()
    now = timezone.now()
    signup.code_hash = _code_hash(signup.pk, code)
    signup.code_sent_at = now
    signup.code_expires_at = now + _code_ttl()
    signup.code_attempts = 0
    return code


# --- steps ------------------------------------------------------------------


def start_signup(*, first_name, last_name, email, phone, ip_address=None):
    """
    Screen 1: save the owner's details and email them a code.

    Same outcome whether or not the email has an account; never creates a
    User. A new start replaces any ``pending`` row for the same email.
    """
    first_name = (first_name or '').strip()
    last_name = (last_name or '').strip()
    errors = {}
    if not first_name:
        errors['first_name'] = 'Enter your first name.'
    if not last_name:
        errors['last_name'] = 'Enter your last name.'
    if errors:
        raise ValidationError(errors)
    email = get_user_model().objects.normalize_email((email or '').strip()).lower()
    phone = normalize_signup_phone(phone)

    with transaction.atomic():
        SchoolSignup.objects.filter(
            email__iexact=email, status=SchoolSignup.Status.PENDING,
        ).delete()
        signup = SchoolSignup(
            email=email,
            first_name=first_name,
            last_name=last_name,
            phone=phone,
            ip_address=ip_address or None,
        )
        code = _issue_code(signup)
        signup.save()
    _send_code_email(signup, code)
    return signup


def resend_code(signup_id) -> None:
    """
    New code for a ``pending`` signup, at most once per cooldown. Silent
    otherwise, so the endpoint answers the same for any id.
    """
    with transaction.atomic():
        signup = (
            SchoolSignup.objects.select_for_update()
            .filter(pk=signup_id, status=SchoolSignup.Status.PENDING)
            .first()
        )
        if signup is None or timezone.now() - signup.code_sent_at < _resend_cooldown():
            return
        code = _issue_code(signup)
        signup.save(update_fields=[
            'code_hash', 'code_sent_at', 'code_expires_at', 'code_attempts', 'updated_at',
        ])
    _send_code_email(signup, code)


def verify_code(signup_id, code):
    """
    Screen 2: check the code. Returns ``(signup, signup_token, existing_account)``.

    Raises ValidationError on ``code`` (with ``attempts_left`` when the code
    can still be tried). A verified row can be verified again with the same
    code within its lifetime: a refresh mid-flow shouldn't strand the owner.
    """
    code = ''.join(str(code or '').split())
    with transaction.atomic():
        signup = (
            SchoolSignup.objects.select_for_update()
            .filter(
                pk=signup_id,
                status__in=[SchoolSignup.Status.PENDING, SchoolSignup.Status.VERIFIED],
            )
            .first()
        )
        if signup is None:
            raise ValidationError({'code': WRONG_CODE})
        if signup.code_attempts >= _max_attempts():
            raise ValidationError({'code': DEAD_CODE})
        if timezone.now() >= signup.code_expires_at:
            raise ValidationError({'code': EXPIRED_CODE})
        if not (code.isdigit() and len(code) == 6) or not hmac.compare_digest(
            _code_hash(signup.pk, code), signup.code_hash,
        ):
            signup.code_attempts += 1
            signup.save(update_fields=['code_attempts', 'updated_at'])
            left = _max_attempts() - signup.code_attempts
            if left <= 0:
                error = ValidationError({'code': DEAD_CODE})
            else:
                error = ValidationError({'code': WRONG_CODE, 'attempts_left': str(left)})
            # Raised after the block, so the counted attempt is committed.
            raise_after = error
        else:
            raise_after = None
            if signup.status == SchoolSignup.Status.PENDING:
                signup.status = SchoolSignup.Status.VERIFIED
                signup.verified_at = timezone.now()
                signup.save(update_fields=['status', 'verified_at', 'updated_at'])
    if raise_after is not None:
        raise raise_after
    existing = get_user_model().objects.filter(email__iexact=signup.email).exists()
    return signup, signup_token_for(signup), existing


def purge_stale_signups(now=None) -> int:
    """Delete unfinished signups older than a day (D4). ``ready`` rows stay."""
    now = now or timezone.now()
    deleted, _ = (
        SchoolSignup.objects.filter(created_at__lt=now - timedelta(hours=24))
        .exclude(status__in=[SchoolSignup.Status.READY, SchoolSignup.Status.PROVISIONING])
        .delete()
    )
    return deleted


# --- create, provision, status, retry (Prompt 3) ------------------------------

NG_STATES = (
    'Abia', 'Adamawa', 'Akwa Ibom', 'Anambra', 'Bauchi', 'Bayelsa', 'Benue', 'Borno',
    'Cross River', 'Delta', 'Ebonyi', 'Edo', 'Ekiti', 'Enugu', 'FCT', 'Gombe', 'Imo',
    'Jigawa', 'Kaduna', 'Kano', 'Katsina', 'Kebbi', 'Kogi', 'Kwara', 'Lagos', 'Nasarawa',
    'Niger', 'Ogun', 'Ondo', 'Osun', 'Oyo', 'Plateau', 'Rivers', 'Sokoto', 'Taraba',
    'Yobe', 'Zamfara',
)

# A row still ``provisioning`` after this long lost its worker; it is failed
# on the next status read, which frees its address for a retry.
STALE_PROVISIONING = timedelta(minutes=15)

TAKEN = 'A school already uses this address.'


def check_address(raw):
    """
    ``{slug, available, reason}`` for the address field (D8). ``reason`` is
    the validation message when the address can't be used.
    """
    from platform_admin.services import normalize_slug, validate_new_slug

    slug = normalize_slug(raw)
    try:
        validate_new_slug(slug)
    except ValidationError as exc:
        reason = exc.message_dict.get('slug', exc.messages)[0]
        return {'slug': slug, 'available': False, 'reason': reason}
    return {'slug': slug, 'available': True, 'reason': ''}


def _owner_school_count(email) -> int:
    return SchoolSignup.objects.filter(
        email__iexact=email, status=SchoolSignup.Status.READY,
    ).count()


def _owner_for(signup, password):
    """
    The owner's User (D5): an existing account must give its current
    password; a new one is created with the chosen password.
    """
    from django.contrib.auth.password_validation import validate_password
    from rest_framework.exceptions import Throttled

    from accounts.lockout import is_locked_out, record_failure

    User = get_user_model()
    password = password or ''
    user = User.objects.filter(email__iexact=signup.email).first()
    if user is not None:
        if password and is_locked_out(user.email):
            raise Throttled(detail='Too many failed login attempts. Try again later.')
        if not password or not user.check_password(password):
            if password:
                record_failure(user.email)
            raise ValidationError(
                {'password': 'This email already has a Kowe account. Enter its current password.'}
            )
        if not user.is_active:
            raise ValidationError({'password': 'This account is disabled. Contact Kowe support.'})
        return user
    if not password:
        raise ValidationError({'password': 'Choose a password.'})
    try:
        validate_password(password, user=User(email=signup.email))
    except ValidationError as exc:
        raise ValidationError({'password': exc.messages})
    return User.objects.create_user(
        email=signup.email,
        password=password,
        first_name=signup.first_name,
        last_name=signup.last_name,
    )


def _queue_provisioning(signup) -> None:
    from platform_admin.tasks import provision_self_serve_school

    signup_id = str(signup.pk)
    transaction.on_commit(lambda: provision_self_serve_school.delay(signup_id))


def _hold_slug(signup, slug, fields) -> None:
    """Save ``signup`` as ``provisioning`` with ``slug``; a lost race is a slug error."""
    from django.db import IntegrityError

    signup.slug = slug
    signup.status = SchoolSignup.Status.PROVISIONING
    signup.error_message = ''
    try:
        with transaction.atomic():
            signup.save(update_fields=[*fields, 'slug', 'status', 'error_message', 'updated_at'])
    except IntegrityError:
        raise ValidationError({'slug': TAKEN})


def create_school_for_signup(
    token, *, school_name, slug, sections, state, password, terms_accepted,
):
    """
    Screen 3: check everything, set up the owner's account (D5), hold the
    address and queue provisioning. Returns the signup.

    Submitting again once provisioning has started returns the row as it is.
    """
    from academics.class_preset import PRESET_GROUPS
    from platform_admin.services import normalize_slug, validate_new_slug

    with transaction.atomic():
        signup = signup_from_token(token, for_update=True)
        if signup is None:
            raise ValidationError({'signup_token': 'This sign-up has expired. Start again.'})
        if signup.status in (SchoolSignup.Status.PROVISIONING, SchoolSignup.Status.READY):
            return signup
        if signup.status != SchoolSignup.Status.VERIFIED:
            raise ValidationError({'signup_token': 'This sign-up has expired. Start again.'})

        errors = {}
        school_name = (school_name or '').strip()
        if not school_name:
            errors['school_name'] = "Enter your school's name."
        elif len(school_name) > 255:
            errors['school_name'] = 'Use at most 255 characters.'
        slug = normalize_slug(slug)
        try:
            validate_new_slug(slug, held_by=signup)
        except ValidationError as exc:
            errors['slug'] = exc.message_dict['slug'][0]
        if (
            not isinstance(sections, list)
            or not sections
            or any(group not in PRESET_GROUPS for group in sections)
        ):
            errors['sections'] = 'Choose at least one: Nursery, Primary, JSS or SS.'
        if state not in NG_STATES:
            errors['state'] = 'Choose your state.'
        if terms_accepted is not True:
            errors['terms_accepted'] = 'Agree to the Terms and Privacy Policy to continue.'
        cap = getattr(settings, 'SIGNUP_MAX_SCHOOLS_PER_OWNER', 3)
        if _owner_school_count(signup.email) >= cap:
            errors['detail'] = (
                f'You have created {cap} schools on Kowe. Contact us to add more schools.'
            )
        if errors:
            raise ValidationError(errors)

        user = _owner_for(signup, password)
        signup.user = user
        signup.school_name = school_name
        signup.sections = [group for group in PRESET_GROUPS if group in sections]
        signup.state = state
        signup.terms_accepted_at = timezone.now()
        _hold_slug(
            signup, slug, ['user', 'school_name', 'sections', 'state', 'terms_accepted_at'],
        )
        _queue_provisioning(signup)
    return signup


def _fail(signup, message) -> None:
    signup.status = SchoolSignup.Status.FAILED
    signup.error_message = message[:2000]
    signup.save(update_fields=['status', 'error_message', 'updated_at'])


def _set_up_inside_school(signup, tenant) -> None:
    """Owner as admin, the chosen classes, and the profile's contact details."""
    from django_tenants.utils import tenant_context

    from academics.class_preset import apply_preset
    from academics.models import SchoolProfile
    from memberships.audit import log_membership_action
    from memberships.models import MembershipAuditLog, SchoolMembership

    with tenant_context(tenant):
        with transaction.atomic():
            membership, _ = SchoolMembership.objects.update_or_create(
                user=signup.user,
                defaults={'role': SchoolMembership.Role.ADMIN, 'is_active': True},
            )
            if not MembershipAuditLog.objects.filter(
                action=MembershipAuditLog.Action.SCHOOL_CREATED,
            ).exists():
                log_membership_action(
                    MembershipAuditLog.Action.SCHOOL_CREATED,
                    actor=signup.user,
                    membership=membership,
                    details={'source': 'self_serve', 'sections': signup.sections},
                )
            apply_preset(signup.sections, ['A'])
            profile = SchoolProfile.load()
            updates = []
            if not profile.phone:
                profile.phone = signup.phone
                updates.append('phone')
            if not profile.email:
                profile.email = signup.email
                updates.append('email')
            if updates:
                profile.save(update_fields=[*updates, 'updated_at'])


def provision(signup_id) -> None:
    """
    The Celery task's body (D6). Creates the school for a ``provisioning``
    row and sets it up inside; marks the row ``ready`` or ``failed``.

    Safe to run again: a ``ready`` row is left alone, and a row whose school
    already exists only repeats the in-school steps (all idempotent).
    """
    from config import analytics
    from platform_admin.models import Tenant
    from platform_admin.services import create_school

    signup = SchoolSignup.objects.select_related('user', 'tenant').filter(pk=signup_id).first()
    if signup is None or signup.status != SchoolSignup.Status.PROVISIONING:
        return
    created_here = False
    try:
        tenant = signup.tenant
        if tenant is None:
            tenant = create_school(
                school_name=signup.school_name,
                slug=signup.slug,
                actor=signup.user,
                created_via=Tenant.CreatedVia.SELF_SERVE,
                audit_details={'owner_email': signup.email},
                signup=signup,
            )
            created_here = True
            signup.tenant = tenant
            signup.save(update_fields=['tenant', 'updated_at'])
        _set_up_inside_school(signup, tenant)
    except Exception as exc:
        logger.exception('Self-serve provisioning failed for signup %s', signup.pk)
        if created_here or signup.tenant_id:
            try:
                tenant = Tenant.objects.filter(pk=signup.tenant_id).first()
                if tenant is not None:
                    tenant.delete(force_drop=True)
            except Exception:
                logger.exception('Could not remove the partial school for signup %s', signup.pk)
        signup.tenant = None
        signup.save(update_fields=['tenant', 'updated_at'])
        _fail(signup, str(exc) or exc.__class__.__name__)
        analytics.capture_exception(exc, stage='provisioning')
        analytics.capture(
            'signup_failed',
            distinct_id=signup.user_id,
            properties={'stage': 'provisioning', 'slug': signup.slug},
            groups=None,
        )
        return

    signup.status = SchoolSignup.Status.READY
    signup.error_message = ''
    signup.save(update_fields=['status', 'error_message', 'updated_at'])
    _notify_platform(signup)


def _notify_platform(signup) -> None:
    """Tell the platform team about a new self-serve school (D11). Never raises."""
    recipients = [e for e in getattr(settings, 'PLATFORM_SIGNUP_NOTIFY_EMAIL', []) if e]
    if not recipients:
        return
    from platform_admin.services import _primary_domain

    sections = ', '.join(
        {'nursery': 'Nursery', 'primary': 'Primary', 'jss': 'JSS', 'ss': 'SS'}.get(s, s)
        for s in signup.sections
    )
    body = (
        f'A school was created on Kowe from kowe.app/start.\n\n'
        f'School: {signup.school_name}\n'
        f'Address: {_primary_domain(signup.tenant) if signup.tenant else signup.slug}\n'
        f'State: {signup.state}\n'
        f'Sections: {sections}\n\n'
        f'Owner: {signup.first_name} {signup.last_name}\n'
        f'Email: {signup.email}\n'
        f'Phone: {signup.phone}\n'
    )
    try:
        EmailMultiAlternatives(
            subject=f'New school on Kowe: {signup.school_name}',
            body=body,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@ems.local'),
            to=recipients,
        ).send(fail_silently=False)
    except Exception:
        logger.exception('Could not email the platform about signup %s', signup.pk)


def signup_status(token):
    """
    ``{status, slug, error?, school_url?, welcome_url?}`` for the holder of
    ``token``, or None if the token is bad. A ``provisioning`` row past
    ``STALE_PROVISIONING`` is failed here so the owner can retry.

    Once ``ready``: ``school_url`` always, and ``welcome_url`` (carrying a
    fresh one-time ticket, D9) until a ticket has been used. After that the
    owner signs in at ``school_url``.
    """
    signup = signup_from_token(token)
    if signup is None:
        return None
    if (
        signup.status == SchoolSignup.Status.PROVISIONING
        and timezone.now() - signup.updated_at > STALE_PROVISIONING
    ):
        _fail(signup, 'Provisioning did not finish in time.')
    body = {'status': signup.status, 'slug': signup.slug}
    if signup.status == SchoolSignup.Status.FAILED:
        body['error'] = "We couldn't finish creating your school. Try again."
    if signup.status == SchoolSignup.Status.READY and signup.tenant is not None:
        from urllib.parse import urlencode

        from platform_admin.tenancy import frontend_origin_for_tenant

        origin = frontend_origin_for_tenant(signup.tenant)
        body['school_url'] = origin
        if signup.handoff_used_at is None:
            ticket = mint_handoff_ticket(signup)
            body['welcome_url'] = f'{origin}/welcome?{urlencode({"ticket": ticket})}'
    return body


def retry_signup(token):
    """Re-queue a ``failed`` row (D6). The address is checked and held again."""
    from platform_admin.services import validate_new_slug

    with transaction.atomic():
        signup = signup_from_token(token, for_update=True)
        if signup is None:
            raise ValidationError({'signup_token': 'This sign-up has expired. Start again.'})
        if signup.status != SchoolSignup.Status.FAILED:
            return signup
        if signup.user_id is None or not signup.slug:
            raise ValidationError({'signup_token': 'This sign-up has expired. Start again.'})
        try:
            validate_new_slug(signup.slug, held_by=signup)
        except ValidationError:
            raise ValidationError({'slug': TAKEN})
        _hold_slug(signup, signup.slug, [])
        _queue_provisioning(signup)
    return signup


# --- hand-off to {slug}.kowe.app/welcome (Prompt 4, D9) -------------------------

HANDOFF_TTL = timedelta(minutes=2)


class HandoffError(Exception):
    """A ticket that can't sign anyone in. ``email`` is set when it matched a signup."""

    def __init__(self, email=''):
        super().__init__('Hand-off ticket refused.')
        self.email = email


def _handoff_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def mint_handoff_ticket(signup) -> str:
    """
    A fresh one-time ticket for a ``ready`` signup (replaces any earlier one).
    Only its SHA-256 is stored; it lasts two minutes and works once.
    """
    raw = secrets.token_urlsafe(32)
    signup.handoff_hash = _handoff_hash(raw)
    signup.handoff_expires_at = timezone.now() + HANDOFF_TTL
    signup.save(update_fields=['handoff_hash', 'handoff_expires_at', 'updated_at'])
    return raw


def redeem_handoff_ticket(raw, tenant):
    """
    Spend a ticket on ``tenant``'s site. Returns the signup (owner in
    ``signup.user``) or raises ``HandoffError``.
    """
    if not isinstance(raw, str) or not raw or tenant is None:
        raise HandoffError()
    with transaction.atomic():
        # Lock only the signup row: Postgres refuses FOR UPDATE across the
        # nullable user join (SQLite in tests doesn't lock at all).
        signup = (
            SchoolSignup.objects.select_for_update(of=('self',))
            .select_related('user')
            .filter(handoff_hash=_handoff_hash(raw), status=SchoolSignup.Status.READY)
            .first()
        )
        if signup is None:
            raise HandoffError()
        if (
            signup.handoff_used_at is not None
            or signup.handoff_expires_at is None
            or timezone.now() >= signup.handoff_expires_at
            or signup.tenant_id != tenant.pk
            or signup.user is None
        ):
            raise HandoffError(signup.email)
        signup.handoff_used_at = timezone.now()
        signup.save(update_fields=['handoff_used_at', 'updated_at'])
    return signup
