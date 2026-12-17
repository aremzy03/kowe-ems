"""Item 10a–10c: discounts, invoice cancellation / line edits, unbilled fees."""

from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

ADJ = '/api/finance/adjustments/'


class _Base(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.tuition, self.pta, self.sports = self._make_fees()

    def _class_invoice(self, student=None):
        from finance.models import Invoice

        return Invoice.objects.get(student=student or self.students[0], term=self.term)

    def _propose(self, user, **body):
        payload = {
            'student': str(self.students[0].id), 'term': str(self.term.id),
            'kind': 'discount', 'method': 'percent', 'value': '10',
            'fee_structure': str(self.tuition.id), 'reason': 'Sibling discount',
        }
        payload.update(body)
        self.api.force_authenticate(user=user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.api.post(ADJ, payload, format='json')

    def _actions(self):
        from finance.models import FinanceAuditLog

        return list(FinanceAuditLog.objects.order_by('created_at').values_list('action', flat=True))


class AdjustmentTests(_Base):
    def test_bursar_proposes_admin_approves_generate_applies(self):
        proposed = self._propose(self.bursar)
        self.assertEqual(proposed.status_code, status.HTTP_201_CREATED, proposed.data)
        self.assertEqual(proposed.data['status'], 'proposed')
        self.assertIn('Discount waiting for approval', mail.outbox[-1].subject)

        self.api.force_authenticate(user=self.bursar)
        url = f"{ADJ}{proposed.data['id']}/approve/"
        self.assertEqual(self.api.post(url).status_code, status.HTTP_403_FORBIDDEN)
        self.api.force_authenticate(user=self.admin)
        approved = self.api.post(url)
        self.assertEqual(approved.data['status'], 'approved')
        self.assertIsNone(approved.data['applied'])  # not billed yet

        self._generate(self.bursar)
        invoice = self._class_invoice()
        self.assertEqual(invoice.total_amount, Decimal('142500.50'))  # 157,500.50 − 15,000
        lines = {li.name: li.amount for li in invoice.line_items.all()}
        self.assertEqual(lines['Discount 10% on Tuition'], Decimal('-15000.00'))
        # Other students keep the full bill.
        self.assertEqual(self._class_invoice(self.students[1]).total_amount, Decimal('157500.50'))
        self.assertEqual(self._actions()[-2:], ['adjustment_proposed', 'adjustment_approved'])

        detail = self.api.get(f'/api/finance/invoices/{invoice.id}/').data
        self.assertEqual([li['kind'] for li in detail['line_items']], ['fee', 'fee', 'fee', 'adjustment'])

    def test_admin_entry_applies_now_and_never_below_paid(self):
        from finance.services import record_manual_payment

        self._generate(self.admin)
        invoice = self._class_invoice()
        record_manual_payment(invoice=invoice, amount=Decimal('150000.00'), method='cash', recorded_by=self.bursar)

        ok = self._propose(self.admin, method='fixed', value='5000', fee_structure=None, reason='Staff child')
        self.assertEqual(ok.data['status'], 'approved', ok.data)
        self.assertEqual(ok.data['applied']['amount'], '5000.00')
        invoice.refresh_from_db()
        self.assertEqual((invoice.total_amount, invoice.status), (Decimal('152500.50'), 'partially_paid'))

        # 150,000 is paid: a further 5,000 off would make it overpaid.
        too_much = self._propose(self.admin, method='fixed', value='5000', fee_structure=None)
        self.assertEqual(too_much.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already been paid', str(too_much.data))

        # Removing the discount puts the money back on the bill.
        removed = self.api.post(f"{ADJ}{ok.data['id']}/remove/", {'reason': 'Entered twice'}, format='json')
        self.assertEqual(removed.data['status'], 'cancelled')
        invoice.refresh_from_db()
        self.assertEqual(invoice.total_amount, Decimal('157500.50'))

    def test_validation_and_roles(self):
        self.assertEqual(self._propose(self.bursar, value='120').status_code, 400)
        self.assertEqual(self._propose(self.teacher).status_code, status.HTTP_403_FORBIDDEN)
        from academics.models import Student

        loose = Student.objects.create(
            first_name='No', last_name='Class', admission_number='NC-1',
            date_of_birth='2014-01-01', gender='male', admission_date='2026-09-01',
        )
        self.assertEqual(self._propose(self.admin, student=str(loose.id)).status_code, 400)
        # A bursar may withdraw only their own proposal.
        mine = self._propose(self.bursar)
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(
            self.api.post(f"{ADJ}{mine.data['id']}/remove/", {'reason': 'Wrong child'}, format='json').data['status'],
            'cancelled',
        )
        listed = self.api.get(ADJ, {'term': str(self.term.id)}).data
        self.assertEqual(listed['count'], 1)

    def test_reject(self):
        proposed = self._propose(self.bursar)
        self.api.force_authenticate(user=self.admin)
        self.assertEqual(self.api.post(f"{ADJ}{proposed.data['id']}/reject/", {}, format='json').status_code, 400)
        rejected = self.api.post(f"{ADJ}{proposed.data['id']}/reject/", {'note': 'No sibling here'}, format='json')
        self.assertEqual((rejected.data['status'], rejected.data['decision_note']), ('rejected', 'No sibling here'))
        self._generate(self.admin)
        self.assertEqual(self._class_invoice().total_amount, Decimal('157500.50'))


class InvoiceEditTests(_Base):
    def setUp(self):
        super().setUp()
        self._generate(self.admin)
        self.invoice = self._class_invoice()

    def test_cancel_drops_out_of_totals_payments_and_parent_view(self):
        from finance.services import record_manual_payment

        url = f'/api/finance/invoices/{self.invoice.id}/cancel/'
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(self.api.post(url, {'reason': 'x'}, format='json').status_code, 403)
        self.api.force_authenticate(user=self.admin)
        self.assertEqual(self.api.post(url, {}, format='json').status_code, 400)  # reason required

        res = self.api.post(url, {'reason': 'Student left before term'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['status'], res.data['outstanding_amount']), ('cancelled', '0.00'))

        dash = self.api.get('/api/finance/dashboard/collections/', {'term': str(self.term.id)}).data
        self.assertEqual(dash['invoice_count'], 2)
        owed = self.api.get('/api/finance/defaulters/', {'term': str(self.term.id)}).data
        self.assertNotIn(str(self.invoice.id), str(owed))
        with self.assertRaises(ValidationError):
            record_manual_payment(invoice=self.invoice, amount=Decimal('100'), method='cash', recorded_by=self.bursar)
        self.api.force_authenticate(user=self.parent)
        self.assertEqual(self.api.get('/api/finance/my-invoices/').data['count'], 0)
        # Generating again does not re-bill the cancelled fees.
        self._generate(self.admin)
        self.assertEqual(self.students[0].invoices.count(), 1)
        self.assertIn('invoice_cancelled', self._actions())

    def test_cannot_cancel_with_payments(self):
        from finance.services import record_manual_payment

        record_manual_payment(invoice=self.invoice, amount=Decimal('100'), method='cash', recorded_by=self.bursar)
        self.api.force_authenticate(user=self.admin)
        res = self.api.post(f'/api/finance/invoices/{self.invoice.id}/cancel/', {'reason': 'x'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('Reverse them first', str(res.data))

    def test_remove_and_add_lines(self):
        self.api.force_authenticate(user=self.admin)
        pta = self.invoice.line_items.get(fee_structure=self.pta)
        res = self.api.post(
            f'/api/finance/invoices/{self.invoice.id}/lines/{pta.id}/remove/',
            {'reason': 'PTA paid directly'}, format='json',
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['total_amount'], '152500.50')
        self.assertEqual(res.data['removed_lines'][0]['removed_reason'], 'PTA paid directly')
        self._generate(self.admin)  # not billed again
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.total_amount, Decimal('152500.50'))

        added = self.api.post(
            f'/api/finance/invoices/{self.invoice.id}/lines/',
            {'description': 'Lost library book', 'amount': '3000', 'reason': 'Book not returned'},
            format='json',
        )
        self.assertEqual(added.status_code, 200, added.data)
        self.assertEqual(added.data['total_amount'], '155500.50')
        self.assertEqual(added.data['line_items'][-1]['kind'], 'charge')
        self.assertEqual(self._actions()[-2:], ['line_removed', 'line_added'])


class UnbilledFeesTests(_Base):
    def test_new_fee_shows_until_generated(self):
        from finance.models import FeeStructure

        self.api.force_authenticate(user=self.bursar)
        before = self.api.get('/api/finance/fee-structures/unbilled/').data['results']
        self.assertEqual({r['name']: r['students'] for r in before}, {'PTA Levy': 3, 'Sports Fee': 3, 'Tuition': 3})
        self._generate(self.bursar)
        self.assertEqual(self.api.get('/api/finance/fee-structures/unbilled/').data['results'], [])

        FeeStructure.objects.create(class_level=None, term=self.term, name='School Uniform', amount=Decimal('50000'))
        rows = self.api.get('/api/finance/fee-structures/unbilled/').data['results']
        self.assertEqual([(r['name'], r['students'], r['class_level_name']) for r in rows], [('School Uniform', 3, None)])
        self._generate(self.bursar)
        self.assertEqual(self.api.get('/api/finance/fee-structures/unbilled/').data['results'], [])


    def test_class_and_arm_narrow_it_to_one_generate_run(self):
        from academics.models import Arm

        self.api.force_authenticate(user=self.bursar)
        url = '/api/finance/fee-structures/unbilled/'
        whole = self.api.get(url).data
        self.assertEqual(whole['students'], 3)

        mine = self.api.get(url, {'class_level': str(self.class_level.pk), 'arm': str(self.arm.pk)}).data
        self.assertEqual(mine['students'], 3)
        self.assertEqual({r['name'] for r in mine['results']}, {'PTA Levy', 'Sports Fee', 'Tuition'})

        # Nobody is enrolled in JSS2 or in a second JSS1 arm: nothing to bill.
        other_arm = Arm.objects.create(class_level=self.class_level, name='B')
        for params in ({'class_level': str(self.other_class_level.pk)}, {'arm': str(other_arm.pk)}):
            data = self.api.get(url, params).data
            self.assertEqual((data['results'], data['students']), ([], 0))

        self.assertEqual(self.api.get(url, {'class_level': 'not-a-uuid'}).status_code, 400)


class FinanceStudentSearchTests(_Base):
    def test_bursar_finds_placed_students(self):
        self.api.force_authenticate(user=self.bursar)
        res = self.api.get('/api/finance/students/', {'search': self.students[0].last_name})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn(str(self.students[0].id), [r['id'] for r in res.data['results']])
        self.assertEqual(res.data['results'][0]['class_name'], 'JSS1 A')
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.api.get('/api/finance/students/').status_code, 403)
