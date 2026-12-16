"""
Public school lookup for kowe.app/login (EMS-Marketing-Login-Playbook.md, D3).

kowe.app never signs anyone in. It asks this endpoint whether an address is a
school on Kowe and, if so, sends the visitor to that school's own login page.
School addresses are public (they are web addresses), so a lookup reveals no
more than visiting the address would. Unknown and inactive schools get the
same 404, so a paused school looks like a misspelt one.

``SchoolSearchView`` finds schools by name (EMS-School-Name-Search-Playbook.md,
D3): active schools whose admin lets them be found, at most three, always 200.
"""
import re

from django_tenants.utils import get_public_schema_name
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from accounts.throttles import ClientIPMixin
from platform_admin.search import search_schools
from platform_admin.tenancy import (
    frontend_origin_for_tenant,
    resolve_tenant_from_slug,
    tenant_slug_for,
)

# A slug, or a full domain such as ``bright-stars.kowe.app``.
_LOOKUP_INPUT = re.compile(r'^[a-z0-9][a-z0-9.-]{0,79}$')

NOT_FOUND = "We couldn't find a school at that address."


class SchoolLookupThrottle(ClientIPMixin, SimpleRateThrottle):
    scope = 'school_lookup'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class SchoolLookupView(APIView):
    """
    GET /api/schools/lookup/?slug=

    → 200 ``{slug, school_name, login_url}`` for an active school, where
    ``login_url`` is the school's own frontend ``/login``; else 404
    ``{detail}``. No auth, no tenant header.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [SchoolLookupThrottle]

    def get(self, request):
        raw = (request.query_params.get('slug') or '').strip().lower()[:80]
        tenant = resolve_tenant_from_slug(raw) if _LOOKUP_INPUT.match(raw) else None
        if tenant is None or tenant.schema_name == get_public_schema_name():
            return Response({'detail': NOT_FOUND}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {
                'slug': tenant_slug_for(tenant),
                'school_name': tenant.school_name,
                'login_url': f'{frontend_origin_for_tenant(tenant)}/login',
            }
        )


class SchoolSearchThrottle(ClientIPMixin, SimpleRateThrottle):
    scope = 'school_search'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


def _school_row(tenant):
    return {
        'slug': tenant_slug_for(tenant),
        'school_name': tenant.school_name,
        'state': tenant.state,
        'login_url': f'{frontend_origin_for_tenant(tenant)}/login',
    }


class SchoolSearchView(APIView):
    """
    GET /api/schools/search/?q=

    → 200 ``{results: [{slug, school_name, state, login_url}]}``: up to three
    active, listed schools whose name holds every word of ``q``. Empty when
    nothing matches or ``q`` is too short; never a count of the rest. No auth,
    no tenant header, not cached.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [SchoolSearchThrottle]

    def get(self, request):
        results = [_school_row(t) for t in search_schools(request.query_params.get('q'))]
        response = Response({'results': results})
        response['Cache-Control'] = 'no-store'
        return response
