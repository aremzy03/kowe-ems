"""Staff account security: 2FA status, own re-enrolment, admin 2FA reset."""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from memberships.models import MembershipAuditLog, SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
MEMBERS_URL = '/api/memberships/members/'


def _code(device):
    return f'{totp(device.bin_key, device.step, device.t0, device.digits):06d}'


def _confirmed_device(user):
    return TOTPDevice.objects.create(user=user, name='default', confirmed=True)


class AdminTwoFactorResetTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # auth throttle buckets are shared across tests
        connection.set_tenant(self.tenant)
        self.admin = User.objects.create_user(email='a1@example.com', password='pass12345')
        self.admin_m = SchoolMembership.objects.create(
            user=self.admin, role=SchoolMembership.Role.ADMIN,
        )
        self.bursar = User.objects.create_user(email='b1@example.com', password='pass12345')
        self.bursar_m = SchoolMembership.objects.create(
            user=self.bursar, role=SchoolMembership.Role.BURSAR,
        )
        _confirmed_device(self.bursar)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def _reset(self, user, membership):
        self.api.force_authenticate(user=user)
        return self.api.post(f'{MEMBERS_URL}{membership.pk}/reset-2fa/')

    def test_admin_resets_another_members_2fa_and_it_is_logged(self):
        response = self._reset(self.admin, self.bursar_m)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(TOTPDevice.objects.filter(user=self.bursar).exists())
        entry = MembershipAuditLog.objects.get(
            action=MembershipAuditLog.Action.TWO_FACTOR_RESET,
        )
        self.assertEqual(entry.actor_id, self.admin.pk)
        self.assertEqual(entry.membership_id, self.bursar_m.pk)

    def test_admin_cannot_reset_own_2fa(self):
        _confirmed_device(self.admin)
        response = self._reset(self.admin, self.admin_m)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(TOTPDevice.objects.filter(user=self.admin).exists())
        self.assertFalse(MembershipAuditLog.objects.exists())

    def test_non_admin_cannot_reset(self):
        response = self._reset(self.bursar, self.admin_m)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_list_shows_two_factor_flag(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.get(MEMBERS_URL)
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        flags = {row['email']: row['has_two_factor'] for row in rows}
        self.assertEqual(flags, {'a1@example.com': False, 'b1@example.com': True})

    def test_role_change_is_logged(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.patch(
            f'{MEMBERS_URL}{self.bursar_m.pk}/', {'role': 'teacher'}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        entry = MembershipAuditLog.objects.get(action=MembershipAuditLog.Action.ROLE_CHANGED)
        self.assertEqual(entry.details, {'before': 'bursar', 'after': 'teacher'})


class OwnTwoFactorTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # auth throttle buckets are shared across tests
        connection.set_tenant(self.tenant)
        self.user = User.objects.create_user(email='own@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.user, role=SchoolMembership.Role.ADMIN)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.user)

    def test_status_reports_enrollment(self):
        response = self.api.get('/api/auth/2fa/status/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['enrolled'])
        self.assertTrue(response.data['applies_to_role'])
        _confirmed_device(self.user)
        self.assertTrue(self.api.get('/api/auth/2fa/status/').data['enrolled'])

    def test_reenroll_needs_password_and_current_code(self):
        old = _confirmed_device(self.user)
        bad_password = self.api.post(
            '/api/auth/2fa/reenroll/',
            {'current_password': 'nope', 'totp_code': _code(old)},
            format='json',
        )
        self.assertEqual(bad_password.status_code, status.HTTP_400_BAD_REQUEST)
        no_code = self.api.post(
            '/api/auth/2fa/reenroll/', {'current_password': 'pass12345'}, format='json',
        )
        self.assertEqual(no_code.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('totp_code', no_code.data)

    def test_reenroll_replaces_old_device_only_after_confirm(self):
        old = _confirmed_device(self.user)
        start = self.api.post(
            '/api/auth/2fa/reenroll/',
            {'current_password': 'pass12345', 'totp_code': _code(old)},
            format='json',
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        self.assertIn('qr_code', start.data)
        # Old device still works until the new one is confirmed.
        self.assertTrue(TOTPDevice.objects.filter(pk=old.pk, confirmed=True).exists())

        new = TOTPDevice.objects.get(user=self.user, confirmed=False)
        wrong = self.api.post(
            '/api/auth/2fa/reenroll/confirm/', {'totp_code': '000000'}, format='json',
        )
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        # A wrong code starts django-otp's back-off; clear it for the next try.
        new.refresh_from_db()
        new.throttle_reset()

        done = self.api.post(
            '/api/auth/2fa/reenroll/confirm/', {'totp_code': _code(new)}, format='json',
        )
        self.assertEqual(done.status_code, status.HTTP_200_OK, done.data)
        self.assertTrue(done.data['enrolled'])
        self.assertFalse(TOTPDevice.objects.filter(pk=old.pk).exists())
        self.assertTrue(TOTPDevice.objects.get(pk=new.pk).confirmed)

    def test_first_setup_needs_only_password(self):
        start = self.api.post(
            '/api/auth/2fa/reenroll/', {'current_password': 'pass12345'}, format='json',
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
