"""JWT cookie auth views: login, refresh, logout, verify, TOTP 2FA, and me."""

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django_tenants.utils import get_public_schema_name
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from accounts.cookies import clear_refresh_cookie, set_refresh_cookie
from accounts.passwords import revoke_refresh_tokens, send_password_reset_email
from accounts.session import attach_refresh_cookie, signup_session
from accounts.serializers import (
    AnalyticsConsentSerializer,
    CookieTokenRefreshSerializer,
    EMSTokenObtainPairSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ProfileUpdateSerializer,
    TwoFactorEnrollConfirmSerializer,
    TwoFactorReenrollConfirmSerializer,
    TwoFactorReenrollSerializer,
    TwoFactorVerifySerializer,
    build_enroll_payload,
    build_reenroll_payload,
    serialize_me,
)
from accounts.throttles import (
    AuthEmailThrottle,
    AuthEndpointThrottle,
    AuthUserThrottle,
    RefreshEndpointThrottle,
)
from accounts.two_factor import (
    confirm_reenroll_totp_device,
    request_uses_pre_2fa_token,
    resolve_login_membership,
    resolve_login_role,
    two_factor_status,
)
from memberships.permissions import resolve_request_membership


class CsrfProtectedAPIMixin:
    """
    DRF marks API views csrf_exempt. Re-enable CsrfViewMiddleware for
    cookie-based endpoints (refresh + logout). JWT Authorization-header
    APIs stay CSRF-exempt via the default DRF as_view() wrapper.
    """

    @classmethod
    def as_view(cls, **initkwargs):
        view = super().as_view(**initkwargs)
        view.csrf_exempt = False
        return view


def _csrf_token_for_client(request) -> str:
    """
    Ensure the CSRF cookie is set and return the token for JSON clients.

    Cross-origin SPAs (e.g. platform.localhost → localhost:8000) cannot read
    ``document.cookie`` for the API host; they must use this value in
    ``X-CSRFToken`` on refresh/logout.
    """
    return get_token(request)


def _cookie_token_response(
    request, tokens: dict, extra: dict | None = None
) -> Response:
    """JSON access (+ extras); refresh goes to httpOnly cookie only."""
    body = {
        'access': tokens['access'],
        'csrfToken': _csrf_token_for_client(request),
    }
    if extra:
        body.update(extra)
    response = Response(body, status=status.HTTP_200_OK)
    set_refresh_cookie(response, tokens['refresh'])
    return response


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CsrfTokenView(APIView):
    """
    GET /api/auth/csrf/

    Sets ``csrftoken`` cookie and returns ``{csrfToken}`` for SPAs that cannot
    read the API host's cookies (cross-site frontends).
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, *args, **kwargs):
        return Response(
            {'csrfToken': _csrf_token_for_client(request)},
            status=status.HTTP_200_OK,
        )


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CookieTokenObtainPairView(TokenObtainPairView):
    """
    POST /api/auth/login/

    Password step. Teacher/parent: access in JSON + refresh cookie.
    Admin/bursar: no tokens yet — ``requires_2fa`` + ``pre_auth_token``.
    Sets the csrftoken cookie and returns ``csrfToken`` in JSON so the SPA
    can call refresh/logout afterwards.
    """

    serializer_class = EMSTokenObtainPairSerializer
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data.get('requires_2fa'):
            # Pending 2FA: never set refresh cookie or return a full access token.
            return Response(
                {
                    'requires_2fa': True,
                    'enrollment_required': data['enrollment_required'],
                    'pre_auth_token': data['pre_auth_token'],
                    'role': data['role'],
                    'detail': data['detail'],
                    'csrfToken': _csrf_token_for_client(request),
                },
                status=status.HTTP_200_OK,
            )

        refresh = data.pop('refresh', None)
        membership = resolve_login_membership(serializer.user)
        # Keep access + role/requires_2fa flags; drop anything else SimpleJWT added.
        # ``me`` is also on GET /api/auth/me/ — the shell source of truth after refresh.
        body = {
            'access': data['access'],
            'requires_2fa': False,
            'role': data.get('role'),
            'csrfToken': _csrf_token_for_client(request),
            'me': serialize_me(serializer.user, membership),
        }
        response = Response(body, status=status.HTTP_200_OK)
        if refresh:
            set_refresh_cookie(response, refresh)
        return response


class CookieTokenRefreshView(CsrfProtectedAPIMixin, TokenRefreshView):
    """
    POST /api/auth/refresh/

    Reads refresh from the ``refresh_token`` cookie. Returns a new access token.
    On rotation, a new refresh token is written to the cookie (not the body).
    CSRF-protected because the credential is a cookie.
    """

    serializer_class = CookieTokenRefreshSerializer
    throttle_classes = [RefreshEndpointThrottle]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        refresh = response.data.pop('refresh', None)
        if refresh:
            set_refresh_cookie(response, refresh)
        return response


class CookieTokenLogoutView(CsrfProtectedAPIMixin, APIView):
    """
    POST /api/auth/logout/

    Blacklists the current refresh token and clears the cookie.
    CSRF-protected. Access token is not required (cookie is the credential).
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        raw = request.COOKIES.get(settings.AUTH_REFRESH_COOKIE_NAME)
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except TokenError:
                pass
        response = Response({'detail': 'Logged out.'}, status=status.HTTP_200_OK)
        clear_refresh_cookie(response)
        return response


