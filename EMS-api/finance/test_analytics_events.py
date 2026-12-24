"""PostHog events from finance: invoices_generated, payment_succeeded, payment_reversed."""

from decimal import Decimal
from unittest import mock

from django.db import transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from config import analytics
from config.analytics_testing import AnalyticsCaptureMixin
from finance.models import Invoice, Payment
from finance.services import reverse_manual_payment, verify_and_apply_payment
from finance.tests import FinanceInvoicingTestCase, _response, _verify_payload

MANUAL_URL = '/api/finance/payments/manual/'


class FinanceEventTests(AnalyticsCaptureMixin, FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.accept_analytics(self.admin, self.bursar, self.parent)
        self._make_fees()  # 157,500.50 per student

    def _generated(self):
        with self.committed():
            response = self._generate(self.admin)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def _manual(self, amount):
        invoice = Invoice.objects.get(student=self.students[0])
        self.api.force_authenticate(user=self.bursar)
        with self.committed():
            response = self.api.post(
                MANUAL_URL,
                {
                    'invoice': str(invoice.id),
                    'amount': amount,
                    'method': 'cash',
                    'reference': f'CASH-{amount}-{timezone.now().timestamp()}',
                },
                format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return Payment.objects.get(pk=response.data['payment_id'])

    def test_invoices_generated_for_one_class(self):
        response = self._generated()
        self.assert_event(
            'invoices_generated',
            distinct_id=self.admin.pk,
            properties={
                'term_id': str(self.term.pk),
                'invoice_count': response.data['created_count'],
                'scope': 'class',
                'role': 'admin',
            },
        )

    def test_invoices_generated_for_all_classes_is_one_event(self):
        self.api.force_authenticate(user=self.admin)
        with self.committed():
            response = self.api.post(
                '/api/finance/invoices/generate/', {'term': str(self.term.id)}, format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        sent = self.assert_event(
            'invoices_generated',
            distinct_id=self.admin.pk,
            properties={
                'term_id': str(self.term.pk),
                'invoice_count': response.data['created_count'],
                'scope': 'all',
                'role': 'admin',
            },
        )
        self.assertGreater(sent['properties']['invoice_count'], 0)

    def test_failed_generate_sends_nothing(self):
        self.api.force_authenticate(user=self.admin)
        with self.committed():
            response = self.api.post(
                '/api/finance/invoices/generate/',
                {'class_level': str(self.other_class_level.id), 'term': str(self.term.id),
                 'arm': str(self.arm.id)},
                format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assert_not_sent('invoices_generated')

    def test_manual_payment_succeeded_and_partial(self):
        self._generated()
        payment = self._manual('50000.00')
        self.assert_event(
            'payment_succeeded',
            distinct_id=self.bursar.pk,
            properties={
                'gateway': 'manual',
                'method': 'cash',
                'amount_ngn': 50000.0,
                'is_partial': True,
                'role': 'bursar',
            },
        )
        self.assertEqual(payment.status, Payment.Status.SUCCESS)

    def test_paystack_payment_succeeded_once_across_verify_and_webhook(self):
        self._generated()
        invoice = Invoice.objects.get(student=self.students[0])
        with self.committed():
            payment = Payment.objects.create(
                invoice=invoice,
                amount=invoice.total_amount,
                reference='pay_event_once',
                status=Payment.Status.PENDING,
                gateway=Payment.Gateway.PAYSTACK,
                initiated_by=self.parent,
            )
        self.assert_not_sent('payment_succeeded')

        def verify():
            with mock.patch(
                'finance.paystack.requests.request',
                return_value=_response(_verify_payload(payment.reference, payment.amount)),
            ):
                with override_settings(PAYSTACK_SECRET_KEY='sk_test_dummy'):
                    with self.committed():
                        return verify_and_apply_payment(payment.reference)

        verify()
        verify()  # the webhook applying the same reference
        self.assert_event(
            'payment_succeeded',
            distinct_id=self.parent.pk,
            properties={
                'gateway': 'paystack',
                'method': None,
                'amount_ngn': float(invoice.total_amount),
                'is_partial': False,
                'role': 'parent',
            },
        )

    def test_carried_over_credit_is_not_a_payment_event(self):
        self._generated()
        invoice = Invoice.objects.get(student=self.students[0])
        with self.committed():
            Payment.objects.create(
                invoice=invoice,
                amount=Decimal('100.00'),
                reference='credit_event_1',
                status=Payment.Status.SUCCESS,
                gateway=Payment.Gateway.CREDIT,
                recorded_by=self.bursar,
            )
        self.assert_not_sent('payment_succeeded')

    def test_payment_reversed(self):
        self._generated()
        payment = self._manual('50000.00')
        with self.committed():
            reverse_manual_payment(payment=payment, reversed_by=self.admin, reason='Wrong invoice')
        self.assert_event(
            'payment_reversed',
            distinct_id=self.admin.pk,
            properties={'amount_ngn': 50000.0, 'role': 'admin'},
        )

    def test_rolled_back_reversal_sends_nothing(self):
        self._generated()
        payment = self._manual('50000.00')
        with self.committed():
            try:
                with transaction.atomic():
                    reverse_manual_payment(
                        payment=payment, reversed_by=self.admin, reason='Wrong invoice',
                    )
                    raise RuntimeError('roll back')
            except RuntimeError:
                pass
        self.assert_not_sent('payment_reversed')

    def test_nothing_sent_when_posthog_is_off(self):
        with override_settings(POSTHOG_ENABLED=False):
            self._generated()
            self._manual('50000.00')
        self.sdk.capture.assert_not_called()
        self.assertIs(analytics.is_enabled(), True)
