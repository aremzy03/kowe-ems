"""Signing up signs you in: staff invite accept and parent signup confirm return a session."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from memberships.models import SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()
ACCEPT_URL = '/api/memberships/invites/accept/'
SIGNUP_URL = '/api/memberships/parents/signup/'
CONFIRM_URL = '/api/memberships/parents/signup/confirm/'
ME_URL = '/api/auth/me/'
COOKIE = settings.AUTH_REFRESH_COOKIE_NAME
PASSWORD = 'A-reasonably-long-pass-123'


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.admin = User.objects.create_user(email='head@example.com', password='pass12345')
        SchoolMembership.objects.create(
            user=self.admin, role=SchoolMembership.Role.ADMIN, is_active=True,
        )

    def _me_with(self, access):
        client = APIClient()
        set_tenant_slug(client, self.tenant)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        return client.get(ME_URL)


class StaffInviteSessionTests(_Base):
    def _accept(self, role, email='new.staff@example.com', password=PASSWORD):
        invite = StaffInvite.objects.create(email=email, role=role, invited_by=self.admin)
        return self.api.post(
            ACCEPT_URL,
            {'token': invite.token, 'password': password, 'first_name': 'Ngozi', 'last_name': 'Eze'},
            format='json',
        )

    def test_new_teacher_is_signed_in(self):
        response = self._accept(StaffInvite.Role.TEACHER)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        session = response.data['session']
        self.assertFalse(session['requires_2fa'])
        self.assertEqual(session['role'], 'teacher')
        self.assertEqual(session['me']['email'], 'new.staff@example.com')
        self.assertTrue(session['csrfToken'])
        self.assertTrue(response.cookies[COOKIE].value)
        me = self._me_with(session['access'])
        self.assertEqual(me.status_code, status.HTTP_200_OK, me.data)
        self.assertEqual(me.data['role'], 'teacher')

    @override_settings(REQUIRE_ADMIN_2FA=True)
    def test_new_bursar_goes_to_2fa_enrollment_not_a_full_session(self):
        response = self._accept(StaffInvite.Role.BURSAR)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        session = response.data['session']
        self.assertTrue(session['requires_2fa'])
        self.assertTrue(session['enrollment_required'])
        self.assertTrue(session['pre_auth_token'])
        self.assertNotIn('access', session)
        self.assertNotIn(COOKIE, response.cookies)
        # The hand-off token is not a working session.
        me = self._me_with(session['pre_auth_token'])
        self.assertIn(me.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    @override_settings(REQUIRE_ADMIN_2FA=True)
    def test_admin_with_an_authenticator_goes_to_2fa_verify(self):
        existing = User.objects.create_user(email='deputy@example.com', password=PASSWORD)
        TOTPDevice.objects.create(user=existing, name='phone', confirmed=True)
        response = self._accept(StaffInvite.Role.ADMIN, email='deputy@example.com')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['session']['requires_2fa'])
        self.assertFalse(response.data['session']['enrollment_required'])

    def test_existing_account_with_its_password_is_signed_in(self):
        User.objects.create_user(email='moving@example.com', password=PASSWORD)
        response = self._accept(StaffInvite.Role.TEACHER, email='moving@example.com')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data['created_user'])
        self.assertEqual(response.data['session']['role'], 'teacher')
        self.assertTrue(response.cookies[COOKIE].value)

    def test_wrong_password_for_existing_account_gets_no_session(self):
        User.objects.create_user(email='moving@example.com', password=PASSWORD)
        response = self._accept(
            StaffInvite.Role.TEACHER, email='moving@example.com', password='not-the-password-1',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn(COOKIE, response.cookies)


class ParentSignupSessionTests(_Base):
    def _token(self):
        line = next(r for r in mail.outbox[-1].body.splitlines() if 'token=' in r)
        return line.split('token=', 1)[1].strip()

    def _signup(self, email):
        response = self.api.post(SIGNUP_URL, {'email': email}, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        return self._token()

    def test_new_parent_is_signed_in(self):
        token = self._signup('mum@example.com')
        response = self.api.post(CONFIRM_URL, {'token': token, 'password': PASSWORD}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        session = response.data['session']
        self.assertFalse(session['requires_2fa'])
        self.assertEqual(session['role'], 'parent')
        self.assertTrue(response.cookies[COOKIE].value)
        self.assertEqual(self._me_with(session['access']).data['role'], 'parent')

    def test_existing_account_must_sign_in_with_its_password(self):
        # Attached from the emailed link alone, so the link is not a login.
        User.objects.create_user(email='dad@example.com', password=PASSWORD)
        token = self._signup('dad@example.com')
        response = self.api.post(CONFIRM_URL, {'token': token}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertFalse(response.data['created_user'])
        self.assertIsNone(response.data['session'])
        self.assertNotIn(COOKIE, response.cookies)
