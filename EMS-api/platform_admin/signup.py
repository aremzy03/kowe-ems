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
