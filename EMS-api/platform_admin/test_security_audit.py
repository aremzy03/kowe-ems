"""
Regression tests for SECURITY_AUDIT.md (2026-11-11).

Each test names the finding it guards. They exercise the API the way an
attacker would, so a later change that reopens a hole fails here.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import get_public_schema_name, schema_context
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from academics.models import (
    Arm,
    ClassLevel,
    Enrollment,
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    StudentLinkingCode,
    Subject,
    Term,
)
from memberships.models import SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()

LOGIN_URL = '/api/auth/login/'
SIGNUP_URL = '/api/memberships/parents/signup/'
SIGNUP_CONFIRM_URL = '/api/memberships/parents/signup/confirm/'
ACCEPT_URL = '/api/memberships/invites/accept/'
MEMBERS_URL = '/api/memberships/members/'


def _token_from_outbox(index=-1):
    body = mail.outbox[index].body
    line = next(row for row in body.splitlines() if 'token=' in row)
    return line.split('token=', 1)[1].strip()


def _auth_rate(rate):
    """The per-IP auth limit at ``rate``; its default allows a whole school."""
    return mock.patch(
        'rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES',
        {**settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], 'auth': rate},
    )


class _Base(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.school_name = 'Audit School'
        return tenant

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = self._user('admin-audit', SchoolMembership.Role.ADMIN, totp=True)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _user(self, prefix, role=None, totp=False, password='Correct-Horse-9'):
        user = User.objects.create_user(email=f'{prefix}@example.com', password=password)
        if role is not None:
            SchoolMembership.objects.create(user=user, role=role, is_active=True)
        if totp:
            TOTPDevice.objects.create(user=user, name='t', confirmed=True)
        return user

    def _as(self, user):
        self.api.force_authenticate(user=user)
        return self.api

    def _term(self):
        session = Session.objects.create(
            name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 31),
        )
        return Term.objects.create(
            session=session,
            name=Term.Name.FIRST,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 18),
        )

    def _student(self, admission='ADM-1'):
        return Student.objects.create(
            first_name='Ada',
            last_name='Obi',
            date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE,
            admission_number=admission,
            admission_date=date(2026, 9, 1),
        )


# ---------------------------------------------------------------------------
# C-1 / H-3: signup, invite accept
# ---------------------------------------------------------------------------


class ParentSignupTests(_Base):
    def test_signup_creates_nothing_until_email_confirmed(self):
        response = self.api.post(SIGNUP_URL, {'email': 'victim@example.com'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(User.objects.filter(email='victim@example.com').exists())
        self.assertEqual(mail.outbox[0].to, ['victim@example.com'])

    def test_confirm_creates_user_and_parent_membership(self):
        self.api.post(SIGNUP_URL, {'email': 'new@example.com', 'first_name': 'N'}, format='json')
        token = _token_from_outbox()
        response = self.api.post(
            SIGNUP_CONFIRM_URL, {'token': token, 'password': 'Parent-Pass-77'}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        user = User.objects.get(email='new@example.com')
        self.assertTrue(user.check_password('Parent-Pass-77'))
        self.assertEqual(user.first_name, 'N')
        self.assertEqual(
            SchoolMembership.objects.get(user=user).role, SchoolMembership.Role.PARENT,
        )

    def test_tampered_or_foreign_token_rejected(self):
        from memberships.serializers import make_parent_signup_token

        foreign = make_parent_signup_token(email='x@example.com', schema_name='other_school')
        for token in ('garbage', foreign):
            response = self.api.post(
                SIGNUP_CONFIRM_URL, {'token': token, 'password': 'Parent-Pass-77'}, format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email='x@example.com').exists())

    def test_response_does_not_reveal_existing_accounts(self):
        self._user('exists', SchoolMembership.Role.TEACHER)
        self._user('elsewhere')
        bodies = set()
        for email in ('nobody@example.com', 'exists@example.com', 'elsewhere@example.com'):
            response = self.api.post(SIGNUP_URL, {'email': email}, format='json')
            self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
            bodies.add(str(response.data))
        self.assertEqual(len(bodies), 1)

    def test_signup_never_checks_a_password(self):
        victim = self._user('pwvictim')
        with mock.patch.object(User, 'check_password') as check:
            self.api.post(
                SIGNUP_URL, {'email': victim.email, 'password': 'guess'}, format='json',
            )
        check.assert_not_called()

    def test_signup_is_throttled(self):
        with _auth_rate('5/min'):
            codes = [
                self.api.post(SIGNUP_URL, {'email': f'a{i}@example.com'}, format='json').status_code
                for i in range(7)
            ]
        self.assertIn(status.HTTP_429_TOO_MANY_REQUESTS, codes)


class InviteAcceptTests(_Base):
    def _invite(self, email, role=StaffInvite.Role.BURSAR):
        return StaffInvite.objects.create(email=email, role=role, invited_by=self.admin)

    def test_existing_account_needs_its_password(self):
        victim = self._user('existing', password='Victim-Pass-1')
        invite = self._invite(victim.email)
        wrong = self.api.post(
            ACCEPT_URL, {'token': invite.token, 'password': 'Attacker-Pass-1'}, format='json',
        )
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SchoolMembership.objects.filter(user=victim).exists())

        missing = self.api.post(ACCEPT_URL, {'token': invite.token}, format='json')
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)

        right = self.api.post(
            ACCEPT_URL, {'token': invite.token, 'password': 'Victim-Pass-1'}, format='json',
        )
        self.assertEqual(right.status_code, status.HTTP_200_OK, right.data)
        self.assertEqual(SchoolMembership.objects.get(user=victim).role, 'bursar')

    def test_pre_hijack_attack_from_audit_no_longer_works(self):
        """C-1 PoC: signup with victim email, wait for invite, log in."""
        self.api.post(
            SIGNUP_URL,
            {'email': 'target@example.com', 'password': 'Attacker-Knows-1!'},
            format='json',
        )
        self.assertFalse(User.objects.filter(email='target@example.com').exists())
        invite = self._invite('target@example.com')
        accepted = self.api.post(
            ACCEPT_URL, {'token': invite.token, 'password': 'Victim-Chooses-2!'}, format='json',
        )
        self.assertEqual(accepted.status_code, status.HTTP_200_OK, accepted.data)
        login = self.api.post(
            LOGIN_URL,
            {'email': 'target@example.com', 'password': 'Attacker-Knows-1!'},
            format='json',
        )
        self.assertEqual(login.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_deactivated_member_can_be_reinvited(self):
        former = self._user('former', SchoolMembership.Role.TEACHER, password='Former-Pass-1')
        SchoolMembership.objects.filter(user=former).update(is_active=False)
        invite = self._invite(former.email, role=StaffInvite.Role.TEACHER)
        response = self.api.post(
            ACCEPT_URL, {'token': invite.token, 'password': 'Former-Pass-1'}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(SchoolMembership.objects.get(user=former).is_active)


class MembershipRoleTests(_Base):
    def test_parent_cannot_be_promoted_to_staff_by_patch(self):
        """L-7: staff roles come from an invite, not a role edit."""
        parent = self._user('parent-role', SchoolMembership.Role.PARENT)
        membership = SchoolMembership.objects.get(user=parent)
        response = self._as(self.admin).patch(
            f'{MEMBERS_URL}{membership.pk}/', {'role': 'bursar'}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        membership.refresh_from_db()
        self.assertEqual(membership.role, SchoolMembership.Role.PARENT)


# ---------------------------------------------------------------------------
# M-2: password reset / change
# ---------------------------------------------------------------------------


class PasswordResetTests(_Base):
    def test_reset_request_same_response_and_email_only_for_real_user(self):
        real = self.api.post('/api/auth/password/reset/', {'email': self.admin.email}, format='json')
        fake = self.api.post('/api/auth/password/reset/', {'email': 'no@example.com'}, format='json')
        self.assertEqual(real.status_code, status.HTTP_200_OK)
        self.assertEqual(real.data, fake.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/reset-password?uid=', mail.outbox[0].body)

    def test_reset_confirm_sets_password_and_revokes_sessions(self):
        refresh = RefreshToken.for_user(self.admin)
        self.api.post('/api/auth/password/reset/', {'email': self.admin.email}, format='json')
        link = next(r for r in mail.outbox[0].body.splitlines() if 'uid=' in r)
        query = link.split('?', 1)[1]
        params = dict(part.split('=', 1) for part in query.split('&'))
        response = self.api.post(
            '/api/auth/password/reset/confirm/',
            {'uid': params['uid'], 'token': params['token'], 'new_password': 'Brand-New-Pass-5'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('Brand-New-Pass-5'))
        outstanding = OutstandingToken.objects.get(jti=refresh['jti'])
        self.assertTrue(BlacklistedToken.objects.filter(token=outstanding).exists())

        again = self.api.post(
            '/api/auth/password/reset/confirm/',
            {'uid': params['uid'], 'token': params['token'], 'new_password': 'Another-Pass-6'},
            format='json',
        )
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_change_requires_current_password(self):
        api = self._as(self.admin)
        bad = api.post(
            '/api/auth/password/change/',
            {'current_password': 'wrong', 'new_password': 'Brand-New-Pass-5'},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        good = api.post(
            '/api/auth/password/change/',
            {'current_password': 'Correct-Horse-9', 'new_password': 'Brand-New-Pass-5'},
            format='json',
        )
        self.assertEqual(good.status_code, status.HTTP_200_OK, good.data)


# ---------------------------------------------------------------------------
# H-2: throttle bypass and per-account lockout
# ---------------------------------------------------------------------------


class LoginThrottleTests(_Base):
    def test_spoofed_forwarded_for_does_not_reset_the_bucket(self):
        # A different email each time, so only the per-IP limit can refuse.
        with _auth_rate('5/min'):
            codes = [
                self.api.post(
                    LOGIN_URL,
                    {'email': f'guess{i}@example.com', 'password': 'bad'},
                    format='json',
                    HTTP_X_FORWARDED_FOR=f'10.0.0.{i}, 203.0.113.9',
                ).status_code
                for i in range(7)
            ]
        self.assertIn(status.HTTP_429_TOO_MANY_REQUESTS, codes)

    @override_settings(LOGIN_MAX_FAILURES=3)
    def test_account_locks_after_repeated_failures(self):
        for _ in range(3):
            self.api.post(LOGIN_URL, {'email': self.admin.email, 'password': 'bad'}, format='json')
        response = self.api.post(
            LOGIN_URL, {'email': self.admin.email, 'password': 'Correct-Horse-9'}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)


# ---------------------------------------------------------------------------
# H-4 / H-1: pre-2FA tokens and platform-admin 2FA
# ---------------------------------------------------------------------------


class Pre2FATokenTests(_Base):
    def _pre_auth_client(self):
        with override_settings(REQUIRE_ADMIN_2FA=True):
            response = self.api.post(
                LOGIN_URL, {'email': self.admin.email, 'password': 'Correct-Horse-9'}, format='json',
            )
        self.assertTrue(response.data['requires_2fa'])
        client = APIClient()
        set_tenant_slug(client, self.tenant)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['pre_auth_token']}")
        return client

    def test_pre_2fa_token_cannot_read_student_data(self):
        client = self._pre_auth_client()
        term = self._term()
        student = self._student()
        with override_settings(REQUIRE_ADMIN_2FA=True):
            for url in (
                f'/api/assessment/results/student/?student={student.pk}&term={term.pk}',
                f'/api/attendance/summaries/student/?student={student.pk}&term={term.pk}',
                f'/api/assessment/report-cards/?student={student.pk}&term={term.pk}',
                '/api/auth/me/',
                '/api/academics/students/',
            ):
                response = client.get(url)
                self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED, url)

    def test_pre_2fa_token_still_reaches_enrollment(self):
        TOTPDevice.objects.filter(user=self.admin).delete()
        client = self._pre_auth_client()
        with override_settings(REQUIRE_ADMIN_2FA=True):
            response = client.post('/api/auth/2fa/enroll/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)


class PlatformAdmin2FATests(_Base):
    def setUp(self):
        super().setUp()
        self.operator = User.objects.create_user(
            email='ops@example.com', password='Ops-Pass-123', is_platform_admin=True,
        )
        self.public = APIClient()

    def test_platform_login_requires_totp_when_enabled(self):
        with override_settings(REQUIRE_ADMIN_2FA=True):
            response = self.public.post(
                LOGIN_URL, {'email': 'ops@example.com', 'password': 'Ops-Pass-123'}, format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['requires_2fa'])
        self.assertNotIn('access', response.data)

    def test_platform_endpoints_refuse_operator_without_totp(self):
        self.public.force_authenticate(user=self.operator)
        with override_settings(REQUIRE_ADMIN_2FA=True):
            response = self.public.get('/api/platform/tenants/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_production_forces_2fa(self):
        import config.settings.production as production

        self.assertTrue(production.REQUIRE_ADMIN_2FA)
        self.assertTrue(production.ADMIN_REQUIRE_OTP)
        self.assertNotEqual(production.SIMPLE_JWT['SIGNING_KEY'], production.SECRET_KEY)


# ---------------------------------------------------------------------------
# Finance: C-2, H-5, M-3, M-4, M-5, M-7
# ---------------------------------------------------------------------------


class _FinanceBase(_Base):
    SUBACCOUNT = 'ACCT_audit'

    def setUp(self):
        super().setUp()
        from finance.models import Invoice, SchoolPaymentAccount

        overrides = override_settings(PAYSTACK_SECRET_KEY='sk_test_audit')
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.bursar = self._user('bursar-audit', SchoolMembership.Role.BURSAR, totp=True)
        self.parent = self._user('parent-audit', SchoolMembership.Role.PARENT)
        self.term = self._term()
        self.student = self._student()
        guardian = Guardian.objects.create(user=self.parent)
        StudentGuardianLink.objects.create(student=self.student, guardian=guardian)
        self.account = SchoolPaymentAccount.objects.create(
            subaccount_code=self.SUBACCOUNT,
            bank_name='Zenith',
            bank_code='057',
            account_number_last4='0000',
            account_name='AUDIT SCHOOL',
            platform_commission_pct=Decimal('5.00'),
            is_verified=True,
            is_active=True,
            created_by=self.admin,
        )
        self.invoice = Invoice.objects.create(
            student=self.student, term=self.term, total_amount=Decimal('1000.00'),
        )

    def _gateway(self, ref, *, kobo=100000, currency='NGN', sub=None, txn='success', **extra):
        data = {
            'status': txn,
            'amount': kobo,
            'reference': ref,
            'currency': currency,
            'subaccount': {'subaccount_code': sub or self.SUBACCOUNT},
            **extra,
        }
        return mock.patch('finance.services.verify_transaction', return_value=data)

    def _init(self):
        from finance import services

        with mock.patch.object(
            services, 'initialize_transaction', return_value={'authorization_url': 'https://x'},
        ):
            payment, _ = services.initialize_invoice_payment(
                invoice=self.invoice, parent=self.parent,
            )
        return payment


class OverpaymentTests(_FinanceBase):
    def test_double_checkout_is_credited_and_flagged(self):
        """H-5 PoC: two open checkouts on one invoice, both paid."""
        from finance.models import FinanceAuditLog, Payment
        from finance.services import successful_paid_total, verify_and_apply_payment

        first = self._init()
        second = self._init()
        for payment in (first, second):
            with self._gateway(payment.reference), self.captureOnCommitCallbacks(execute=True):
                verify_and_apply_payment(payment.reference)

        self.assertEqual(successful_paid_total(self.invoice), Decimal('2000.00'))
        flagged = Payment.objects.get(overpayment_amount__gt=0)
        self.assertEqual(flagged.overpayment_amount, Decimal('1000.00'))
        self.assertTrue(
            FinanceAuditLog.objects.filter(
                action=FinanceAuditLog.Action.OVERPAYMENT_DETECTED,
            ).exists()
        )
        self.assertTrue(any('Overpayment' in m.subject for m in mail.outbox))

        detail = self._as(self.bursar).get(f'/api/finance/invoices/{self.invoice.pk}/')
        self.assertEqual(detail.data['overpaid_amount'], '1000.00')
        dashboard = self._as(self.bursar).get(
            '/api/finance/dashboard/collections/', {'term': str(self.term.pk)},
        )
        self.assertEqual(dashboard.data['overpaid_total'], '1000.00')


class VerifyChecksTests(_FinanceBase):
    def test_currency_mismatch_is_not_credited(self):
        from finance.models import Payment
        from finance.services import PaymentAmountMismatch, verify_and_apply_payment

        payment = self._init()
        with self._gateway(payment.reference, currency='USD'):
            with self.assertRaises(PaymentAmountMismatch):
                verify_and_apply_payment(payment.reference)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)

    def test_subaccount_mismatch_is_not_credited(self):
        from finance.models import Payment
        from finance.services import PaymentAmountMismatch, verify_and_apply_payment

        payment = self._init()
        self.assertEqual(payment.subaccount_code, self.SUBACCOUNT)
        with self._gateway(payment.reference, sub='ACCT_someone_else'):
            with self.assertRaises(PaymentAmountMismatch):
                verify_and_apply_payment(payment.reference)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)

    def test_non_final_gateway_status_stays_pending(self):
        from finance.models import Payment
        from finance.services import verify_and_apply_payment

        payment = self._init()
        for txn in ('abandoned', 'ongoing', 'pending'):
            with self._gateway(payment.reference, txn=txn):
                verify_and_apply_payment(payment.reference)
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.PENDING, txn)

    def test_reported_fee_split_is_used_for_commission(self):
        """L-5: ledger follows Paystack's split when it reports one."""
        from finance.services import verify_and_apply_payment
        from platform_admin.models import PlatformTransactionLog

        payment = self._init()
        with self._gateway(
            payment.reference, fees_split={'subaccount': 94000, 'integration': 4500},
        ):
            verify_and_apply_payment(payment.reference)
        with schema_context(get_public_schema_name()):
            log = PlatformTransactionLog.objects.get(payment_reference=payment.reference)
            self.assertFalse(log.is_estimated)
            self.assertEqual(log.net_to_school, Decimal('940.00'))
            self.assertEqual(log.commission_amount, Decimal('60.00'))

    def test_paystack_fee_is_not_commission_when_kowe_charges_nothing(self):
        from finance.services import verify_and_apply_payment
        from platform_admin.models import PlatformTransactionLog

        self.account.platform_commission_pct = Decimal('0.00')
        self.account.save(update_fields=['platform_commission_pct'])
        payment = self._init()
        with self._gateway(
            payment.reference, fees_split={'subaccount': 98500, 'integration': 0},
        ):
            verify_and_apply_payment(payment.reference)
        with schema_context(get_public_schema_name()):
            log = PlatformTransactionLog.objects.get(payment_reference=payment.reference)
            self.assertEqual(log.net_to_school, Decimal('985.00'))
            self.assertEqual(log.commission_amount, Decimal('0.00'))


