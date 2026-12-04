"""
Bursar sign-in with 2FA required, end to end (item 10i).

Local settings leave ``REQUIRE_ADMIN_2FA`` off, so this walks the same
path production forces on: password → pre-2FA token → enrol → full
tokens → finance access, then a second sign-in that asks for the code.
"""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
PASSWORD = 'Bursar-Pass-2026!'


def _code(device):
    return f'{totp(device.bin_key, device.step, device.t0, device.digits):06d}'


def _clear_throttle(device):
    """django-otp delays the next try after a wrong code; the test doesn't wait."""
    TOTPDevice.objects.filter(pk=device.pk).update(
        throttling_failure_count=0, throttling_failure_timestamp=None,
    )


class BursarTwoFactorFlowTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.bursar = User.objects.create_user(email='bursar-2fa@example.com', password=PASSWORD)
        SchoolMembership.objects.create(user=self.bursar, role=SchoolMembership.Role.BURSAR, is_active=True)

    def _client(self):
        client = APIClient()
        set_tenant_slug(client, self.tenant)
        return client

    def _login(self, client):
        res = client.post('/api/auth/login/', {'email': self.bursar.email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    @override_settings(REQUIRE_ADMIN_2FA=True)
    def test_enrol_then_sign_in_with_code(self):
        client = self._client()
        first = self._login(client)
        self.assertTrue(first['requires_2fa'])
        self.assertTrue(first['enrollment_required'])
        self.assertNotIn('access', first)

        # The pre-2FA token opens enrolment but not the finance API.
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {first['pre_auth_token']}")
        self.assertIn(client.get('/api/finance/invoices/').status_code, (401, 403))
        enroll = client.post('/api/auth/2fa/enroll/')
        self.assertEqual(enroll.status_code, 200, enroll.data)
        device = TOTPDevice.objects.get(user=self.bursar, confirmed=False)
        self.assertEqual(
            client.post('/api/auth/2fa/enroll/confirm/', {'totp_code': '000000'}, format='json').status_code,
            400,
        )
        _clear_throttle(device)
        cache.clear()
        done = client.post('/api/auth/2fa/enroll/confirm/', {'totp_code': _code(device)}, format='json')
        self.assertEqual(done.status_code, 200, done.data)
        self.assertEqual(done.data['role'], 'bursar')
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {done.data['access']}")
        self.assertEqual(client.get('/api/finance/invoices/').status_code, 200)

        # Second sign-in: no enrolment, a code is required.
        device.refresh_from_db()
        TOTPDevice.objects.filter(pk=device.pk).update(last_t=-1)  # same 30s window as above
        cache.clear()  # auth throttle buckets; a real user waits between sign-ins
        again = self._client()
        second = self._login(again)
        self.assertEqual((second['requires_2fa'], second['enrollment_required']), (True, False))
        bad = again.post('/api/auth/2fa/verify/', {
            'pre_auth_token': second['pre_auth_token'], 'totp_code': '000000',
        }, format='json')
        self.assertEqual(bad.status_code, 400)
        _clear_throttle(device)
        cache.clear()
        device.refresh_from_db()
        ok = again.post('/api/auth/2fa/verify/', {
            'pre_auth_token': second['pre_auth_token'], 'totp_code': _code(device),
        }, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)
        again.credentials(HTTP_AUTHORIZATION=f"Bearer {ok.data['access']}")
        self.assertEqual(again.get('/api/finance/invoices/').status_code, 200)
