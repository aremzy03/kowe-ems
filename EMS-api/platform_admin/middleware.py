"""
Header- and JWT-based tenant resolution.

Replaces django-tenants' ``TenantMainMiddleware`` (Host → schema). The API is
a single host; the school schema is selected per request from:

1. A valid JWT ``tenant_schema`` claim (access Bearer or refresh cookie)
2. Else ``X-Tenant-Slug``, looked up against Domain / Tenant
3. Else public schema for platform/webhook/auth/admin paths, or 400
"""

from __future__ import annotations

import json

from django.conf import settings
from django.db import connection
from django.http import HttpResponse
from django_tenants.utils import get_public_schema_name, get_tenant_model
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import UntypedToken

from platform_admin.tenancy import (
    TENANT_SLUG_HEADER,
    is_public_schema_name,
    normalize_tenant_slug,
    resolve_tenant_from_schema_name,
    resolve_tenant_from_slug,
)

# Paths that may run on the public schema without a tenant signal.
# ``/admin`` (no trailing slash) is public too, so CommonMiddleware can
# APPEND_SLASH to ``/admin/`` instead of this middleware returning 400.
_PUBLIC_PATH_PREFIXES = (
    '/api/webhooks/',
    '/api/platform/',
    '/api/auth/',
    # Self-serve school signup (kowe.app/start): no school exists yet.
    '/api/signup/',
    # kowe.app/login school lookup: public, picks no school by header.
    '/api/schools/',
)

# Pre-login endpoints pick the school from ``X-Tenant-Slug`` only. A stale
# refresh cookie (path /api/auth/) or Bearer token from another school or
# the platform app must not decide which school a login, signup, or invite
# accept runs against (audit M-12).
# Health checks skip tenant resolution entirely: no query, no header or JWT
# lookup. Liveness must answer while the database is down, and Docker,
# Dokploy and UptimeRobot send no tenant signal.
_HEALTH_PATH_PREFIX = '/api/health/'

_HEADER_ONLY_PATH_PREFIXES = (
    '/api/auth/login/',
    '/api/auth/csrf/',
    '/api/auth/password/reset/',
    '/api/memberships/parents/signup/',
    '/api/memberships/invites/accept/',
    # Self-serve signup hand-off: the ticket names its school; so must the header.
    '/api/auth/handoff/',
)

_MISSING_DETAIL = 'Tenant identification required'
_UNKNOWN_SLUG_DETAIL = 'Unknown tenant.'
_INVALID_CLAIM_DETAIL = 'Invalid tenant claim in token.'
_MISMATCH_DETAIL = 'This session belongs to a different school. Log in again.'


def _json_error(detail: str, status: int) -> HttpResponse:
    payload = json.dumps({'detail': detail})
    return HttpResponse(payload, status=status, content_type='application/json')


def _bearer_token(request) -> str:
    header = request.META.get('HTTP_AUTHORIZATION') or ''
    if not header.lower().startswith('bearer '):
        return ''
    return header.split(' ', 1)[1].strip()


def _decode_untyped(raw: str):
    if not raw:
        return None
    try:
        return UntypedToken(raw)
    except (TokenError, KeyError, TypeError, ValueError):
        return None


def _jwt_from_request(request):
    """
    Return a verified JWT payload or None.

    Expired / malformed tokens are treated as absent (fall through to header),
    not as an auth error — DRF JWT authentication still 401s the view.
    """
    token = _decode_untyped(_bearer_token(request))
    if token is not None:
        return token
    cookie_name = getattr(settings, 'AUTH_REFRESH_COOKIE_NAME', 'refresh_token')
    return _decode_untyped(request.COOKIES.get(cookie_name) or '')


def _admin_prefix() -> str:
    return '/' + getattr(settings, 'DJANGO_ADMIN_PATH', 'admin/').strip('/')


def _is_public_path(path: str) -> bool:
    admin_prefix = _admin_prefix()
    # ``/admin`` (no slash) stays public so CommonMiddleware can APPEND_SLASH.
    if path == admin_prefix or path.startswith(admin_prefix + '/'):
        return True
    return any(path.startswith(prefix) for prefix in _PUBLIC_PATH_PREFIXES)


def _is_header_only_path(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in _HEADER_ONLY_PATH_PREFIXES)


class HeaderTenantMiddleware:
    """
    Set ``connection`` schema and ``request.tenant``.

    Runs after SecurityMiddleware and WhiteNoise (neither touches the DB)
    and before CORS / sessions / auth, so views and later middleware see
    the correct search_path. OPTIONS is forced public so CORS preflight
    can succeed without tenant headers.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Public schema until a school claim or slug selects one.
        # ``request.tenant`` must be an object with ``schema_name``: django-tenants'
        # ``is_public_schema`` tag reads it, and ``None`` crashes the admin index.
        connection.set_schema_to_public()
        request.tenant = connection.tenant

        if request.path.startswith(_HEALTH_PATH_PREFIX):
            return self.get_response(request)

        if request.method == 'OPTIONS':
            self._bind_public_tenant(request)
            return self.get_response(request)

        slug = normalize_tenant_slug(
            request.headers.get(TENANT_SLUG_HEADER)
            or request.META.get('HTTP_X_TENANT_SLUG')
        )
        slug_tenant = None
        if slug:
            slug_tenant = resolve_tenant_from_slug(slug)
            if slug_tenant is None:
                return _json_error(_UNKNOWN_SLUG_DETAIL, 400)

        jwt = None if _is_header_only_path(request.path) else _jwt_from_request(request)
        if jwt is not None:
            claim = jwt.get('tenant_schema')
            if not claim:
                return _json_error(_INVALID_CLAIM_DETAIL, 401)
            # Token and header must agree when both are sent (audit M-12).
            if slug_tenant is not None and slug_tenant.schema_name != claim:
                return _json_error(_MISMATCH_DETAIL, 401)
            if is_public_schema_name(claim):
                self._bind_public_tenant(request)
                return self.get_response(request)
            tenant = resolve_tenant_from_schema_name(claim)
            if tenant is None:
                return _json_error(_INVALID_CLAIM_DETAIL, 401)
            self._activate_tenant(request, tenant)
            return self.get_response(request)

        if slug_tenant is not None:
            self._activate_tenant(request, slug_tenant)
            return self.get_response(request)

        if _is_public_path(request.path):
            self._bind_public_tenant(request)
            return self.get_response(request)

        return _json_error(_MISSING_DETAIL, 400)

    @staticmethod
    def _bind_public_tenant(request):
        """
        Attach the public tenant for a request that stays on the public schema.

        Prefer the real public ``Tenant`` row (what Host middleware would set).
        If that row does not exist, keep the ``FakeTenant`` already installed by
        ``connection.set_schema_to_public()`` — it has ``schema_name`` equal to
        ``get_public_schema_name()``, which is all ``is_public_schema`` checks.
        """
        public_name = get_public_schema_name()
        tenant = get_tenant_model().objects.filter(schema_name=public_name).first()
        if tenant is None:
            request.tenant = connection.tenant
            return
        connection.set_tenant(tenant)
        request.tenant = tenant

    @staticmethod
    def _activate_tenant(request, tenant):
        request.tenant = tenant
        connection.set_tenant(tenant)