class CookieTokenVerifyView(TokenVerifyView):
    """
    POST /api/auth/verify/

    Standard SimpleJWT verification: JSON body ``{"token": "<access or refresh>"}``.
    CSRF-exempt (no cookie credential; token is in the body).
    """


class TwoFactorVerifyView(APIView):
    """
    POST /api/auth/2fa/verify/

    Second login step for admin/bursar who already enrolled TOTP.
    Body: pre_auth_token, totp_code → access + refresh cookie.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        serializer = TwoFactorVerifySerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        tokens = serializer.validated_data['tokens']
        membership = serializer.validated_data['membership']
        return _cookie_token_response(
            request,
            tokens,
            extra={
                'requires_2fa': False,
                'role': serializer.validated_data['role'],
                'detail': 'Two-factor authentication successful.',
                'me': serialize_me(serializer.validated_data['user'], membership),
            },
        )


class TwoFactorEnrollView(APIView):
    """
    POST /api/auth/2fa/enroll/

    Authenticated (full JWT or pre_2fa Bearer). Returns TOTP secret + QR.
    """

    permission_classes = [IsAuthenticated]
    allow_pre_2fa_token = True

    def post(self, request, *args, **kwargs):
        payload = build_enroll_payload(request.user)
        return Response(payload, status=status.HTTP_200_OK)


class TwoFactorEnrollConfirmView(APIView):
    """
    POST /api/auth/2fa/enroll/confirm/

    Confirms enrollment with a valid authenticator code. When the Bearer token
    is a pre_2fa login token, also issues full access + refresh cookie.
    """

    permission_classes = [IsAuthenticated]
    allow_pre_2fa_token = True
    throttle_classes = [AuthUserThrottle]

    def post(self, request, *args, **kwargs):
        serializer = TwoFactorEnrollConfirmSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        tokens = serializer.validated_data.get('tokens')
        if tokens:
            membership = serializer.validated_data['membership']
            return _cookie_token_response(
                request,
                tokens,
                extra={
                    'requires_2fa': False,
                    'enrollment_complete': True,
                    'role': serializer.validated_data['role'],
                    'detail': 'Two-factor authentication enrolled.',
                    'me': serialize_me(request.user, membership),
                },
            )
        return Response(
            {
                'detail': 'Two-factor authentication enrolled.',
                'enrollment_complete': True,
                'used_pre_2fa_token': request_uses_pre_2fa_token(request),
            },
            status=status.HTTP_200_OK,
        )


class TwoFactorStatusView(APIView):
    """
    GET /api/auth/2fa/status/

    Your own authenticator: whether one is set up, since when, and whether
    your role at this school needs it.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        _membership, role = resolve_login_role(request.user)
        return Response(two_factor_status(request.user, role))


