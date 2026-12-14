"""Sign-in limits: room for a whole school on one connection, strict per account, inbox and user."""

from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from memberships.models import SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()
LOGIN = '/api/auth/login/'
RESET = '/api/auth/password/reset/'
SIGNUP = '/api/memberships/parents/signup/'
CHANGE = '/api/auth/password/change/'
ACCEPT = '/api/memberships/invites/accept/'
PASSWORD = 'Correct-Horse-9'
RATES = 'rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES'


def rates(**changes):
    return mock.patch(RATES, {**settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], **changes})


class AuthLimitTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        cache.clear()
        self.addCleanup(cache.clear)

    def _user(self, name, role=SchoolMembership.Role.TEACHER):
        user = User.objects.create_user(email=f'{name}@example.com', password=PASSWORD)
        SchoolMembership.objects.create(user=user, role=role)
        return user

    def _post(self, url, body, *, user=None, ip='203.0.113.9'):
        api = APIClient(REMOTE_ADDR=ip)
        set_tenant_slug(api, self.tenant)
        if user is not None:
            api.force_authenticate(user=user)
        return api.post(url, body, format='json')

    def test_a_staff_room_can_sign_in_together(self):
        staff = [self._user(f'staff{i}') for i in range(20)]
        codes = [self._post(LOGIN, {'email': u.email, 'password': PASSWORD}).status_code for u in staff]
        self.assertEqual(codes, [200] * 20)

    def test_one_connection_is_still_limited(self):
        with rates(auth='3/min'):
            codes = [self._post(LOGIN, {'email': f'x{i}@example.com', 'password': 'bad'}).status_code for i in range(4)]
            elsewhere = self._post(LOGIN, {'email': 'x@example.com', 'password': 'bad'}, ip='203.0.113.10')
        self.assertEqual(codes, [401, 401, 401, 429])
        self.assertEqual(elsewhere.status_code, 401)

    def test_ten_wrong_passwords_lock_the_account_not_the_connection(self):
        target, colleague = self._user('target'), self._user('colleague')
        codes = [self._post(LOGIN, {'email': target.email, 'password': 'bad'}).status_code for _ in range(11)]
        self.assertEqual(codes, [401] * 10 + [429])
        other_ip = self._post(LOGIN, {'email': target.email, 'password': PASSWORD}, ip='203.0.113.10')
        self.assertEqual(other_ip.status_code, 429)
        self.assertEqual(self._post(LOGIN, {'email': colleague.email, 'password': PASSWORD}).status_code, 200)

    def test_one_inbox_gets_five_reset_emails_an_hour_from_anywhere(self):
        user, other = self._user('inbox'), self._user('other')
        spellings = [user.email, user.email.upper(), f' {user.email} ']
        codes = [self._post(RESET, {'email': spellings[i % 3]}, ip=f'203.0.113.{i}').status_code for i in range(7)]
        self.assertEqual(codes, [200] * 5 + [429] * 2)
        self.assertEqual(len(mail.outbox), 5)
        self.assertEqual(self._post(RESET, {'email': other.email}).status_code, 200)

    def test_the_email_limit_does_not_reveal_accounts(self):
        codes = [self._post(RESET, {'email': 'nobody@example.com'}).status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])

    def test_signup_emails_have_their_own_count(self):
        codes = [self._post(SIGNUP, {'email': 'parent@example.com'}).status_code for _ in range(6)]
        self.assertEqual(codes, [202] * 5 + [429])
        self.assertEqual(self._post(RESET, {'email': 'parent@example.com'}).status_code, 200)

    def test_a_request_without_a_usable_email_is_a_normal_error(self):
        for body in ({}, {'email': ['a', 'b']}, {'email': None}, ['a']):
            self.assertEqual(self._post(RESET, body).status_code, 400, body)

    def test_password_checks_while_signed_in_are_limited_per_user(self):
        a, b = self._user('a'), self._user('b')
        body = {'current_password': 'bad', 'new_password': 'Another-Horse-7'}
        codes = [self._post(CHANGE, body, user=a, ip=f'203.0.113.{i}').status_code for i in range(6)]
        self.assertEqual(codes, [400] * 5 + [429])
        self.assertEqual(self._post(CHANGE, body, user=b).status_code, 400)

    @override_settings(LOGIN_MAX_FAILURES=3)
    def test_guessing_a_password_through_an_invite_locks_the_account(self):
        owner = User.objects.create_user(email='elsewhere@example.com', password=PASSWORD)
        invite = StaffInvite.objects.create(
            email=owner.email, role=StaffInvite.Role.TEACHER, invited_by=self._user('admin', SchoolMembership.Role.ADMIN),
            expires_at=timezone.now() + timedelta(days=1),
        )
        # Opening the form without a password yet is not a guess.
        for _ in range(4):
            self.assertIn('password', self._post(ACCEPT, {'token': str(invite.token)}).data)
        for _ in range(3):
            self.assertEqual(self._post(ACCEPT, {'token': str(invite.token), 'password': 'bad'}).status_code, 400)
        locked = self._post(ACCEPT, {'token': str(invite.token), 'password': PASSWORD})
        self.assertEqual(locked.status_code, 429)
        cache.clear()
        self.assertEqual(self._post(ACCEPT, {'token': str(invite.token), 'password': PASSWORD}).status_code, 200)
