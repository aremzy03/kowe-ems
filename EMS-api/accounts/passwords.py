"""
Password reset and change (audit M-2).

Reset is by emailed link only: ``uid`` + Django's ``default_token_generator``
token. The token embeds the password hash and last login, so it stops
working once used or once the password changes. Every successful reset
or change blacklists the user's outstanding refresh tokens.
"""

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)


def revoke_refresh_tokens(user) -> int:
    """Blacklist every outstanding refresh token for ``user``."""
    count = 0
    for outstanding in OutstandingToken.objects.filter(user_id=user.pk):
        _obj, created = BlacklistedToken.objects.get_or_create(token=outstanding)
        if created:
            count += 1
    return count


def _frontend_origin(request) -> str:
    from django.db import connection
    from django_tenants.utils import get_public_schema_name

    from platform_admin.tenancy import frontend_origin_for_tenant

    tenant = getattr(request, 'tenant', None)
    if (
        tenant is not None
        and connection.schema_name != get_public_schema_name()
        and hasattr(tenant, 'domains')
    ):
        return frontend_origin_for_tenant(tenant)
    return (getattr(settings, 'PLATFORM_FRONTEND_ORIGIN', '') or '').rstrip('/')


def build_password_reset_url(request, user) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = getattr(settings, 'PASSWORD_RESET_CONFIRM_PATH', '/reset-password')
    if not path.startswith('/'):
        path = f'/{path}'
    return f'{_frontend_origin(request)}{path}?uid={uid}&token={token}'


def send_password_reset_email(request, user) -> None:
    url = build_password_reset_url(request, user)
    send_mail(
        subject='Reset your Kowe password',
        message=(
            'Someone asked to reset the password for this account.\n\n'
            f'Open this link to choose a new password:\n\n{url}\n\n'
            'If you did not ask for this, ignore this email. Your password '
            'stays the same.\n'
        ),
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
        recipient_list=[user.email],
        fail_silently=False,
    )
