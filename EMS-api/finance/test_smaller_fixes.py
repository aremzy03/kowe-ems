"""Item 9: payment account change requests, overpaid list, student filters, stuck notices."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

CHANGE = '/api/finance/payment-account/change-request/'
ACCOUNT = '/api/finance/payment-account/'


class PaymentAccountChangeTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from finance.models import SchoolPaymentAccount

        self.account = SchoolPaymentAccount.objects.create(
            subaccount_code='ACCT_x', bank_name='Bank', bank_code='001',
            account_number_last4='4321', account_name='Test School',
            platform_commission_pct='1.50', is_verified=True, is_active=True,
            created_by=self.admin,
        )
        self.operator = get_user_model().objects.create_user(
            email='ops@kowe.test', password='x-Long-Pass-1', is_platform_admin=True,
        )

    def _request(self, user=None, reason='We moved to a new bank'):
        self.api.force_authenticate(user=user or self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            return self.api.post(CHANGE, {'reason': reason}, format='json')

    def test_admin_requests_and_platform_is_told(self):
        self.assertEqual(self._request(user=self.bursar).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self._request(reason='').status_code, status.HTTP_400_BAD_REQUEST)

        res = self._request()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertIsNotNone(res.data['change_requested_at'])
        self.assertEqual(res.data['change_request_note'], 'We moved to a new bank')
        self.assertEqual(res.data['account_number'], '****4321')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ops@kowe.test'])
        self.assertIn('We moved to a new bank', mail.outbox[0].body)

        # Still the active account; a second request is refused.
        self.account.refresh_from_db()
        self.assertTrue(self.account.is_active)
        self.assertEqual(self._request().status_code, status.HTTP_409_CONFLICT)

        # Bursar sees the pending request too.
        self.api.force_authenticate(user=self.bursar)
        self.assertIsNotNone(self.api.get(ACCOUNT).data['account']['change_requested_at'])

    def test_withdraw(self):
        self._request()
        self.api.force_authenticate(user=self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            res = self.api.delete(CHANGE)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsNone(res.data['change_requested_at'])
        self.assertEqual(self.api.delete(CHANGE).status_code, status.HTTP_409_CONFLICT)

    def test_pending_account_cannot_request(self):
        self.account.is_active = False
        self.account.save(update_fields=['is_active'])
        self.assertEqual(self._request().status_code, status.HTTP_409_CONFLICT)

    def test_release_removes_account_and_audits(self):
        from finance.models import FinanceAuditLog, SchoolPaymentAccount
        from finance.services import PaymentAccountChangeError, release_payment_account_for_change

        with self.assertRaises(PaymentAccountChangeError):
            release_payment_account_for_change(released_by=self.operator)
        self._request()
        with self.captureOnCommitCallbacks(execute=True):
            release_payment_account_for_change(released_by=self.operator)
        self.assertFalse(SchoolPaymentAccount.objects.exists())
        actions = list(FinanceAuditLog.objects.order_by('created_at').values_list('action', flat=True))
        self.assertEqual(actions[-2:], ['payment_account_change_requested', 'payment_account_released'])
        self.assertIn('new settlement bank account', mail.outbox[-1].subject)


class OverpaidInvoicesTests(FinanceInvoicingTestCase):
    def test_dashboard_lists_overpaid_invoices(self):
        from finance.models import Invoice, Payment

        self._make_fees()
        self._generate(self.admin)
        invoice = Invoice.objects.filter(student=self.students[1], term=self.term).first()
        # Online payments can overshoot (two tabs, a stale balance); manual ones can't.
        Payment.objects.create(
            invoice=invoice, amount=invoice.total_amount + Decimal('2500.00'),
            reference='PSK-over-1', status=Payment.Status.SUCCESS,
            gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
        )
        self.api.force_authenticate(user=self.bursar)
        data = self.api.get('/api/finance/dashboard/collections/', {'term': str(self.term.id)}).data
        self.assertEqual(data['overpaid_total'], '2500.00')
        self.assertEqual(len(data['overpaid_invoices']), 1)
        row = data['overpaid_invoices'][0]
        self.assertEqual((row['invoice_id'], row['overpaid_amount'], row['class_level_name']),
                         (str(invoice.id), '2500.00', 'JSS1'))


class StudentListFilterTests(FinanceInvoicingTestCase):
    def _list(self, **params):
        self.api.force_authenticate(user=self.admin)
        res = self.api.get('/api/academics/students/', params)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        return res.data

    def test_class_arm_unplaced_search_and_paging(self):
        from academics.models import Student

        loose = Student.objects.create(
            first_name='Zed', last_name='Unplaced', admission_number='ADM-Z',
            date_of_birth='2014-01-01', gender='male', admission_date='2026-09-01',
        )
        everyone = self._list()
        self.assertEqual(everyone['count'], 4)
        placed = next(r for r in everyone['results'] if r['id'] == str(self.students[0].id))
        self.assertEqual((placed['class_level_name'], placed['arm_name']), ('JSS1', 'A'))

        self.assertEqual(self._list(class_level=str(self.class_level.id))['count'], 3)
        self.assertEqual(self._list(arm=str(self.arm.id))['count'], 3)
        self.assertEqual(self._list(class_level=str(self.other_class_level.id))['count'], 0)
        self.assertEqual(self._list(class_level='nope')['count'], 0)
        unplaced = self._list(placement='unplaced')
        self.assertEqual([r['id'] for r in unplaced['results']], [str(loose.id)])
        self.assertEqual(self._list(search='adm-z')['count'], 1)
        page = self._list(page_size=2)
        self.assertEqual((page['count'], len(page['results'])), (4, 2))
        self.assertIsNotNone(page['next'])


class StuckNotificationTests(FinanceInvoicingTestCase):
    def test_counts_rows_queued_too_long(self):
        from communications.models import NotificationLog

        def log(status_value, minutes_ago):
            row = NotificationLog.objects.create(
                recipient=self.parent, channel='email', trigger_type='invoice_generated',
                status=status_value, related_object_id=uuid.uuid4(),
            )
            NotificationLog.objects.filter(pk=row.pk).update(
                created_at=timezone.now() - timedelta(minutes=minutes_ago),
            )

        log('queued', 2)       # just queued: fine
        log('queued', 45)      # stuck
        log('queued', 60 * 24)  # stuck
        log('sent', 60)
        self.api.force_authenticate(user=self.admin)
        res = self.api.get('/api/communications/notifications/stuck/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual((res.data['count'], res.data['stuck_after_minutes']), (2, 10))
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.api.get('/api/communications/notifications/stuck/').status_code, 403)
