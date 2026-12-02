"""Staff "Check with Paystack" for online payments."""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase, _response, _verify_payload


def _url(payment):
    return f'/api/finance/payments/{payment.id}/check-gateway/'


class _GatewayCheckBase(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        overrides = override_settings(PAYSTACK_SECRET_KEY='sk_test_dummy')
        overrides.enable()
        self.addCleanup(overrides.disable)
        self._make_fees()
        self._generate(self.admin)
        from finance.models import Invoice

        self.invoice = Invoice.objects.get(student=self.students[0])

    def _pending(self, *, amount=Decimal('50000.00'), reference='pay_check_1', age=timedelta(0)):
        from finance.models import Payment

        payment = Payment.objects.create(
            invoice=self.invoice, amount=amount, reference=reference,
            status=Payment.Status.PENDING, gateway=Payment.Gateway.PAYSTACK,
            initiated_by=self.parent,
        )
        if age:
            Payment.objects.filter(pk=payment.pk).update(created_at=timezone.now() - age)
            payment.refresh_from_db()
        return payment

    def _check(self, payment, txn_status, user=None, amount=None):
        self.api.force_authenticate(user=user or self.bursar)
        payload = _verify_payload(payment.reference, amount or payment.amount, txn_status=txn_status)
        with mock.patch('finance.paystack.requests.request', return_value=_response(payload)) as http:
            response = self.api.post(_url(payment), {}, format='json')
        return response, http

    def _log(self):
        from finance.models import FinanceAuditLog

        return FinanceAuditLog.objects.filter(action='gateway_checked').order_by('-created_at').first()


class CheckGatewayTests(_GatewayCheckBase):

    def test_paid_at_paystack_credits_invoice_and_issues_receipt(self):
        payment = self._pending()
        response, _ = self._check(payment, 'success')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['outcome'], 'paid')
        self.assertEqual(response.data['payment']['status'], 'success')
        self.assertTrue(response.data['payment']['receipt_number'])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'partially_paid')
        log = self._log()
        self.assertEqual(log.actor, self.bursar)
        self.assertEqual((log.details['before'], log.details['after']), ('pending', 'success'))

        # Checking again changes nothing and doesn't call Paystack.
        again, http = self._check(payment, 'success')
        self.assertEqual(again.data['outcome'], 'already_paid')
        http.assert_not_called()

    def test_failed_at_paystack(self):
        payment = self._pending()
        response, _ = self._check(payment, 'failed')
        self.assertEqual(response.data['outcome'], 'failed')
        self.assertEqual(response.data['payment']['status'], 'failed')

    def test_abandoned_is_closed_only_when_stale(self):
        fresh = self._pending(reference='pay_fresh')
        response, _ = self._check(fresh, 'abandoned')
        self.assertEqual(response.data['outcome'], 'pending')
        self.assertEqual(response.data['payment']['status'], 'pending')

        stale = self._pending(reference='pay_stale', age=timedelta(days=3))
        response, _ = self._check(stale, 'abandoned')
        self.assertEqual(response.data['outcome'], 'abandoned')
        self.assertEqual(response.data['payment']['status'], 'failed')
        self.assertEqual(self._log().details['gateway_status'], 'abandoned')

        # A late success is still credited (webhook / another check).
        late, _ = self._check(stale, 'success')
        self.assertEqual(late.data['outcome'], 'paid')

    def test_amount_mismatch_is_not_credited(self):
        payment = self._pending()
        response, _ = self._check(payment, 'success', amount=Decimal('1000.00'))
        self.assertEqual(response.data['outcome'], 'mismatch')
        self.assertEqual(response.data['payment']['status'], 'failed')
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'unpaid')

    def test_manual_and_permissions(self):
        payment = self._pending()
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.api.post(_url(payment)).status_code, status.HTTP_403_FORBIDDEN)
        self.api.force_authenticate(user=self.parent)
        self.assertEqual(self.api.post(_url(payment)).status_code, status.HTTP_403_FORBIDDEN)

        self.api.force_authenticate(user=self.bursar)
        manual = self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(self.invoice.id), 'amount': '100.00', 'method': 'cash'},
            format='json',
        )
        from finance.models import Payment

        cash = Payment.objects.get(pk=manual.data['payment_id'])
        self.assertEqual(self.api.post(_url(cash)).status_code, status.HTTP_400_BAD_REQUEST)

    def test_bursar_can_read_finance_log(self):
        self._check(self._pending(), 'failed')
        self.api.force_authenticate(user=self.bursar)
        logs = self.api.get('/api/finance/audit-logs/')
        self.assertEqual(logs.status_code, status.HTTP_200_OK)
        self.assertIn('gateway_checked', [row['action'] for row in logs.data['results']])


class ParentPaymentCheckTests(_GatewayCheckBase):
    """Parents can check their own Paystack attempt, and only their own."""

    def _parent_check(self, payment, txn_status, user=None):
        self.api.force_authenticate(user=user or self.parent)
        payload = _verify_payload(payment.reference, payment.amount, txn_status=txn_status)
        with mock.patch('finance.paystack.requests.request', return_value=_response(payload)):
            return self.api.post(f'/api/finance/my-payments/{payment.id}/check/', {}, format='json')

    def test_parent_check_credits_own_payment(self):
        payment = self._pending(reference='pay_parent_check')
        response = self._parent_check(payment, 'success')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['outcome'], 'paid')
        self.assertEqual(response.data['payment']['status'], 'success')
        self.assertTrue(response.data['payment']['receipt_number'])
        self.assertNotIn('initiated_by', response.data['payment'])
        self.assertEqual(self._log().actor, self.parent)

    def test_parent_cannot_check_another_familys_payment(self):
        payment = self._pending(reference='pay_parent_other')
        response = self._parent_check(payment, 'success', user=self.other_parent)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_staff_cannot_use_parent_route(self):
        payment = self._pending(reference='pay_parent_staff')
        self.assertEqual(
            self._parent_check(payment, 'success', user=self.bursar).status_code,
            status.HTTP_403_FORBIDDEN,
        )
