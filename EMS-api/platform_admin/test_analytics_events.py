"""PostHog event from the platform: school_provisioned."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from config.analytics_testing import AnalyticsCaptureMixin

User = get_user_model()
TENANTS_URL = '/api/platform/tenants/'


class ProvisionEventTests(AnalyticsCaptureMixin, TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.operator = User.objects.create_user(
            email='ops-ev@example.com', password='x', is_platform_admin=True,
        )
        self.accept_analytics(self.operator)
        self.public = APIClient()
        self.public.force_authenticate(user=self.operator)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _post(self, slug):
        from platform_admin.models import Tenant

        # No real schema in the SQLite test transaction (see test_tenant_management).
        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.services._send_admin_invite', return_value=(None, True),
        ):
            with self.committed():
                response = self.public.post(
                    TENANTS_URL,
                    {'school_name': 'Green Field', 'slug': slug, 'admin_email': 'head@new.example'},
                    format='json',
                )
        connection.set_tenant(self.tenant)
        return response

    @override_settings(TENANT_ROOT_DOMAIN='schools.example')
    def test_school_provisioned_names_the_new_school(self):
        response = self._post('green-field')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assert_event(
            'school_provisioned',
            distinct_id=self.operator.pk,
            properties={'slug': 'green-field', 'source': 'platform'},
            school='green-field',
        )
        self.sdk.group_identify.assert_called_once()
        group_type, key, props = self.sdk.group_identify.call_args.args
        self.assertEqual((group_type, key), ('school', 'green-field'))
        self.assertEqual(props['name'], 'Green Field')

    def test_rejected_slug_sends_nothing(self):
        response = self._post('A')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.sdk.capture.assert_not_called()
        self.sdk.group_identify.assert_not_called()