class TwoFactorReenrollView(APIView):
    """
    POST /api/auth/2fa/reenroll/  {current_password, totp_code}

    Start setting up a new authenticator (new phone). Needs your password
    and, if you already have one, a code from the current app. The current
    app keeps working until the new one is confirmed.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, *args, **kwargs):
        if request_uses_pre_2fa_token(request):
            return Response(
                {'detail': 'Finish signing in first.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = TwoFactorReenrollSerializer(
            data=request.data, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        return Response(build_reenroll_payload(request.user))


class TwoFactorReenrollConfirmView(APIView):
    """
    POST /api/auth/2fa/reenroll/confirm/  {totp_code}

    Confirm the new authenticator with a code from it. Replaces the old one.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, *args, **kwargs):
        if request_uses_pre_2fa_token(request):
            return Response(
                {'detail': 'Finish signing in first.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = TwoFactorReenrollConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not confirm_reenroll_totp_device(
            request.user, serializer.validated_data['totp_code'],
        ):
            return Response(
                {'totp_code': ['Invalid code. Check the new app and try again.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _membership, role = resolve_login_role(request.user)
        return Response(two_factor_status(request.user, role))


_NO_MEMBERSHIP_DETAIL = 'Active membership at this school is required.'


class CurrentUserView(APIView):
    """
    GET   /api/auth/me/
    PATCH /api/auth/me/ {first_name?, last_name?}

    Authenticated caller plus the current tenant's school name. Any active
    school role (admin / teacher / bursar / parent) — not admin-only and not
    2FA-gated. Platform operators on the public schema get identity without
    a school membership.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        membership = resolve_request_membership(request)
        if membership is not None:
            return Response(serialize_me(request.user, membership))

        if (
            getattr(request.user, 'is_platform_admin', False)
            and connection.schema_name == get_public_schema_name()
        ):
            return Response(serialize_me(request.user, None))

        return Response(
            {'detail': _NO_MEMBERSHIP_DETAIL},
            status=status.HTTP_403_FORBIDDEN,
        )

    def patch(self, request, *args, **kwargs):
        """PATCH /api/auth/me/ {first_name?, last_name?} — set your own name."""
        membership = resolve_request_membership(request)
        is_operator = (
            getattr(request.user, 'is_platform_admin', False)
            and connection.schema_name == get_public_schema_name()
        )
        if membership is None and not is_operator:
            return Response(
                {'detail': _NO_MEMBERSHIP_DETAIL},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        for key, value in serializer.validated_data.items():
            setattr(user, key, value)
        user.save(update_fields=list(serializer.validated_data))
        return Response(serialize_me(user, membership))


class AnalyticsConsentView(APIView):
    """
    PUT /api/auth/analytics-consent/  {granted, notice_version}

    Your own answer to the analytics prompt, for every school you belong to.
    Accepting, declining and withdrawing are the same call.
    """

    permission_classes = [IsAuthenticated]

    def put(self, request, *args, **kwargs):
        serializer = AnalyticsConsentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.record_analytics_consent(**serializer.validated_data)
        return Response({'analytics_consent': request.user.analytics_consent})


_RESET_SENT_DETAIL = (
    'If an account exists for that email, a reset link has been sent.'
)


class PasswordResetRequestView(APIView):
    """
    POST /api/auth/password/reset/  {email}

    Always 200 with the same message, whether or not the email exists.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle, AuthEmailThrottle]

    def post(self, request, *args, **kwargs):
        from accounts.models import User

        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data['email'],
            is_active=True,
        ).first()
        if user is not None and user.has_usable_password():
            send_password_reset_email(request, user)
        return Response({'detail': _RESET_SENT_DETAIL}, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """
    POST /api/auth/password/reset/confirm/  {uid, token, new_password}

    Sets the new password and blacklists every outstanding refresh token.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        from accounts.lockout import clear_failures

        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        revoke_refresh_tokens(user)
        clear_failures(user.email)
        response = Response(
            {'detail': 'Password updated. Log in with your new password.'},
            status=status.HTTP_200_OK,
        )
        clear_refresh_cookie(response)
        return response


class PasswordChangeView(APIView):
    """
    POST /api/auth/password/change/  {current_password, new_password}

    Logged-in user. Revokes every refresh token (all devices), so the
    caller must log in again.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, *args, **kwargs):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        revoke_refresh_tokens(user)
        response = Response(
            {'detail': 'Password changed. Log in again on your other devices.'},
            status=status.HTTP_200_OK,
        )
        clear_refresh_cookie(response)
        return response


class DeleteAccountView(APIView):
    """
    POST /api/auth/delete-account/  {password, totp_code?}

    Erase your own account at every school (accounts/erasure.py). Parents
    only: staff are deleted by a school admin. Asks for the password again,
    and the authenticator code if you use one.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, *args, **kwargs):
        from accounts.erasure import ErasureBlocked, erase_user
        from accounts.passwords import send_account_deleted_email
        from platform_admin.services import verify_operator_step_up

        user = request.user
        email = user.email
        try:
            verify_operator_step_up(
                user,
                password=str(request.data.get('password') or ''),
                totp_code=str(request.data.get('totp_code') or ''),
            )
        except DjangoValidationError as exc:
            return Response(exc.message_dict, status=status.HTTP_400_BAD_REQUEST)
        try:
            erase_user(user, requested=True)
        except ErasureBlocked as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        send_account_deleted_email(email)
        response = Response({'detail': 'Your account was deleted.'})
        clear_refresh_cookie(response)
        return response


class SignupHandoffView(APIView):
    """
    POST /api/auth/handoff/ {ticket}, with ``X-Tenant-Slug``.

    Self-serve signup's last step (EMS-Self-Serve-Signup-Playbook.md, D9):
    kowe.app/start sends the new owner to ``{slug}.kowe.app/welcome?ticket=``
    and this spends the one-time ticket for a login-shaped session. Admins
    still get the 2FA hand-off, never an access token. Any failure is one
    400 telling the page to send the owner to sign in.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        from config import analytics
        from platform_admin.signup import HandoffError, redeem_handoff_ticket

        tenant = getattr(request, 'tenant', None)
        if connection.schema_name == get_public_schema_name():
            tenant = None
        ticket = request.data.get('ticket') if hasattr(request.data, 'get') else None
        try:
            signup = redeem_handoff_ticket(ticket, tenant)
        except HandoffError as exc:
            body = {'detail': 'This link has expired. Sign in to continue.'}
            if exc.email:
                body['email'] = exc.email
            return Response(body, status=status.HTTP_400_BAD_REQUEST)

        session, refresh = signup_session(request, signup.user)
        if session is None:
            return Response(
                {'detail': 'This link has expired. Sign in to continue.', 'email': signup.email},
                status=status.HTTP_400_BAD_REQUEST,
            )
        analytics.capture_actor_on_commit('signup_handoff_completed', actor=signup.user)
        # The welcome copy names the school even before 2FA gives a ``me``.
        body = {**session, 'school_name': tenant.school_name}
        return attach_refresh_cookie(Response(body, status=status.HTTP_200_OK), refresh)
