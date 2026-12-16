"""
Self-serve signup, Prompt 2: start, resend, verify, purge
(EMS-Self-Serve-Signup-Playbook.md, D4/D10).
"""

import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from platform_admin.models import SchoolSignup
from platform_admin.signup import purge_stale_signups, signup_from_token

User = get_user_model()

START = '/api/signup/start/'
RESEND = '/api/signup/resend/'
VERIFY = '/api/signup/verify/'


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        connection.set_schema_to_public()
        # No X-Tenant-Slug, no auth: kowe.app calls these as a stranger.
        self.client_api = APIClient()

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _start(self, **body):
        payload = {
            'first_name': 'Ada',
            'last_name': 'Okafor',
            'email': 'ada@school.example',
            'phone': '0803 123 4567',
        }
        payload.update(body)
        response = self.client_api.post(START, payload, format='json')
        connection.set_schema_to_public()
        return response

    def _verify(self, signup_id, code):
        response = self.client_api.post(
            VERIFY, {'signup_id': signup_id, 'code': code}, format='json',
        )
        connection.set_schema_to_public()
        return response

    @staticmethod
    def _last_code():
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].subject).group(1)


class StartTests(_Base):
    def test_start_saves_details_and_emails_a_hashed_code(self):
        response = self._start()
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertEqual(set(response.data), {'signup_id'})
        row = SchoolSignup.objects.get(pk=response.data['signup_id'])
        self.assertEqual(row.status, 'pending')
        self.assertEqual(row.email, 'ada@school.example')
        self.assertEqual(row.phone, '+2348031234567')
        self.assertEqual(len(mail.outbox), 1)
        code = self._last_code()
        self.assertEqual(mail.outbox[0].to, ['ada@school.example'])
        self.assertIn(code, mail.outbox[0].body)
        self.assertNotIn(code, row.code_hash)
        self.assertEqual(len(row.code_hash), 64)
        self.assertFalse(User.objects.filter(email='ada@school.example').exists())

    def test_known_and_unknown_emails_get_the_same_answer(self):
        User.objects.create_user(email='known@school.example', password='pass12345')
        known = self._start(email='known@school.example')
        unknown = self._start(email='new@school.example')
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(set(known.data), set(unknown.data))
        self.assertEqual(len(mail.outbox), 2)

    def test_starting_again_replaces_the_pending_row(self):
        first = self._start()
        second = self._start(email='ADA@school.example')
        self.assertNotEqual(first.data['signup_id'], second.data['signup_id'])
        self.assertEqual(SchoolSignup.objects.filter(email='ada@school.example').count(), 1)

    def test_rejects_non_nigerian_phone_and_missing_names(self):
        for phone in ('+447700900123', '12345', 'call me'):
            response = self._start(phone=phone)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, phone)
            self.assertIn('phone', response.data)
        self.assertEqual(self._start(first_name='').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SchoolSignup.objects.exists())

    def test_email_failure_is_503(self):
        with mock.patch(
            'platform_admin.signup.EmailMultiAlternatives.send', side_effect=OSError('smtp down'),
        ):
            response = self._start()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_one_email_address_is_limited_across_ips(self):
        for _ in range(5):
            self.assertEqual(self._start().status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(self._start().status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class TurnstileTests(_Base):
    def setUp(self):
        super().setUp()
        # Class-level override_settings doesn't reach TenantTestCase here.
        self.enterContext(override_settings(TURNSTILE_SECRET_KEY='secret'))

    def _cloudflare(self, success):
        response = mock.Mock()
        response.json.return_value = {'success': success}
        return mock.patch('platform_admin.signup.requests.post', return_value=response)

    def test_missing_token_is_refused(self):
        response = self._start()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('turnstile_token', response.data)
        self.assertEqual(mail.outbox, [])

    def test_failed_check_is_refused(self):
        with self._cloudflare(False):
            response = self._start(turnstile_token='tok')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SchoolSignup.objects.exists())

    def test_cloudflare_unreachable_fails_closed(self):
        with mock.patch('platform_admin.signup.requests.post', side_effect=OSError):
            response = self._start(turnstile_token='tok')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_passed_check_goes_through(self):
        with self._cloudflare(True) as post:
            response = self._start(turnstile_token='tok')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(post.call_args.kwargs['data']['secret'], 'secret')
        self.assertEqual(post.call_args.kwargs['data']['response'], 'tok')


class VerifyTests(_Base):
    def setUp(self):
        super().setUp()
        self.signup_id = self._start().data['signup_id']
        self.code = self._last_code()

    def _wrong(self):
        return '000000' if self.code != '000000' else '111111'

    def test_right_code_verifies_and_returns_a_token(self):
        response = self._verify(self.signup_id, self.code)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data['existing_account'])
        self.assertEqual(response.data['first_name'], 'Ada')
        row = signup_from_token(response.data['signup_token'])
        self.assertEqual(str(row.pk), self.signup_id)
        self.assertEqual(row.status, 'verified')
        self.assertIsNotNone(row.verified_at)
        self.assertFalse(User.objects.filter(email='ada@school.example').exists())
        # A refresh mid-flow can verify again with the same code.
        self.assertEqual(self._verify(self.signup_id, self.code).status_code, status.HTTP_200_OK)

    def test_existing_account_is_revealed_only_after_the_code(self):
        User.objects.create_user(email='ada@school.example', password='pass12345')
        response = self._verify(self.signup_id, self.code)
        self.assertTrue(response.data['existing_account'])

    def test_code_with_spaces_is_accepted(self):
        spaced = f'{self.code[:3]} {self.code[3:]}'
        self.assertEqual(self._verify(self.signup_id, spaced).status_code, status.HTTP_200_OK)

    def test_wrong_code_counts_down_then_kills_the_code(self):
        for left in (4, 3, 2, 1):
            response = self._verify(self.signup_id, self._wrong())
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.data['attempts_left'], left)
        last = self._verify(self.signup_id, self._wrong())
        self.assertNotIn('attempts_left', last.data)
        self.assertIn('Too many', last.data['code'])
        dead = self._verify(self.signup_id, self.code)
        self.assertEqual(dead.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(SchoolSignup.objects.get(pk=self.signup_id).status, 'pending')

    def test_expired_code_is_refused(self):
        SchoolSignup.objects.filter(pk=self.signup_id).update(
            code_expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self._verify(self.signup_id, self.code)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('expired', response.data['code'])

    def test_unknown_signup_looks_like_a_wrong_code(self):
        import uuid

        response = self._verify(str(uuid.uuid4()), self.code)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("isn't right", response.data['code'])

    def test_tampered_or_expired_token_names_nothing(self):
        token = self._verify(self.signup_id, self.code).data['signup_token']
        self.assertIsNone(signup_from_token(token + 'x'))
        with override_settings(SIGNUP_TOKEN_MAX_AGE_SECONDS=-1):
            self.assertIsNone(signup_from_token(token))


class ResendTests(_Base):
    def setUp(self):
        super().setUp()
        self.signup_id = self._start().data['signup_id']
        self.code = self._last_code()

    def _resend(self, signup_id=None):
        response = self.client_api.post(
            RESEND, {'signup_id': signup_id or self.signup_id}, format='json',
        )
        connection.set_schema_to_public()
        return response

    def test_resend_waits_for_the_cooldown(self):
        self.assertEqual(self._resend().status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(len(mail.outbox), 1)

    def test_resend_after_cooldown_replaces_the_code(self):
        SchoolSignup.objects.filter(pk=self.signup_id).update(
            code_sent_at=timezone.now() - timedelta(minutes=2), code_attempts=3,
        )
        self.assertEqual(self._resend().status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(len(mail.outbox), 2)
        new_code = self._last_code()
        self.assertEqual(SchoolSignup.objects.get(pk=self.signup_id).code_attempts, 0)
        if new_code != self.code:
            self.assertEqual(
                self._verify(self.signup_id, self.code).status_code, status.HTTP_400_BAD_REQUEST,
            )
        self.assertEqual(self._verify(self.signup_id, new_code).status_code, status.HTTP_200_OK)

    def test_unknown_signup_gets_the_same_answer(self):
        import uuid

        response = self._resend(str(uuid.uuid4()))
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(len(mail.outbox), 1)


class PurgeTests(_Base):
    def test_purge_drops_old_unfinished_rows_only(self):
        now = timezone.now()
        old = now - timedelta(hours=25)

        def row(email, state, created_at):
            signup = SchoolSignup.objects.create(
                email=email, first_name='A', last_name='B', phone='+2348031234567',
                status=state, code_hash='x', code_sent_at=now, code_expires_at=now,
            )
            SchoolSignup.objects.filter(pk=signup.pk).update(created_at=created_at)
            return signup.pk

        gone = [row('p@x.example', 'pending', old), row('v@x.example', 'verified', old),
                row('f@x.example', 'failed', old)]
        kept = [row('r@x.example', 'ready', old), row('new@x.example', 'pending', now)]
        self.assertEqual(purge_stale_signups(), 3)
        self.assertFalse(SchoolSignup.objects.filter(pk__in=gone).exists())
        self.assertEqual(SchoolSignup.objects.filter(pk__in=kept).count(), 2)

    def test_beat_task_runs_the_purge(self):
        from platform_admin.tasks import purge_stale_signups as task

        self.assertEqual(task.apply().get(), 0)
