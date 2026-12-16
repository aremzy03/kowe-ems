"""
Self-serve signup endpoints, mounted at ``/api/signup/`` (public schema).

EMS-Self-Serve-Signup-Playbook.md, Prompt 2: start, resend, verify.
Public, unauthenticated (no cookies or CSRF: kowe.app calls these with
``fetch`` and no credentials), throttled.
"""

import hashlib

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.throttles import AuthEmailThrottle, AuthEndpointThrottle, client_ip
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