class WebhookHardeningTests(_FinanceBase):
    def _post(self, body, signature):
        client = APIClient()
        headers = {'HTTP_X_PAYSTACK_SIGNATURE': signature} if signature else {}
        return client.post(
            '/api/webhooks/paystack/', data=body, content_type='application/json', **headers,
        )

    def _sign(self, body):
        import hashlib
        import hmac

        return hmac.new(b'sk_test_audit', body, hashlib.sha512).hexdigest()

    def test_unsigned_request_stores_no_payload(self):
        from platform_admin.models import WebhookLog

        body = b'{"x": "' + b'A' * 5000 + b'"}'
        response = self._post(body, 'bad-signature')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        with schema_context(get_public_schema_name()):
            log = WebhookLog.objects.get()
            self.assertEqual(log.payload, '')
            self.assertIn('sha256=', log.error_message)

    def test_unknown_reference_is_acknowledged(self):
        import json

        from platform_admin.models import SubaccountTenantMap, WebhookLog

        SubaccountTenantMap.upsert(self.SUBACCOUNT, self.tenant)
        body = json.dumps({
            'event': 'charge.success',
            'data': {'reference': 'pay_never_issued', 'subaccount': {'subaccount_code': self.SUBACCOUNT}},
        }).encode()
        with mock.patch('finance.paystack.requests.request') as http:
            response = self._post(body, self._sign(body))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        http.assert_not_called()
        with schema_context(get_public_schema_name()):
            self.assertEqual(WebhookLog.objects.get().outcome, 'unknown_reference')


