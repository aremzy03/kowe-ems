"""Payment receipts: numbering, PDF download, figures and access."""

from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

MANUAL_URL = '/api/finance/payments/manual/'


class ReceiptTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from finance.models import Invoice

        self._make_fees()  # 157,500.50 per student
        self._generate(self.admin)
        self.invoice = Invoice.objects.get(student=self.students[0])
        self.other_invoice = Invoice.objects.get(student=self.students[1])

    def _manual(self, amount, invoice=None, user=None):
        self.api.force_authenticate(user=user or self.bursar)
        response = self.api.post(
            MANUAL_URL,
            {
                'invoice': str((invoice or self.invoice).id),
                'amount': amount,
                'method': 'cash',
                'reference': f'CASH-{amount}-{timezone.now().timestamp()}',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(response.data['receipt_number'])
        from finance.models import Payment

        return Payment.objects.get(pk=response.data['payment_id'])

    def test_successful_payments_get_sequential_numbers_pending_none(self):
        from finance.models import Payment

        year = timezone.localdate().year
        first = self._manual('50000.00')
        second = self._manual('10000.00', invoice=self.other_invoice)
        self.assertEqual(first.receipt_number, f'RCT-{year}-00001')
        self.assertEqual(second.receipt_number, f'RCT-{year}-00002')

        pending = Payment.objects.create(
            invoice=self.invoice, amount=Decimal('1000'), reference='pay_pending_1',
            initiated_by=self.parent,
        )
        self.assertIsNone(pending.receipt_number)
        # Paystack success (verify/webhook path) is numbered on the transition.
        pending.status = Payment.Status.SUCCESS
        pending.paid_at = timezone.now()
        pending.save(update_fields=['status', 'paid_at'])
        pending.refresh_from_db()
        self.assertEqual(pending.receipt_number, f'RCT-{year}-00003')

        # Listed in the ledger.
        self.api.force_authenticate(user=self.bursar)
        ledger = self.api.get('/api/finance/payments/')
        numbers = {row['receipt_number'] for row in ledger.data['results']}
        self.assertIn(first.receipt_number, numbers)

    def test_staff_download_pdf_and_pending_has_no_receipt(self):
        from finance.models import Payment

        payment = self._manual('50000.00')
        self.api.force_authenticate(user=self.bursar)
        response = self.api.get(f'/api/finance/payments/{payment.id}/receipt/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertIn(payment.receipt_number, response['Content-Disposition'])

        pending = Payment.objects.create(
            invoice=self.invoice, amount=Decimal('1000'), reference='pay_pending_2',
            initiated_by=self.parent,
        )
        missing = self.api.get(f'/api/finance/payments/{pending.id}/receipt/')
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)

        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(
            self.api.get(f'/api/finance/payments/{payment.id}/receipt/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_figures_are_as_at_the_payment_and_reversal_is_stamped(self):
        from finance.receipts import build_receipt_context

        first = self._manual('50000.00')
        second = self._manual('7500.50')
        # Keep the order deterministic.
        type(first).objects.filter(pk=first.pk).update(paid_at=timezone.now() - timedelta(hours=1))
        first.refresh_from_db()

        ctx = build_receipt_context(first)
        self.assertEqual(ctx['amount'], '₦50,000.00')
        self.assertEqual(ctx['paid_to_date'], '₦50,000.00')
        self.assertEqual(ctx['balance'], '₦107,500.50')
        self.assertEqual(ctx['amount_words'], 'Fifty thousand naira only')
        self.assertEqual(ctx['class_name'], 'JSS1 A')
        self.assertEqual(ctx['method'], 'Cash')

        ctx2 = build_receipt_context(second)
        self.assertEqual(ctx2['paid_to_date'], '₦57,500.50')
        self.assertEqual(ctx2['balance'], '₦100,000.00')

        # Reverse the first: its receipt is stamped; the later receipt,
        # issued while the first still counted, keeps its figures.
        self.api.force_authenticate(user=self.admin)
        reverse = self.api.post(
            f'/api/finance/payments/{first.id}/reverse/', {'reason': 'Wrong child.'}, format='json'
        )
        self.assertEqual(reverse.status_code, status.HTTP_200_OK, reverse.data)
        first.refresh_from_db()
        ctx = build_receipt_context(first)
        self.assertTrue(ctx['reversed'])
        self.assertEqual(ctx['reversal_reason'], 'Wrong child.')
        self.assertEqual(first.receipt_number[-5:], '00001')  # number kept
        self.assertEqual(build_receipt_context(second)['paid_to_date'], '₦57,500.50')

    def test_parent_gets_own_child_receipt_only(self):
        mine = self._manual('50000.00')
        theirs = self._manual('50000.00', invoice=self.other_invoice)

        self.api.force_authenticate(user=self.parent)
        ok = self.api.get(f'/api/finance/my-payments/{mine.id}/receipt/')
        self.assertEqual(ok.status_code, status.HTTP_200_OK)
        self.assertTrue(ok.content.startswith(b'%PDF'))
        self.assertEqual(
            self.api.get(f'/api/finance/my-payments/{theirs.id}/receipt/').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.api.get(f'/api/finance/payments/{mine.id}/receipt/').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        invoices = self.api.get('/api/finance/my-invoices/')
        payments = invoices.data['results'][0]['payments']
        self.assertEqual(payments[0]['receipt_number'], mine.receipt_number)

        self.api.force_authenticate(user=self.other_parent)
        self.assertEqual(
            self.api.get(f'/api/finance/my-payments/{mine.id}/receipt/').status_code,
            status.HTTP_404_NOT_FOUND,
        )


class NairaInWordsTests(SimpleTestCase):
    def test_words(self):
        from finance.receipts import naira_in_words

        cases = {
            '160000': 'One hundred and sixty thousand naira only',
            '1005': 'One thousand and five naira only',
            '2500.50': 'Two thousand, five hundred naira, fifty kobo only',
            '0.75': 'Seventy-five kobo only',
            '1234567': 'One million, two hundred and thirty-four thousand, five hundred and sixty-seven naira only',
        }
        for value, words in cases.items():
            self.assertEqual(naira_in_words(Decimal(value)), words)
