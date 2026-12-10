"""
Auth-endpoint rate limits.

Starting rate is 5/min per IP (AUTH_THROTTLE_RATE). Tunable, not a final
security policy. Applied only on login and token refresh — not globally.
"""

from rest_framework.settings import api_settings
from rest_framework.throttling import (
    AnonRateThrottle,
    SimpleRateThrottle,
    UserRateThrottle,
)


def client_ip(request):
    """
    Client IP for throttling (audit H-2).

    DRF's default ``get_ident`` uses the whole ``X-Forwarded-For`` header
    when ``NUM_PROXIES`` is unset, so a client can pick a fresh throttle
    bucket per request by sending a fake header. Here the header is used
    only when ``NUM_PROXIES`` says how many trusted proxies appended to it,
    and then only the address those proxies saw.
    """
    remote_addr = request.META.get('REMOTE_ADDR') or ''
    num_proxies = api_settings.NUM_PROXIES
    if not num_proxies:
        return remote_addr
    xff = request.META.get('HTTP_X_FORWARDED_FOR') or ''
    addrs = [part.strip() for part in xff.split(',') if part.strip()]
    if not addrs:
        return remote_addr
    return addrs[-min(num_proxies, len(addrs))]


class ClientIPMixin:
    def get_ident(self, request):
        return client_ip(request)


class AuthEndpointThrottle(ClientIPMixin, SimpleRateThrottle):
    """
    IP-based throttle for brute-force-prone auth views.

    Always keys on client IP (not user id) so refresh stays limited even
    when a Bearer token is present. Rate: REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['auth'].
    """

    scope = 'auth'

    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }


class RefreshEndpointThrottle(AuthEndpointThrottle):
    """
    Token refresh gets its own, looser bucket (AUTH_REFRESH_THROTTLE_RATE).

    A refresh token is a long random secret, not something to guess, so
    the login-sized 5/min limit buys nothing here. Sharing that bucket let
    ordinary page loads use up the allowance for login and password reset.
    """

    scope = 'auth_refresh'


class _ScopedUserThrottle(ClientIPMixin, UserRateThrottle):
    """Per-user rate for one expensive or guessable action."""


class PaymentInitThrottle(_ScopedUserThrottle):
    """Each initialize calls Paystack; cap per parent (audit M-10)."""

    scope = 'payment_init'


class ReportCardThrottle(_ScopedUserThrottle):
    """PDF rendering is CPU-heavy (audit M-10)."""

    scope = 'report_card'


class ReportCardRegenerateThrottle(_ScopedUserThrottle):
    """Each call re-renders a whole class of report cards on the pdf worker."""

    scope = 'report_card_regenerate'


class GatewayCheckThrottle(_ScopedUserThrottle):
    """Each staff "Check with Paystack" calls Paystack's API."""

    scope = 'gateway_check'


class BankResolveThrottle(_ScopedUserThrottle):
    """Each account-name lookup calls Paystack's /bank/resolve."""

    scope = 'bank_resolve'


class ReceiptThrottle(_ScopedUserThrottle):
    """Receipt PDFs are rendered on request, like report cards."""

    scope = 'receipt'


class LinkingCodeUserThrottle(_ScopedUserThrottle):
    """Guessing linking codes from one parent account (audit M-8)."""

    scope = 'linking_code'


class LinkingCodeIPThrottle(ClientIPMixin, SimpleRateThrottle):
    """Guessing linking codes from many parent accounts on one IP (M-8)."""

    scope = 'linking_code'
    cache_format = 'throttle_%(scope)s_ip_%(ident)s'

    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }


class TranscriptVerifyThrottle(ClientIPMixin, SimpleRateThrottle):
    """The public transcript check: stops code guessing from one IP."""

    scope = 'transcript_verify'
    cache_format = 'throttle_%(scope)s_ip_%(ident)s'

    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }


class ClientIPAnonRateThrottle(ClientIPMixin, AnonRateThrottle):
    """Default anonymous throttle keyed on the real client IP."""


class ClientIPUserRateThrottle(ClientIPMixin, UserRateThrottle):
    """Default per-user throttle (anonymous fallback keyed on real IP)."""
