"""
JWT authentication that refuses pre-2FA login tokens by default.

A pre-2FA token proves the password only. It must not reach any endpoint
except 2FA enroll / enroll-confirm. Views that accept it set
``allow_pre_2fa_token = True``. Centralising the check here means a new
view cannot forget it (audit H-4).
"""

from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed

from accounts.two_factor import access_token_is_pre_2fa
from config import analytics


class EMSJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        if access_token_is_pre_2fa(token):
            view = request.parser_context.get('view') if getattr(
                request, 'parser_context', None
            ) else None
            if not getattr(view, 'allow_pre_2fa_token', False):
                raise AuthenticationFailed(
                    'Two-factor authentication is not complete for this token.',
                    code='pre_2fa_token',
                )
        # Before any view code: events and errors from here on carry no id
        # unless this person accepted analytics.
        analytics.apply_consent(user)
        return user, token
