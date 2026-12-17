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


# --- Prompt 3: address check, create, provisioning, status, retry ---------------

ADDRESS = '/api/signup/address-check/'
CREATE = '/api/signup/create/'
STATUS = '/api/signup/status/'
RETRY = '/api/signup/retry/'
GOOD_PASSWORD = 'Strong-pass-2026!'


class _CreateBase(_Base):
    def setUp(self):
        super().setUp()
        self.signup_id, self.token = self._verified('ada@school.example')

    def _verified(self, email):
        signup_id = self._start(email=email).data['signup_id']
        token = self._verify(signup_id, self._last_code()).data['signup_token']
        return signup_id, token

    def _create(self, token=None, run=True, **body):
        """POST create; ``run`` executes the queued task (on commit) inline."""
        from platform_admin.signup import provision

        payload = {
            'signup_token': token or self.token,
            'school_name': 'Bright Stars Academy',
            'slug': 'bright-stars',
            'sections': ['primary', 'jss'],
            'state': 'Lagos',
            'password': GOOD_PASSWORD,
            'terms_accepted': True,
        }
        payload.update(body)
        with mock.patch('platform_admin.tasks.provision_self_serve_school.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client_api.post(CREATE, payload, format='json')
            connection.set_schema_to_public()
            if run:
                for call in delay.call_args_list:
                    provision(call.args[0])
                    connection.set_schema_to_public()
        self.queued = delay.call_count
        return response

    def _into_test_school(self):
        """Provision into the test tenant (a real schema) instead of a new one."""
        return mock.patch('platform_admin.services.create_school', return_value=self.tenant)

    def _status(self, token=None):
        response = self.client_api.get(STATUS, HTTP_X_SIGNUP_TOKEN=token or self.token)
        connection.set_schema_to_public()
        return response

    def _row(self):
        return SchoolSignup.objects.get(pk=self.signup_id)


class AddressCheckTests(_CreateBase):
    def _check(self, slug):
        response = self.client_api.get(ADDRESS, {'slug': slug})
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data

    def test_free_reserved_bad_and_taken(self):
        self.assertEqual(self._check(' Bright-Stars '), {'slug': 'bright-stars', 'available': True, 'reason': ''})
        self.assertFalse(self._check('platform')['available'])
        self.assertIn('reserved', self._check('platform')['reason'])
        self.assertFalse(self._check('a')['available'])
        taken = self.tenant.schema_name.replace('_', '-')
        if len(taken) >= 3:
            self.assertFalse(self._check(taken)['available'])

    def test_address_held_by_a_school_being_created_is_taken(self):
        SchoolSignup.objects.filter(pk=self.signup_id).update(slug='held-school', status='provisioning')
        result = self._check('held-school')
        self.assertFalse(result['available'])
        self.assertEqual(result['reason'], 'A school already uses this address.')


class CreateTests(_CreateBase):
    def test_new_owner_gets_an_account_and_a_ready_school(self):
        from academics.models import ClassLevel, SchoolProfile
        from django_tenants.utils import tenant_context
        from memberships.models import MembershipAuditLog, SchoolMembership

        with self._into_test_school() as create, override_settings(
            PLATFORM_SIGNUP_NOTIFY_EMAIL=['ops@kowe.example'],
        ):
            response = self._create()
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertEqual(response.data, {'status': 'provisioning', 'slug': 'bright-stars'})
        self.assertEqual(self.queued, 1)
        kwargs = create.call_args.kwargs
        self.assertEqual((kwargs['slug'], kwargs['created_via']), ('bright-stars', 'self_serve'))
        # The school keeps its state, for name search (EMS-School-Name-Search-Playbook.md, D1).
        self.assertEqual(kwargs['state'], self._row().state)
        self.assertTrue(kwargs['state'])

        row = self._row()
        self.assertEqual(row.status, 'ready')
        self.assertEqual(row.tenant, self.tenant)
        self.assertEqual(row.sections, ['primary', 'jss'])
        self.assertIsNotNone(row.terms_accepted_at)
        owner = User.objects.get(email='ada@school.example')
        self.assertTrue(owner.check_password(GOOD_PASSWORD))
        self.assertEqual((owner.first_name, owner.last_name), ('Ada', 'Okafor'))

        with tenant_context(self.tenant):
            membership = SchoolMembership.objects.get(user=owner)
            self.assertEqual((membership.role, membership.is_active), ('admin', True))
            names = set(ClassLevel.objects.values_list('name', flat=True))
            self.assertTrue({'Primary 1', 'Primary 6', 'JSS1', 'JSS3'} <= names)
            self.assertNotIn('SS1', names)
            self.assertEqual(ClassLevel.objects.get(name='JSS1').arms.count(), 1)
            profile = SchoolProfile.load()
            self.assertEqual((profile.phone, profile.email), ('+2348031234567', 'ada@school.example'))
            self.assertTrue(MembershipAuditLog.objects.filter(action='school_created').exists())

        notice = [m for m in mail.outbox if m.to == ['ops@kowe.example']]
        self.assertEqual(len(notice), 1)
        self.assertIn('Bright Stars Academy', notice[0].subject)
        self.assertIn('+2348031234567', notice[0].body)

        ready = self._status().data
        self.assertEqual((ready['status'], ready['slug']), ('ready', 'bright-stars'))
        self.assertIn('/welcome?ticket=', ready['welcome_url'])

    def test_existing_account_needs_its_current_password(self):
        User.objects.create_user(email='ada@school.example', password='Old-pass-2025!')
        wrong = self._create(password='nope-nope-nope')
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('current password', wrong.data['password'])
        self.assertEqual(self.queued, 0)
        self.assertEqual(self._row().status, 'verified')
        with self._into_test_school():
            right = self._create(password='Old-pass-2025!')
        self.assertEqual(right.status_code, status.HTTP_202_ACCEPTED, right.data)
        self.assertEqual(User.objects.filter(email__iexact='ada@school.example').count(), 1)
        self.assertEqual(self._row().status, 'ready')

    def test_field_checks(self):
        response = self._create(
            school_name=' ', sections=['college'], state='Wakanda', terms_accepted=False,
            slug='api',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        for field in ('school_name', 'sections', 'state', 'terms_accepted', 'slug'):
            self.assertIn(field, response.data)
        weak = self._create(password='123')
        self.assertEqual(weak.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', weak.data)
        self.assertEqual(self.queued, 0)
        self.assertFalse(User.objects.filter(email='ada@school.example').exists())

    def test_bad_or_unverified_token_is_refused(self):
        self.assertEqual(self._create(token='junk').status_code, status.HTTP_400_BAD_REQUEST)
        SchoolSignup.objects.filter(pk=self.signup_id).update(status='pending')
        self.assertIn('signup_token', self._create().data)

    def test_held_address_blocks_another_owner_and_the_platform(self):
        from platform_admin.services import validate_new_slug
        from django.core.exceptions import ValidationError

        self._create(run=False)
        self.assertEqual(self._row().status, 'provisioning')
        _other_id, other_token = self._verified('bola@school.example')
        response = self._create(token=other_token)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['slug'], 'A school already uses this address.')
        with self.assertRaises(ValidationError):
            validate_new_slug('bright-stars')
        # Its own hold doesn't block the school being created.
        validate_new_slug('bright-stars', held_by=self._row())

    def test_database_refuses_a_second_hold_on_one_address(self):
        from django.db import IntegrityError, transaction

        SchoolSignup.objects.filter(pk=self.signup_id).update(slug='race', status='provisioning')
        other_id, _token = self._verified('bola@school.example')
        with self.assertRaises(IntegrityError), transaction.atomic():
            SchoolSignup.objects.filter(pk=other_id).update(slug='race', status='provisioning')

    def test_submitting_again_does_not_queue_twice(self):
        self._create(run=False)
        again = self._create(run=False)
        self.assertEqual(again.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(again.data['status'], 'provisioning')
        self.assertEqual(self.queued, 0)

    def test_owner_cap(self):
        now = timezone.now()
        for i in range(3):
            SchoolSignup.objects.create(
                email='ada@school.example', first_name='A', last_name='O', phone='+2348031234567',
                status='ready', slug=f'old-{i}', code_hash='x', code_sent_at=now, code_expires_at=now,
            )
        response = self._create()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Contact us', response.data['detail'])


class ProvisioningFailureTests(_CreateBase):
    def test_failure_frees_the_address_and_retry_finishes(self):
        with mock.patch(
            'platform_admin.services.create_school', side_effect=RuntimeError('migrations broke'),
        ):
            self._create()
        row = self._row()
        self.assertEqual(row.status, 'failed')
        self.assertIn('migrations broke', row.error_message)
        state = self._status().data
        self.assertEqual(state['status'], 'failed')
        self.assertIn('Try again', state['error'])
        from platform_admin.services import validate_new_slug
        validate_new_slug('bright-stars')  # free again

        with mock.patch('platform_admin.tasks.provision_self_serve_school.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client_api.post(RETRY, {'signup_token': self.token}, format='json')
            connection.set_schema_to_public()
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertEqual(delay.call_count, 1)
        from platform_admin.signup import provision
        with self._into_test_school():
            provision(delay.call_args.args[0])
        connection.set_schema_to_public()
        self.assertEqual(self._row().status, 'ready')

    def test_failure_after_the_school_exists_removes_it(self):
        from platform_admin.models import Tenant

        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.signup._set_up_inside_school', side_effect=RuntimeError('boom'),
        ):
            self._create()
        row = self._row()
        self.assertEqual(row.status, 'failed')
        self.assertIsNone(row.tenant)
        self.assertFalse(Tenant.objects.filter(schema_name='bright_stars').exists())

    def test_running_the_task_twice_is_harmless(self):
        from django_tenants.utils import tenant_context
        from memberships.models import SchoolMembership
        from platform_admin.signup import provision

        with self._into_test_school() as create:
            self._create()
            SchoolSignup.objects.filter(pk=self.signup_id).update(status='provisioning')
            provision(self.signup_id)  # school exists: only the in-school steps repeat
            connection.set_schema_to_public()
            provision(self.signup_id)  # ready: nothing happens
        connection.set_schema_to_public()
        self.assertEqual(create.call_count, 1)
        self.assertEqual(self._row().status, 'ready')
        with tenant_context(self.tenant):
            self.assertEqual(
                SchoolMembership.objects.filter(user__email='ada@school.example').count(), 1,
            )

    def test_stuck_provisioning_is_failed_on_status(self):
        self._create(run=False)
        SchoolSignup.objects.filter(pk=self.signup_id).update(
            updated_at=timezone.now() - timedelta(minutes=16),
        )
        self.assertEqual(self._status().data['status'], 'failed')

    def test_status_with_a_bad_token_is_404(self):
        self.assertEqual(self._status(token='junk').status_code, status.HTTP_404_NOT_FOUND)


# --- Prompt 4: hand-off ticket and /api/auth/handoff/ ---------------------------

HANDOFF = '/api/auth/handoff/'


class HandoffTests(_CreateBase):
    def setUp(self):
        super().setUp()
        with self._into_test_school():
            self._create()
        self.assertEqual(self._row().status, 'ready')

    def _ticket(self):
        from urllib.parse import parse_qs, urlparse

        body = self._status().data
        self.assertTrue(body['school_url'].startswith('http'))
        url = urlparse(body['welcome_url'])
        self.assertEqual(f'{url.scheme}://{url.netloc}', body['school_url'])
        self.assertEqual(url.path, '/welcome')
        return parse_qs(url.query)['ticket'][0]

    def _handoff(self, ticket, slug=True):
        from platform_admin.testing import set_tenant_slug

        client = APIClient()
        if slug:
            set_tenant_slug(client, self.tenant)
        response = client.post(HANDOFF, {'ticket': ticket}, format='json')
        connection.set_schema_to_public()
        return response

    def test_ticket_signs_the_owner_in_once(self):
        from django.conf import settings

        ticket = self._ticket()
        row = self._row()
        self.assertNotIn(ticket, row.handoff_hash)
        response = self._handoff(ticket)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data['requires_2fa'])
        self.assertEqual(response.data['role'], 'admin')
        self.assertEqual(response.data['school_name'], self.tenant.school_name)
        self.assertIn('access', response.data)
        self.assertIn(settings.AUTH_REFRESH_COOKIE_NAME, response.cookies)
        self.assertIsNotNone(self._row().handoff_used_at)

        again = self._handoff(ticket)
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(again.data['email'], 'ada@school.example')
        # Once used, status stops minting tickets and points at the school.
        after = self._status().data
        self.assertNotIn('welcome_url', after)
        self.assertIn('school_url', after)

    def test_admin_with_required_2fa_gets_the_2fa_handoff_not_a_token(self):
        self.enterContext(override_settings(REQUIRE_ADMIN_2FA=True))
        response = self._handoff(self._ticket())
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['requires_2fa'])
        self.assertTrue(response.data['enrollment_required'])
        self.assertIn('pre_auth_token', response.data)
        self.assertNotIn('access', response.data)

    def test_expired_ticket_is_refused(self):
        ticket = self._ticket()
        SchoolSignup.objects.filter(pk=self.signup_id).update(
            handoff_expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self._handoff(ticket)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Sign in', response.data['detail'])

    def test_a_new_status_call_replaces_the_ticket(self):
        first = self._ticket()
        second = self._ticket()
        self.assertEqual(self._handoff(first).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._handoff(second).status_code, status.HTTP_200_OK)

    def test_unknown_ticket_and_missing_school_are_refused(self):
        unknown = self._handoff('not-a-ticket')
        self.assertEqual(unknown.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn('email', unknown.data)
        no_school = self._handoff(self._ticket(), slug=False)
        self.assertEqual(no_school.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIsNone(self._row().handoff_used_at)

    def test_ticket_only_works_on_its_own_school(self):
        from platform_admin.models import Tenant
        from platform_admin.signup import HandoffError, mint_handoff_ticket, redeem_handoff_ticket

        with mock.patch.object(Tenant, 'auto_create_schema', False):
            other = Tenant.objects.create(schema_name='other_school', school_name='Other')
        ticket = mint_handoff_ticket(self._row())
        with self.assertRaises(HandoffError) as caught:
            redeem_handoff_ticket(ticket, other)
        self.assertEqual(caught.exception.email, 'ada@school.example')
        self.assertIsNone(self._row().handoff_used_at)
        self.assertEqual(redeem_handoff_ticket(ticket, self.tenant).pk, self._row().pk)