class ManualPaymentControlTests(_FinanceBase):
    URL = '/api/finance/payments/manual/'

    def test_idempotency_key_prevents_double_receipt(self):
        from finance.models import Payment

        body = {
            'invoice': str(self.invoice.pk),
            'amount': '400.00',
            'method': 'cash',
            'idempotency_key': 'receipt-123',
        }
        first = self._as(self.bursar).post(self.URL, body, format='json')
        second = self._as(self.bursar).post(self.URL, body, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_200_OK, second.data)
        self.assertTrue(second.data['replayed'])
        self.assertEqual(first.data['payment_id'], second.data['payment_id'])
        self.assertEqual(Payment.objects.count(), 1)

    def test_admin_can_reverse_and_it_is_audited(self):
        from finance.models import FinanceAuditLog, Invoice

        created = self._as(self.bursar).post(
            self.URL,
            {'invoice': str(self.invoice.pk), 'amount': '1000.00', 'method': 'cash'},
            format='json',
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PAID)
        url = f"/api/finance/payments/{created.data['payment_id']}/reverse/"

        by_bursar = self._as(self.bursar).post(url, {'reason': 'typo'}, format='json')
        self.assertEqual(by_bursar.status_code, status.HTTP_403_FORBIDDEN)

        reversed_ = self._as(self.admin).post(url, {'reason': 'Recorded twice'}, format='json')
        self.assertEqual(reversed_.status_code, status.HTTP_200_OK, reversed_.data)
        self.assertEqual(reversed_.data['status'], 'reversed')
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.UNPAID)

        actions = set(FinanceAuditLog.objects.values_list('action', flat=True))
        self.assertIn('manual_payment_recorded', actions)
        self.assertIn('payment_reversed', actions)
        listed = self._as(self.bursar).get('/api/finance/audit-logs/')
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.data['count'], 2)


