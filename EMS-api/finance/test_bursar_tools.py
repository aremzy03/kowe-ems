"""Items 10d–10i: overpayments, collections report, fee lookup, arrears, receipts, reversal requests."""

from datetime import date
from decimal import Decimal

from django.core import mail
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase


class _Base(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from academics.models import Term
        from finance.models import Invoice

        self._make_fees()
        self._generate(self.admin)
        self.invoice = Invoice.objects.get(student=self.students[0], term=self.term)
        self.next_term = Term.objects.create(
            session=self.session, name=Term.Name.SECOND,
            start_date=date(2027, 1, 11), end_date=date(2027, 4, 10), is_active=False,
        )
        self.next_invoice = Invoice.objects.create(
            student=self.students[0], term=self.next_term,
            total_amount=Decimal('20000.00'), status=Invoice.Status.UNPAID,
        )

    def _overpay(self, extra='5000.00'):
        from finance.models import Payment
        from finance.services import recompute_invoice_payment_status

        payment = Payment.objects.create(
            invoice=self.invoice, amount=self.invoice.total_amount + Decimal(extra),
            reference=f'PSK-over-{extra}', status=Payment.Status.SUCCESS,
            gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
        )
        recompute_invoice_payment_status(self.invoice)
        return payment

    def _actions(self):
        from finance.models import FinanceAuditLog

        return list(FinanceAuditLog.objects.order_by('created_at').values_list('action', flat=True))


class OverpaymentTests(_Base):
    def test_credit_to_next_term_then_refund_rest(self):
        self._overpay('5000.00')
        self.api.force_authenticate(user=self.bursar)
        listed = self.api.get('/api/finance/overpayments/').data
        self.assertEqual((listed['count'], listed['total']), (1, '5000.00'))

        base = f'/api/finance/invoices/{self.invoice.id}/overpayment/'
        info = self.api.get(base).data
        self.assertEqual(info['unresolved'], '5000.00')
        self.assertEqual([t['invoice_id'] for t in info['targets']], [str(self.next_invoice.id)])

        too_much = self.api.post(base + 'credit/', {
            'target_invoice': str(self.next_invoice.id), 'amount': '6000',
        }, format='json')
        self.assertEqual(too_much.status_code, 400)
        moved = self.api.post(base + 'credit/', {
            'target_invoice': str(self.next_invoice.id), 'amount': '3000',
        }, format='json')
        self.assertEqual(moved.status_code, 201, moved.data)
        self.assertTrue(moved.data['receipt_number'].startswith('RCT-'))

        self.next_invoice.refresh_from_db()
        self.assertEqual(self.next_invoice.status, 'partially_paid')
        detail = self.api.get(f'/api/finance/invoices/{self.next_invoice.id}/').data
        self.assertEqual((detail['amount_paid'], detail['outstanding_amount']), ('3000.00', '17000.00'))
        self.assertEqual(detail['payments'][0]['gateway'], 'credit')
        src = self.api.get(f'/api/finance/invoices/{self.invoice.id}/').data
        self.assertEqual((src['overpaid_amount'], src['status']), ('2000.00', 'paid'))
        self.assertEqual(src['overpayment_resolutions'][0]['kind'], 'credit')

        self.assertEqual(self.api.post(base + 'refund/', {
            'amount': '2000', 'method': 'cash', 'reason': '',
        }, format='json').status_code, 400)  # reason required
        refund = self.api.post(base + 'refund/', {
            'amount': '2000', 'method': 'bank_transfer', 'reference': 'TRF-1', 'reason': 'Paid back to Mrs Last0',
        }, format='json')
        self.assertEqual(refund.status_code, 201, refund.data)
        self.assertEqual(self.api.get('/api/finance/overpayments/').data['count'], 0)
        self.assertEqual(self.api.get(base).data['unresolved'], '0.00')
        self.assertEqual(self._actions()[-2:], ['overpayment_credited', 'overpayment_refunded'])

        # The money is counted once: dashboard collected = invoice totals actually covered.
        dash = self.api.get('/api/finance/dashboard/collections/', {'term': str(self.term.id)}).data
        self.assertEqual(dash['overpaid_total'], '0.00')

    def test_no_credit_across_students_or_without_overpayment(self):
        from finance.models import Invoice

        other = Invoice.objects.get(student=self.students[1], term=self.term)
        base = f'/api/finance/invoices/{self.invoice.id}/overpayment/'
        self.api.force_authenticate(user=self.admin)
        self.assertEqual(self.api.post(base + 'refund/', {
            'amount': '10', 'method': 'cash', 'reason': 'x',
        }, format='json').status_code, 400)
        self._overpay('100.00')
        self.assertEqual(self.api.post(base + 'credit/', {
            'target_invoice': str(other.id), 'amount': '50',
        }, format='json').status_code, 400)
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.api.get('/api/finance/overpayments/').status_code, 403)

    def test_resolved_overpayment_blocks_reversal_of_its_source(self):
        from finance.models import Payment
        from finance.services import record_manual_payment

        cash = record_manual_payment(
            invoice=self.next_invoice, amount=Decimal('20000'), method='cash', recorded_by=self.bursar,
        )
        # A Paystack payment lands too: 20,000 overpaid, refunded in cash.
        Payment.objects.create(
            invoice=self.next_invoice, amount=Decimal('20000'), reference='PSK-dup',
            status=Payment.Status.SUCCESS, gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
        )
        self.api.force_authenticate(user=self.admin)
        self.api.post(f'/api/finance/invoices/{self.next_invoice.id}/overpayment/refund/', {
            'amount': '20000', 'method': 'cash', 'reason': 'Double payment returned',
        }, format='json')
        res = self.api.post(f'/api/finance/payments/{cash.id}/reverse/', {'reason': 'oops'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('already carried over or refunded', str(res.data))


class CollectionsReportTests(_Base):
    def test_today_by_method_and_recorder_excluding_reversed_and_credit(self):
        from finance.models import Invoice, Payment
        from finance.services import record_manual_payment, reverse_manual_payment

        other = Invoice.objects.get(student=self.students[1], term=self.term)
        record_manual_payment(invoice=self.invoice, amount=Decimal('1000'), method='cash', recorded_by=self.bursar)
        record_manual_payment(invoice=other, amount=Decimal('2500'), method='bank_transfer', recorded_by=self.admin)
        wrong = record_manual_payment(invoice=other, amount=Decimal('700'), method='cash', recorded_by=self.bursar)
        reverse_manual_payment(payment=wrong, reversed_by=self.admin, reason='Typo')
        from django.utils import timezone

        Payment.objects.create(
            invoice=self.next_invoice, amount=Decimal('4000'), reference='PSK-today',
            status=Payment.Status.SUCCESS, gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
            paid_at=timezone.now(),
        )
        self.api.force_authenticate(user=self.bursar)
        data = self.api.get('/api/finance/reports/collections/').data
        self.assertEqual(data['totals'], {
            'cash': '1000.00', 'bank_transfer': '2500.00', 'paystack': '4000.00', 'total': '7500.00', 'count': 3,
        })
        self.assertEqual(data['cash_in_hand'], '1000.00')
        self.assertEqual(len(data['by_day']), 1)
        self.assertEqual({r['name'] for r in data['by_recorder']}, {'bursar-inv@example.com', 'admin-inv@example.com'})

        csv = self.api.get('/api/finance/reports/collections/', {'export': 'csv'})
        self.assertEqual(csv.status_code, 200)
        body = b''.join(csv.streaming_content).decode('utf-8-sig')
        self.assertEqual(body.count('\n'), 4)  # header + 3 payments

        self.assertEqual(self.api.get('/api/finance/reports/collections/', {
            'from': '2026-12-05', 'to': '2026-12-01',
        }).status_code, 400)
        self.assertEqual(self.api.get('/api/finance/reports/collections/', {
            'from': '2020-01-01', 'to': '2026-12-01',
        }).status_code, 400)


class StudentFeeHistoryTests(_Base):
    def test_bursar_sees_every_term_but_teacher_cannot(self):
        from finance.services import record_manual_payment

        record_manual_payment(invoice=self.invoice, amount=Decimal('500'), method='cash', recorded_by=self.bursar)
        self.api.force_authenticate(user=self.bursar)
        found = self.api.get('/api/finance/students/', {'search': 'Last0', 'all_terms': '1'}).data['results']
        self.assertEqual([r['id'] for r in found], [str(self.students[0].id)])
        data = self.api.get(f'/api/finance/students/{self.students[0].id}/fees/').data
        self.assertEqual([i['term_name'] for i in data['invoices']], [str(self.next_term), str(self.term)])
        self.assertEqual(data['totals']['outstanding'], '177000.50')  # 157,000.50 + 20,000
        self.assertEqual(data['student']['class_name'], 'JSS1 A')
        self.assertEqual(len(data['payments']), 1)
        self.assertEqual(len(data['guardians']), 1)
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.api.get(f'/api/finance/students/{self.students[0].id}/fees/').status_code, 403)


class ArrearsTests(_Base):
    def test_earlier_terms_owed_and_invoice_filter(self):
        self.api.force_authenticate(user=self.bursar)
        data = self.api.get('/api/finance/dashboard/arrears/', {'term': str(self.next_term.id)}).data
        self.assertEqual((data['outstanding_total'], data['invoice_count'], data['student_count']),
                         ('472501.50', 3, 3))
        self.assertEqual(data['by_term'][0]['term_name'], str(self.term))
        self.assertEqual(self.api.get('/api/finance/dashboard/arrears/', {'term': str(self.term.id)}).data['invoice_count'], 0)
        owing = self.api.get('/api/finance/invoices/', {'term': str(self.term.id), 'balance': 'outstanding'}).data
        self.assertEqual(owing['count'], 3)


class SendReceiptTests(_Base):
    def test_resend_emails_the_pdf(self):
        from unittest import mock

        from finance.services import record_manual_payment

        payment = record_manual_payment(invoice=self.invoice, amount=Decimal('500'), method='cash', recorded_by=self.bursar)
        self.api.force_authenticate(user=self.bursar)
        with mock.patch('communications.tasks.send_notification.delay') as delay:
            res = self.api.post(f'/api/finance/payments/{payment.id}/send-receipt/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['recipients'], 1)
        delay.assert_called()
        self.assertIn('receipt_sent', self._actions())

        from finance.models import Invoice

        other = Invoice.objects.get(student=self.students[1], term=self.term)
        unlinked = record_manual_payment(invoice=other, amount=Decimal('5'), method='cash', recorded_by=self.bursar)
        self.assertEqual(self.api.post(f'/api/finance/payments/{unlinked.id}/send-receipt/').status_code, 400)


class ReversalRequestTests(_Base):
    def test_bursar_asks_admin_reverses_or_declines(self):
        from finance.services import record_manual_payment

        payment = record_manual_payment(invoice=self.invoice, amount=Decimal('900'), method='cash', recorded_by=self.bursar)
        url = f'/api/finance/payments/{payment.id}/reversal-request/'
        self.api.force_authenticate(user=self.bursar)
        with self.captureOnCommitCallbacks(execute=True):
            res = self.api.post(url, {'reason': 'Recorded on the wrong child'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertIn('Reversal requested', mail.outbox[-1].subject)
        self.assertEqual(self.api.post(url, {'reason': 'again'}, format='json').status_code, status.HTTP_409_CONFLICT)
        ledger = self.api.get('/api/finance/payments/', {'invoice': str(self.invoice.id)}).data
        self.assertEqual(ledger['results'][0]['pending_reversal']['reason'], 'Recorded on the wrong child')
        self.assertEqual(self.api.post(f"/api/finance/reversal-requests/{res.data['id']}/approve/").status_code, 403)

        self.api.force_authenticate(user=self.admin)
        todos = self.api.get('/api/academics/todos/').data
        self.assertIn('reversals_waiting', str(todos))
        done = self.api.post(f"/api/finance/reversal-requests/{res.data['id']}/approve/", {}, format='json')
        self.assertEqual((done.status_code, done.data['status']), (200, 'approved'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'reversed')
        self.assertIn('Recorded on the wrong child', payment.reversal_reason)

        second = record_manual_payment(invoice=self.invoice, amount=Decimal('100'), method='cash', recorded_by=self.bursar)
        self.api.force_authenticate(user=self.bursar)
        req = self.api.post(f'/api/finance/payments/{second.id}/reversal-request/', {'reason': 'x'}, format='json')
        self.api.force_authenticate(user=self.admin)
        url = f"/api/finance/reversal-requests/{req.data['id']}/decline/"
        self.assertEqual(self.api.post(url, {}, format='json').status_code, 400)
        declined = self.api.post(url, {'note': 'The cash is in the box'}, format='json')
        self.assertEqual(declined.data['status'], 'declined')
        self.assertIn('reversal_request_declined', self._actions())


class ScheduledGatewayCheckTests(_Base):
    def test_rechecks_old_pending_checkouts_once(self):
        from datetime import timedelta
        from unittest import mock

        from django.utils import timezone

        from finance.models import Payment
        from finance.tasks import recheck_pending_in_current_schema

        old = Payment.objects.create(
            invoice=self.invoice, amount=Decimal('100'), reference='PSK-old',
            status=Payment.Status.PENDING, gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
        )
        Payment.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=3))
        Payment.objects.create(
            invoice=self.invoice, amount=Decimal('100'), reference='PSK-fresh',
            status=Payment.Status.PENDING, gateway=Payment.Gateway.PAYSTACK, initiated_by=self.parent,
        )
        with mock.patch('finance.services.check_online_payment_with_gateway',
                        return_value={'outcome': 'paid'}) as check:
            counts = recheck_pending_in_current_schema()
        self.assertEqual(counts, {'checked': 1, 'paid': 1, 'errors': 0})
        self.assertEqual(check.call_args.kwargs['payment'].reference, 'PSK-old')
        self.assertIsNone(check.call_args.kwargs['actor'])
