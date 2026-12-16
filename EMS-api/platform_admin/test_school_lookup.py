"""
kowe.app/login school lookup (EMS-Marketing-Login-Playbook.md, Prompt 1, D3).
"""

from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from platform_admin.lookup_views import NOT_FOUND, SchoolLookupView
from platform_admin.tenancy import frontend_origin_for_tenant, tenant_slug_for

LOOKUP = '/api/schools/lookup/'


class SchoolLookupTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        connection.set_schema_to_public()
        # A stranger on kowe.app: no auth, no X-Tenant-Slug.
        self.client_api = APIClient()
        self.slug = tenant_slug_for(self.tenant)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _lookup(self, slug):
        response = self.client_api.get(LOOKUP, {'slug': slug})
        connection.set_schema_to_public()
        return response

    def _assert_not_found(self, response):
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data, {'detail': NOT_FOUND})

    def test_found_returns_name_slug_and_the_schools_own_login(self):
        response = self._lookup(self.slug)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            response.data,
            {
                'slug': self.slug,
                'school_name': self.tenant.school_name,
                'login_url': f'{frontend_origin_for_tenant(self.tenant)}/login',
            },
        )

    @override_settings(TENANT_FRONTEND_ORIGIN_TEMPLATE='https://{slug}.kowe.app')
    def test_login_url_follows_the_frontend_origin_setting(self):
        response = self._lookup(self.slug)
        self.assertEqual(response.data['login_url'], f'https://{self.slug}.kowe.app/login')

    def test_full_domain_schema_name_and_case_all_resolve(self):
        for raw in (self.domain.domain, self.tenant.schema_name, f'  {self.slug.upper()} '):
            with self.subTest(raw=raw):
                response = self._lookup(raw)
                self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
                self.assertEqual(response.data['slug'], self.slug)

    def test_unknown_empty_and_junk_are_404(self):
        for raw in ('no-such-school', '', '   ', '../etc', 'a b', '%', 'x' * 200):
            with self.subTest(raw=raw):
                self._assert_not_found(self._lookup(raw))

    def test_inactive_school_looks_like_an_unknown_one(self):
        type(self.tenant).objects.filter(pk=self.tenant.pk).update(is_active=False)
        self._assert_not_found(self._lookup(self.slug))

    def test_needs_no_tenant_header(self):
        response = self._lookup(self.slug)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertNotIn('HTTP_X_TENANT_SLUG', response.wsgi_request.META)

    def test_throttled_per_ip_on_its_own_scope(self):
        from django.conf import settings

        throttle = SchoolLookupView.throttle_classes[0]()
        self.assertEqual(throttle.scope, 'school_lookup')
        self.assertEqual(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['school_lookup'], '60/min')
        self.assertTrue(hasattr(throttle, 'get_ident'))