class SettlementApprovalTests(_FinanceBase):
    def setUp(self):
        super().setUp()
        self.account.is_active = False
        self.account.save(update_fields=['is_active'])
        self.operator = User.objects.create_user(
            email='ops-fin@example.com', password='Ops-Pass-123', is_platform_admin=True,
        )
        self.public = APIClient()
        self.public.force_authenticate(user=self.operator)

    def test_pending_account_blocks_online_checkout(self):
        from finance.services import OnlinePaymentsUnavailable

        with self.assertRaises(OnlinePaymentsUnavailable):
            self._init()

    def test_platform_admin_lists_and_approves(self):
        from finance.models import SchoolPaymentAccount
        from platform_admin.models import SubaccountTenantMap

        listed = self.public.get('/api/platform/payment-accounts/', {'status': 'pending_approval'})
        connection.set_tenant(self.tenant)
        self.assertEqual(listed.status_code, status.HTTP_200_OK, listed.data)
        self.assertEqual(listed.data['results'][0]['account_name'], 'AUDIT SCHOOL')
        self.assertEqual(listed.data['count'], 1)
        none_flagged = self.public.get(
            '/api/platform/payment-accounts/', {'change_requested': 'true'},
        )
        bad_flag = self.public.get(
            '/api/platform/payment-accounts/', {'change_requested': 'maybe'},
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(none_flagged.data['count'], 0)
        self.assertEqual(bad_flag.status_code, status.HTTP_400_BAD_REQUEST)

        approved = self.public.post(
            f'/api/platform/payment-accounts/{self.tenant.schema_name}/approve/',
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(approved.status_code, status.HTTP_200_OK, approved.data)
        account = SchoolPaymentAccount.objects.get()
        self.assertTrue(account.is_active)
        self.assertEqual(account.approved_by, self.operator)
        with schema_context(get_public_schema_name()):
            self.assertTrue(
                SubaccountTenantMap.objects.filter(subaccount_code=self.SUBACCOUNT).exists()
            )

    def test_reject_removes_pending_account(self):
        from finance.models import SchoolPaymentAccount

        response = self.public.post(
            f'/api/platform/payment-accounts/{self.tenant.schema_name}/reject/',
            {'reason': 'Name does not match school'},
            format='json',
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(SchoolPaymentAccount.objects.exists())

    def test_school_staff_cannot_approve(self):
        response = self._as(self.admin).post(
            f'/api/platform/payment-accounts/{self.tenant.schema_name}/approve/',
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )


class CombinedCheckoutCapTests(_FinanceBase):
    def test_combined_checkout_is_bounded(self):
        from finance.serializers import MAX_COMBINED_INVOICES, InitializePaymentSerializer

        ids = []
        for index in range(MAX_COMBINED_INVOICES + 1):
            from finance.models import Invoice

            ids.append(
                str(
                    Invoice.objects.create(
                        student=self.student, term=self.term, total_amount=Decimal('1.00'),
                    ).pk
                )
            )
        serializer = InitializePaymentSerializer(data={'invoices': ids})
        self.assertFalse(serializer.is_valid())


# ---------------------------------------------------------------------------
# M-8 linking codes, M-9 published results, L-1 filters, M-10 pagination
# ---------------------------------------------------------------------------


class LinkingCodeTests(_Base):
    def test_expired_code_cannot_be_redeemed(self):
        parent = self._user('parent-code', SchoolMembership.Role.PARENT)
        student = self._student()
        code = StudentLinkingCode.generate_unused(student=student)
        StudentLinkingCode.objects.filter(pk=code.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        response = self._as(parent).post(
            '/api/academics/linking-codes/redeem/', {'code': code.code}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(StudentGuardianLink.objects.exists())

    def test_redeem_is_throttled(self):
        parent = self._user('parent-guess', SchoolMembership.Role.PARENT)
        api = self._as(parent)
        with mock.patch(
            'rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES',
            {'linking_code': '3/hour', 'anon': '1000/min', 'user': '1000/min'},
        ):
            codes = [
                api.post(
                    '/api/academics/linking-codes/redeem/', {'code': f'ZZZZZZZ{i}'}, format='json',
                ).status_code
                for i in range(5)
            ]
        self.assertIn(status.HTTP_429_TOO_MANY_REQUESTS, codes)


class PublishedResultsFrozenTests(_Base):
    def setUp(self):
        super().setUp()
        from assessment.models import AssessmentComponent, TermResultSummary

        self.teacher = self._user('teacher-freeze', SchoolMembership.Role.TEACHER)
        self.term = self._term()
        self.level = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(class_level=self.level, name='A')
        self.subject = Subject.objects.create(name='Maths', code='MTH')
        from academics.models import ClassSubjectAssignment

        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=self.subject, class_level=self.level,
            arm=self.arm, term=self.term,
        )
        self.student = self._student()
        Enrollment.objects.create(
            student=self.student, class_level=self.level, arm=self.arm,
            session=self.term.session, term=self.term,
        )
        self.component = AssessmentComponent.objects.create(
            subject=self.subject, class_level=self.level, term=self.term,
            name='Exam', weight_percentage=Decimal('100'), max_score=Decimal('100'),
        )
        self.summary = TermResultSummary.objects.create(
            student=self.student, term=self.term, overall_average=Decimal('50'),
            class_position=1, is_published=True, published_at=timezone.now(),
        )

    def _bulk(self, user):
        return self._as(user).post(
            '/api/assessment/scores/bulk-upsert/',
            {'entries': [{
                'student_id': str(self.student.pk),
                'assessment_component_id': str(self.component.pk),
                'score': '90',
            }]},
            format='json',
        )

    def test_scores_and_recompute_blocked_after_publish(self):
        for user in (self.teacher, self.admin):
            response = self._bulk(user)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        recompute = self._as(self.admin).post(
            '/api/assessment/results/recompute/',
            {'class_level': str(self.level.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk)},
            format='json',
        )
        self.assertEqual(recompute.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_unpublish_reopens_score_entry(self):
        payload = {
            'class_level': str(self.level.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk),
        }
        by_teacher = self._as(self.teacher).post(
            '/api/assessment/results/unpublish/', payload, format='json',
        )
        self.assertEqual(by_teacher.status_code, status.HTTP_403_FORBIDDEN)
        response = self._as(self.admin).post(
            '/api/assessment/results/unpublish/', payload, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['unpublished_count'], 1)
        self.assertEqual(self._bulk(self.teacher).status_code, status.HTTP_200_OK)


class MalformedFilterTests(_Base):
    def test_bad_uuid_and_date_filters_do_not_500(self):
        api = self._as(self.admin)
        for url in (
            '/api/attendance/daily/?student=not-a-uuid',
            '/api/attendance/daily/?date=2026-99-99',
            '/api/attendance/audit-logs/?student=nope',
            '/api/assessment/components/?subject=nope',
            '/api/assessment/audit-logs/?student=nope',
        ):
            response = api.get(url)
            self.assertEqual(response.status_code, status.HTTP_200_OK, url)
            self.assertEqual(response.data['results'], [], url)

    def test_lists_are_paginated_and_capped(self):
        response = self._as(self.admin).get(MEMBERS_URL, {'page_size': 100000})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('count', response.data)
        self.assertIn('next', response.data)


class ClientIPTests(TenantTestCase):
    def test_forwarded_for_used_only_through_trusted_proxies(self):
        from django.test import RequestFactory

        from accounts import throttles

        request = RequestFactory().get(
            '/', REMOTE_ADDR='10.0.0.2', HTTP_X_FORWARDED_FOR='6.6.6.6, 198.51.100.7',
        )
        with mock.patch.object(throttles.api_settings, 'NUM_PROXIES', None):
            self.assertEqual(throttles.client_ip(request), '10.0.0.2')
        with mock.patch.object(throttles.api_settings, 'NUM_PROXIES', 1):
            # Traefik appended the real client; the spoofed first hop is ignored.
            self.assertEqual(throttles.client_ip(request), '198.51.100.7')


class ParentExistenceOracleTests(_Base):
    def test_unlinked_and_missing_student_look_the_same(self):
        """L-8: a parent cannot tell a real unlinked student from a fake ID."""
        import uuid

        parent = self._user('parent-oracle', SchoolMembership.Role.PARENT)
        term = self._term()
        real = self._student()
        api = self._as(parent)
        for base in ('/api/assessment/results/student/', '/api/attendance/summaries/student/'):
            responses = [
                api.get(base, {'student': str(sid), 'term': str(term.pk)})
                for sid in (real.pk, uuid.uuid4())
            ]
            self.assertEqual(
                [r.status_code for r in responses],
                [status.HTTP_400_BAD_REQUEST] * 2,
                base,
            )
            # Compare what goes over the wire (DRF error codes are not rendered).
            self.assertEqual(responses[0].content, responses[1].content, base)
