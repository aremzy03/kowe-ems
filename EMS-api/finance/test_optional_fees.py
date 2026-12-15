"""Optional fees (billed to all, never chased), bulk fee creation and copying fees between terms."""

from datetime import date
from decimal import Decimal

from django.utils import timezone
from rest_framework import status

from finance.defaulters import defaulter_rows
from finance.models import FeeStructure, Invoice, Payment
from finance.reports import student_fee_history
from finance.services import collection_dashboard_for_term
from finance.tests import FEES_URL, FinanceInvoicingTestCase


class OptionalFeeTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.tuition = FeeStructure.objects.create(
            class_level=self.class_level, term=self.term, name='Tuition', amount=Decimal('100000.00'),
        )
        self.bus = FeeStructure.objects.create(
            class_level=self.class_level, term=self.term, name='Bus fare',
            amount=Decimal('20000.00'), is_optional=True,
        )
        self.assertEqual(self._generate(self.admin).status_code, status.HTTP_201_CREATED)
        self.student = self.students[0]

    def _invoices(self):
        return {inv.is_optional: inv for inv in Invoice.objects.filter(student=self.student)}

    def _pay(self, invoice, amount):
        Payment.objects.create(
            invoice=invoice, amount=Decimal(amount), reference=f'pay-{invoice.pk}-{amount}',
            status=Payment.Status.SUCCESS, paid_at=timezone.now(), initiated_by=self.parent,
        )

    def test_an_optional_fee_gets_its_own_optional_invoice(self):
        invoices = self._invoices()
        self.assertEqual(invoices[False].total_amount, Decimal('100000.00'))
        self.assertEqual(invoices[True].total_amount, Decimal('20000.00'))
        self.assertEqual(
            [line.fee_structure for line in invoices[True].line_items.all()], [self.bus],
        )

    def test_unpaid_optional_fee_is_not_owed(self):
        history = student_fee_history(self.student)
        self.assertEqual(history['totals']['outstanding'], '100000.00')
        self.assertEqual(history['totals']['billed'], '100000.00')
        rows = defaulter_rows(self.term)['results']
        self.assertTrue(rows)
        self.assertNotIn(str(self._invoices()[True].pk), [row['invoice_id'] for row in rows])

    def test_a_paid_optional_fee_counts_as_billed_and_paid(self):
        self._pay(self._invoices()[True], '20000.00')
        history = student_fee_history(self.student)
        self.assertEqual(history['totals']['billed'], '120000.00')
        self.assertEqual(history['totals']['outstanding'], '100000.00')

    def test_collection_rate_ignores_unpaid_optional_fees(self):
        for student in self.students:
            invoices = {inv.is_optional: inv for inv in Invoice.objects.filter(student=student)}
            self._pay(invoices[False], '100000.00')
        overall = collection_dashboard_for_term(self.term)['overall']
        self.assertEqual(overall['collection_rate'], Decimal('100.00'))
        self.assertEqual(overall['outstanding_total'], Decimal('0.00'))

    def test_a_billed_fee_cannot_switch_between_optional_and_required(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.patch(f'{FEES_URL}{self.bus.pk}/', {'is_optional': False}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('is_optional', response.data)
        listed = self.api.get(FEES_URL, {'term': str(self.term.pk)})
        rows = listed.data['results'] if isinstance(listed.data, dict) else listed.data
        self.assertTrue(all(row['is_billed'] for row in rows))


class BulkFeeTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.api.force_authenticate(user=self.bursar)

    def test_bulk_adds_one_fee_per_class_and_skips_existing(self):
        FeeStructure.objects.create(
            class_level=self.other_class_level, term=self.term, name='Tuition', amount=Decimal('90000.00'),
        )
        response = self.api.post(f'{FEES_URL}bulk/', {
            'term': str(self.term.pk), 'name': 'Tuition', 'amount': '100000.00', 'is_optional': False,
            'class_levels': [str(self.class_level.pk), str(self.other_class_level.pk)],
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['created'], ['JSS1'])
        self.assertIn('JSS2 already has Tuition', response.data['skipped'][0])
        self.assertEqual(
            FeeStructure.objects.get(class_level=self.other_class_level).amount, Decimal('90000.00'),
        )

    def test_bulk_skips_a_fee_already_set_for_every_class(self):
        FeeStructure.objects.create(term=self.term, name='PTA Levy', amount=Decimal('5000.00'))
        response = self.api.post(f'{FEES_URL}bulk/', {
            'term': str(self.term.pk), 'name': 'pta levy', 'amount': '5000.00',
            'class_levels': [str(self.class_level.pk)],
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['created'], [])
        self.assertEqual(FeeStructure.objects.count(), 1)

    def test_bulk_needs_classes_and_a_valid_amount(self):
        no_classes = self.api.post(f'{FEES_URL}bulk/', {
            'term': str(self.term.pk), 'name': 'Tuition', 'amount': '100.00', 'class_levels': [],
        }, format='json')
        self.assertEqual(no_classes.status_code, status.HTTP_400_BAD_REQUEST)
        bad_amount = self.api.post(f'{FEES_URL}bulk/', {
            'term': str(self.term.pk), 'name': 'Tuition', 'amount': '0',
            'class_levels': [str(self.class_level.pk)],
        }, format='json')
        self.assertEqual(bad_amount.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(FeeStructure.objects.exists())

    def test_copy_brings_fees_into_another_term(self):
        from academics.models import Term

        FeeStructure.objects.create(
            class_level=self.class_level, term=self.term, name='Tuition', amount=Decimal('100000.00'),
        )
        FeeStructure.objects.create(
            class_level=self.class_level, term=self.term, name='Bus fare',
            amount=Decimal('20000.00'), is_optional=True,
        )
        second = Term.objects.create(
            session=self.session, name=Term.Name.SECOND, start_date=date(2027, 1, 4), end_date=date(2027, 4, 1),
        )
        body = {'from_term': str(self.term.pk), 'to_term': str(second.pk)}
        response = self.api.post(f'{FEES_URL}copy/', body, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['copied'], 2)
        self.assertTrue(FeeStructure.objects.get(term=second, name='Bus fare').is_optional)
        again = self.api.post(f'{FEES_URL}copy/', body, format='json')
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(again.data['already_there'], 2)


class FeeCoverageTests(FinanceInvoicingTestCase):
    """JSS1 has students in the fixture; JSS2 has none."""

    def coverage(self):
        self.api.force_authenticate(user=self.bursar)
        return self.api.get(f'{FEES_URL}coverage/', {'term': str(self.term.pk)}).data

    def test_a_class_with_students_and_no_required_fee_is_missing(self):
        FeeStructure.objects.create(
            class_level=self.class_level, term=self.term, name='Bus fare',
            amount=Decimal('20000.00'), is_optional=True,
        )
        data = self.coverage()
        self.assertEqual(data['in_use'], [str(self.class_level.pk)])
        self.assertEqual(data['missing'], [str(self.class_level.pk)])

    def test_a_required_fee_for_every_class_covers_them(self):
        FeeStructure.objects.create(term=self.term, name='Tuition', amount=Decimal('100000.00'))
        self.assertEqual(self.coverage()['missing'], [])
