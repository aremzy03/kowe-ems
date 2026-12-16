"""
Self-serve signup endpoints, mounted at ``/api/signup/`` (public schema).

EMS-Self-Serve-Signup-Playbook.md: start, resend, verify (Prompt 2);
address-check, create, status, retry (Prompt 3).
Public, unauthenticated (no cookies or CSRF: kowe.app calls these with
``fetch`` and no credentials), throttled.
"""

import hashlib

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from accounts.throttles import (
    AuthEmailThrottle,
    AuthEndpointThrottle,
    ClientIPAnonRateThrottle,
    ClientIPMixin,
    client_ip,
)
from platform_admin import signup


class SignupResendThrottle(AuthEmailThrottle):
    """Codes one signup can be re-sent, from any IP (same rate as auth_email)."""

    def get_cache_key(self, request, view):
        data = request.data
        signup_id = data.get('signup_id') if hasattr(data, 'get') else None
        if not isinstance(signup_id, str) or not signup_id.strip():
            return None
        digest = hashlib.sha256(signup_id.strip().encode('utf-8')).hexdigest()
        return self.cache_format % {'scope': f'{self.scope}_signup_resend', 'ident': digest}


def _bad_request(exc):
    detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
    # Single-message fields read better as strings for the form.
    flat = {
        key: (value[0] if isinstance(value, list) and len(value) == 1 else value)
        for key, value in detail.items()
    }
    return Response(flat, status=status.HTTP_400_BAD_REQUEST)


def _email_failed():
    return Response(
        {'detail': "We couldn't send the email just now. Try again in a minute."},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class _PublicSignupView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []


class SignupStartSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    phone = serializers.CharField(max_length=30)
    turnstile_token = serializers.CharField(required=False, allow_blank=True, max_length=4096)


class SignupStartView(_PublicSignupView):
    """
    POST /api/signup/start/ {first_name, last_name, email, phone, turnstile_token}

    Saves the owner's details and emails a 6-digit code. 202 ``{signup_id}``
    whether or not the email has an account; never creates a User.
    """

    throttle_classes = [AuthEndpointThrottle, AuthEmailThrottle]

    def post(self, request):
        serializer = SignupStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        ip = client_ip(request)
        try:
            signup.verify_turnstile(data.get('turnstile_token'), ip)
            row = signup.start_signup(
                first_name=data['first_name'],
                last_name=data['last_name'],
                email=data['email'],
                phone=data['phone'],
                ip_address=ip,
            )
        except DjangoValidationError as exc:
            return _bad_request(exc)
        except signup.SignupEmailError:
            return _email_failed()
        return Response({'signup_id': str(row.pk)}, status=status.HTTP_202_ACCEPTED)


class SignupIdSerializer(serializers.Serializer):
    signup_id = serializers.UUIDField()


class SignupResendView(_PublicSignupView):
    """
    POST /api/signup/resend/ {signup_id}

    A new code if the last one was sent over a minute ago. 202 with the
    same body either way.
    """

    throttle_classes = [AuthEndpointThrottle, SignupResendThrottle]

    def post(self, request):
        serializer = SignupIdSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            signup.resend_code(serializer.validated_data['signup_id'])
        except signup.SignupEmailError:
            return _email_failed()
        return Response(
            {'detail': 'If that signup is waiting for a code, a new one is on its way.'},
            status=status.HTTP_202_ACCEPTED,
        )


class SignupVerifySerializer(SignupIdSerializer):
    code = serializers.CharField(max_length=12)


class SignupVerifyView(_PublicSignupView):
    """
    POST /api/signup/verify/ {signup_id, code}

    → 200 ``{signup_token, existing_account, first_name}``. A wrong code is a
    400 on ``code`` with ``attempts_left``; after five wrong tries, or once
    the code expires, the owner must send a new one.
    """

    throttle_classes = [AuthEndpointThrottle]

    def post(self, request):
        serializer = SignupVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            row, token, existing = signup.verify_code(data['signup_id'], data['code'])
        except DjangoValidationError as exc:
            response = _bad_request(exc)
            if 'attempts_left' in response.data:
                response.data['attempts_left'] = int(response.data['attempts_left'])
            return response
        return Response(
            {
                'signup_token': token,
                'existing_account': existing,
                'first_name': row.first_name,
            },
            status=status.HTTP_200_OK,
        )


# --- Prompt 3: address check, create, status, retry ---------------------------


class SignupCheckThrottle(ClientIPMixin, SimpleRateThrottle):
    scope = 'signup_check'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class SignupCreateThrottle(SignupCheckThrottle):
    scope = 'signup_create'


class SignupAddressCheckView(_PublicSignupView):
    """GET /api/signup/address-check/?slug= → ``{slug, available, reason}``."""

    throttle_classes = [SignupCheckThrottle]

    def get(self, request):
        raw = (request.query_params.get('slug') or '')[:80]
        return Response(signup.check_address(raw))


class SignupCreateSerializer(serializers.Serializer):
    signup_token = serializers.CharField(max_length=512)
    school_name = serializers.CharField(max_length=255, allow_blank=True)
    slug = serializers.CharField(max_length=80, allow_blank=True)
    sections = serializers.ListField(
        child=serializers.CharField(max_length=20), allow_empty=True, max_length=10,
    )
    state = serializers.CharField(max_length=40, allow_blank=True)
    password = serializers.CharField(
        allow_blank=True, required=False, trim_whitespace=False, max_length=128,
    )
    terms_accepted = serializers.BooleanField(default=False)


class SignupCreateView(_PublicSignupView):
    """
    POST /api/signup/create/ {signup_token, school_name, slug, sections, state,
    password, terms_accepted}

    Sets up the owner's account, holds the address and queues the school.
    202 ``{status, slug}``; poll ``status/``.
    """

    throttle_classes = [AuthEndpointThrottle, SignupCreateThrottle]

    def post(self, request):
        serializer = SignupCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            row = signup.create_school_for_signup(
                data['signup_token'],
                school_name=data['school_name'],
                slug=data['slug'],
                sections=data['sections'],
                state=data['state'],
                password=data.get('password', ''),
                terms_accepted=data['terms_accepted'],
            )
        except DjangoValidationError as exc:
            return _bad_request(exc)
        return Response(
            {'status': row.status, 'slug': row.slug}, status=status.HTTP_202_ACCEPTED,
        )


class SignupStatusView(_PublicSignupView):
    """
    GET /api/signup/status/ (header ``X-Signup-Token``)
    → ``{status, slug, error?}``. Polled every 2 s while the school is built.
    """

    throttle_classes = [ClientIPAnonRateThrottle]

    def get(self, request):
        body = signup.signup_status(request.headers.get('X-Signup-Token', ''))
        if body is None:
            return Response(
                {'detail': 'This sign-up has expired. Start again.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(body)


class SignupRetrySerializer(serializers.Serializer):
    signup_token = serializers.CharField(max_length=512)


class SignupRetryView(_PublicSignupView):
    """POST /api/signup/retry/ {signup_token}: re-queue a failed school."""

    throttle_classes = [AuthEndpointThrottle]

    def post(self, request):
        serializer = SignupRetrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            row = signup.retry_signup(serializer.validated_data['signup_token'])
        except DjangoValidationError as exc:
            return _bad_request(exc)
        return Response(
            {'status': row.status, 'slug': row.slug}, status=status.HTTP_202_ACCEPTED,
        )
