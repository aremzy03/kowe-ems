"""PUT /api/auth/analytics-consent/, the consent history, and what it allows."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from posthog import contexts
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import AnalyticsConsentRecord
from accounts.two_factor import stamp_tenant_claims
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/auth/analytics-consent/'
ME_URL = '/api/auth/me/'


class AnalyticsConsentTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(email='parent-ac@example.com', password='x')
        self.other = User.objects.create_user(email='other-ac@example.com', password='x')
        SchoolMembership.objects.create(
            user=self.user, role=SchoolMembership.Role.PARENT, is_active=True,
        )
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.user)

    def _put(self, granted, version='2026-12-24'):
        return self.api.put(URL, {'granted': granted, 'notice_version': version}, format='json')

    def test_nobody_has_accepted_until_they_answer(self):
        self.assertIsNone(self.api.get(ME_URL).data['analytics_consent'])

    def test_accept_then_withdraw_keeps_both_answers(self):
        self.assertEqual(self._put(True).data, {'analytics_consent': True})
        self.assertIs(self.api.get(ME_URL).data['analytics_consent'], True)
        self.assertEqual(self._put(False).data, {'analytics_consent': False})
        self.user.refresh_from_db()
        self.assertIs(self.user.analytics_consent, False)
        self.assertEqual(
            list(
                AnalyticsConsentRecord.objects.order_by('id').values_list(
                    'user_id', 'granted', 'notice_version'
                )
            ),
            [(self.user.pk, True, '2026-12-24'), (self.user.pk, False, '2026-12-24')],
        )
        self.other.refresh_from_db()
        self.assertIsNone(self.other.analytics_consent)

    def test_an_unclear_answer_is_refused(self):
        for body in (
            {},
            {'granted': True},
            {'notice_version': 'v'},
            {'granted': None, 'notice_version': 'v'},
        ):
            with self.subTest(body=body):
                response = self.api.put(URL, body, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(AnalyticsConsentRecord.objects.exists())

    def test_signed_out_is_refused(self):
        self.api.force_authenticate(user=None)
        self.assertEqual(self._put(True).status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(POSTHOG_ENABLED=True)
    def test_browser_ids_survive_authentication_only_after_accepting(self):
        """The real token path: errors in the view use whatever ids are left."""
        token = AccessToken.for_user(self.user)
        stamp_tenant_claims(token)
        api = APIClient()
        set_tenant_slug(api, self.tenant)
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {token}', **{
            'HTTP_X_POSTHOG_DISTINCT_ID': str(self.user.pk),
            'HTTP_X_POSTHOG_SESSION_ID': 'session-1',
        })
        seen = []

        def spy(user, membership=None):
            seen.append((contexts.get_context_distinct_id(), contexts.get_context_session_id()))
            return {}

        for choice, expected in (
            (None, ('', '')), (False, ('', '')), (True, (str(self.user.pk), 'session-1')),
        ):
            with self.subTest(choice=choice), mock.patch('accounts.views.serialize_me', spy):
                User.objects.filter(pk=self.user.pk).update(analytics_consent=choice)
                response = api.get(ME_URL)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(seen.pop(), expected)
