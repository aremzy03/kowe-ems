"""
Start a session for someone who has just proved who they are by signing up.

``signup_session()`` returns the same body ``POST /api/auth/login/`` would,
so the frontend handles both alike. Teacher and parent get an access token
(plus the refresh cookie, set by ``attach_refresh_cookie``). Admin and bursar
still face mandatory 2FA: they get a pre-2FA token and go to enrollment or
verification, exactly as after a password login.

Only call this after the request itself checked a password: a new account's
chosen password or an existing account's current one. An emailed link
alone is not enough to sign someone in.

The one exception is the self-serve signup hand-off (``/api/auth/handoff/``,
EMS-Self-Serve-Signup-Playbook.md D9). Its ticket is never emailed: it is
minted only for the browser that checked the owner's password at
``/api/signup/create/`` minutes earlier, is stored hashed, lasts two
minutes, works once and only on its own school.
"""

from django.middleware.csrf import get_token

from accounts.cookies import set_refresh_cookie
from accounts.serializers import serialize_me
from accounts.two_factor import (
    issue_auth_tokens_for_user,
    mint_pre_2fa_token,
    resolve_login_membership,
    role_requires_2fa,
    user_has_confirmed_totp,
)


def signup_session(request, user):
    """
    ``(body, refresh)`` for a login-shaped session, or ``(None, None)``.

    ``body`` matches the login response. ``refresh`` is the refresh token
    for the httpOnly cookie (None for the 2FA hand-off). Returns
    ``(None, None)`` when the user has no active membership here.
    """
    membership = resolve_login_membership(user)
    if membership is None or not user.is_active:
        return None, None
    role = membership.role
    csrf = get_token(request)
    if role_requires_2fa(role):
        enrollment_required = not user_has_confirmed_totp(user)
        return (
            {
                'requires_2fa': True,
                'enrollment_required': enrollment_required,
                'pre_auth_token': mint_pre_2fa_token(user),
                'role': role,
                'csrfToken': csrf,
            },
            None,
        )
    tokens = issue_auth_tokens_for_user(user)
    return (
        {
            'access': tokens['access'],
            'requires_2fa': False,
            'role': role,
            'csrfToken': csrf,
            'me': serialize_me(user, membership),
        },
        tokens['refresh'],
    )


def attach_refresh_cookie(response, refresh):
    """Set the refresh cookie when ``signup_session`` issued one."""
    if refresh:
        set_refresh_cookie(response, refresh)
    return response
