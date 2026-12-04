"""Staff invite email helpers (Django email backend; console in local)."""

from django.conf import settings
from django.core.mail import send_mail


def build_staff_invite_accept_url(request, token: str) -> str:
    """
    Link on the school's *frontend* subdomain so the invitee lands in the
    right school. The API is a single host; tenant identity in the link is
    the frontend hostname (the SPA then sends ``X-Tenant-Slug``).
    """
    path = getattr(settings, 'STAFF_INVITE_ACCEPT_PATH', '/accept-invite')
    if not path.startswith('/'):
        path = f'/{path}'
    tenant = getattr(request, 'tenant', None)
    if tenant is not None:
        from platform_admin.tenancy import frontend_origin_for_tenant

        base = frontend_origin_for_tenant(tenant)
    else:
        base = request.build_absolute_uri('/').rstrip('/')
    return f'{base}{path}?token={token}'


def send_staff_invite_email(*, request, invite, school_name: str) -> str:
    """
    Send the invite email and return the accept URL (useful for tests / logs).

    Locally ``EMAIL_BACKEND`` is the console backend, so the message appears
    in the runserver / manage.py stdout.
    """
    accept_url = build_staff_invite_accept_url(request, invite.token)
    role_label = invite.get_role_display()
    subject = f'You are invited to join {school_name} as {role_label}'
    body = (
        f'You have been invited to join {school_name} as a {role_label}.\n\n'
        f'Accept this invitation by opening the link below '
        f'(expires {invite.expires_at.isoformat()}):\n\n'
        f'{accept_url}\n\n'
        f'If you did not expect this email, you can ignore it.\n'
    )
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost')
    send_mail(
        subject=subject,
        message=body,
        from_email=from_email,
        recipient_list=[invite.email],
        fail_silently=False,
    )
    return accept_url


def _tenant_origin(request) -> str:
    tenant = getattr(request, 'tenant', None)
    if tenant is not None and hasattr(tenant, 'domains'):
        from platform_admin.tenancy import frontend_origin_for_tenant

        return frontend_origin_for_tenant(tenant)
    return request.build_absolute_uri('/').rstrip('/')


def build_parent_signup_confirm_url(request, token: str) -> str:
    path = getattr(settings, 'PARENT_SIGNUP_CONFIRM_PATH', '/parents/signup/confirm')
    if not path.startswith('/'):
        path = f'/{path}'
    return f'{_tenant_origin(request)}{path}?token={token}'


def send_parent_signup_confirm_email(*, request, email: str, token: str, school_name: str):
    """Link that proves the parent owns ``email`` (audit C-1)."""
    url = build_parent_signup_confirm_url(request, token)
    send_mail(
        subject=f'Confirm your parent account at {school_name}',
        message=(
            f'Someone asked to create a parent account at {school_name} '
            f'for this email address.\n\n'
            f'Open this link to confirm and finish signing up:\n\n{url}\n\n'
            f'If this was not you, ignore this email. No account is created '
            f'until the link is opened.\n'
        ),
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost'),
        recipient_list=[email],
        fail_silently=False,
    )
    return url


def send_parent_signup_existing_member_email(*, request, email: str, school_name: str, codes=()):
    """Signup for an email that already belongs to this school: point to login.

    With ``codes`` (from an invite link), the login link carries them so the
    children are linked after signing in.
    """
    origin = _tenant_origin(request)
    login_url = f'{origin}/login'
    if codes:
        login_url += '?codes=' + ','.join(codes)
    send_mail(
        subject=f'You already have an account at {school_name}',
        message=(
            f'Someone tried to sign up at {school_name} with this email, but '
            f'it already has an account there.\n\n'
            f'Log in at {login_url}. If you forgot your password, use '
            f'"Forgot password" on that page.\n\n'
            f'If this was not you, you can ignore this email.\n'
        ),
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost'),
        recipient_list=[email],
        fail_silently=False,
    )
