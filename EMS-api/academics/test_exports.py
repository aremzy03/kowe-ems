"""CSV exports: same rows as the pages, Excel-friendly, role-gated, logged."""

import csv
import io

from rest_framework import status

from academics.exports import cell
from finance.tests import FinanceInvoicingTestCase


def _read(response):
    body = b''.join(response.streaming_content).decode('utf-8')
    assert body.startswith('﻿'), 'missing UTF-8 BOM'
    return list(csv.reader(io.StringIO(body[1:])))


class ExportTests(FinanceInvoicingTestCase):
    def _get(self, url, user=None, **params):
        self.api.force_authenticate(user=user or self.admin)
        return self.api.get(url, params)

    def test_cell_blocks_formulas_but_keeps_numbers(self):
        from decimal import Decimal

        self.assertEqual(cell('=HYPERLINK("x")'), '\'=HYPERLINK("x")')
        self.assertEqual(cell('+234 803'), "'+234 803")
        self.assertEqual(cell(Decimal('-5.00')), '-5.00')
        self.assertEqual(cell(None), '')
        self.assertEqual(cell(True), 'Yes')

    def test_students_export(self):
        from academics.models import DataExportLog, Guardian

        Guardian.objects.filter(user=self.parent).update(
            full_name='Mama Ade', phone_number='08031234567',
        )
        response = self._get('/api/academics/exports/students/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('attachment; filename="students-', response['Content-Disposition'])
        rows = _read(response)
        self.assertEqual(rows[0][0], 'Admission number')
        self.assertEqual(len(rows), 4)
        by_adm = {r[0]: r for r in rows[1:]}
        first = by_adm[self.students[0].admission_number]
        self.assertEqual(first[7:10], ['JSS1', 'A', 'Active'])
        self.assertEqual(first[10], 'Mama Ade')
        self.assertEqual(first[12], '08031234567')
        self.assertEqual(first[13], self.parent.email)

        log = DataExportLog.objects.get()
        self.assertEqual((log.kind, log.actor, log.row_count), ('students', self.admin, 3))

    def test_students_filters(self):
        rows = _read(self._get(
            '/api/academics/exports/students/', search=self.students[1].admission_number,
        ))
        self.assertEqual(len(rows), 2)
        rows = _read(self._get(
            '/api/academics/exports/students/',
            class_level=str(self.other_class_level.pk), term=str(self.term.pk),
        ))
        self.assertEqual(len(rows), 1)  # header only
        bad = self._get('/api/academics/exports/students/', term='nope')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_gates(self):
        self.assertEqual(
            self._get('/api/academics/exports/students/', user=self.bursar).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        for url in ('/api/finance/exports/invoices/', '/api/finance/exports/payments/'):
            self.assertEqual(self._get(url, user=self.bursar).status_code, status.HTTP_200_OK)
            self.assertEqual(self._get(url, user=self.teacher).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self._get(url, user=self.parent).status_code, status.HTTP_403_FORBIDDEN)

    def _bill_and_pay(self):
        self._make_fees()
        self._generate(self.bursar)
        from finance.models import Invoice

        inv0 = Invoice.objects.get(student=self.students[0], term=self.term)
        self.api.force_authenticate(user=self.bursar)
        self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(inv0.pk), 'amount': '50000.00', 'method': 'cash', 'reference': 'CASH-X-1'},
            format='json',
        )
        return inv0

    def test_invoices_export_matches_list(self):
        from finance.models import FinanceAuditLog

        self._bill_and_pay()
        listed = self._get('/api/finance/invoices/', user=self.bursar, term=str(self.term.pk))
        rows = _read(self._get(
            '/api/finance/exports/invoices/', user=self.bursar, term=str(self.term.pk),
        ))
        count = listed.data['count'] if isinstance(listed.data, dict) else len(listed.data)
        self.assertEqual(len(rows) - 1, count)
        row0 = next(r for r in rows[1:] if r[1] == self.students[0].admission_number)
        self.assertEqual(row0[3], 'JSS1 A')
        self.assertEqual(row0[6], 'PTA Levy; Sports Fee; Tuition')
        self.assertEqual(row0[7:10], ['157500.50', '50000.00', '107500.50'])
        self.assertEqual(row0[10], 'Partially paid')
        self.assertTrue(
            FinanceAuditLog.objects.filter(action=FinanceAuditLog.Action.DATA_EXPORTED).exists()
        )
        other = _read(self._get(
            '/api/finance/exports/invoices/', class_level=str(self.other_class_level.pk),
        ))
        self.assertEqual(len(other), 1)

    def test_payments_export(self):
        self._bill_and_pay()
        rows = _read(self._get('/api/finance/exports/payments/', status='success'))
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1][2].startswith('manual-'))
        self.assertEqual(rows[1][7:10], ['50000.00', 'Cash', 'Success'])
        self.assertEqual(rows[1][10], self.bursar.email)
        self.assertEqual(len(_read(self._get('/api/finance/exports/payments/', status='failed'))), 1)
        self.assertEqual(
            self._get('/api/finance/exports/payments/', status='bogus').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_fees_owed_export(self):
        self._bill_and_pay()
        rows = _read(self._get(
            '/api/finance/exports/owed/', user=self.bursar, min_balance='110000',
        ))
        self.assertEqual(len(rows), 3)  # the student who paid part is under 110,000
        all_rows = _read(self._get('/api/finance/exports/owed/', user=self.bursar))
        row0 = next(r for r in all_rows[1:] if r[0] == self.students[0].admission_number)
        self.assertEqual(row0[5], '107500.50')
        self.assertEqual(row0[10], self.parent.email)

    def test_class_results_export(self):
        from academics.models import Subject
        from assessment.models import AssessmentComponent, Score, TermResultSummary

        maths = Subject.objects.create(name='Maths', code='MTH')
        ca = AssessmentComponent.objects.create(
            subject=maths, class_level=self.class_level, term=self.term,
            name='CA', weight_percentage='40', max_score='20',
        )
        exam = AssessmentComponent.objects.create(
            subject=maths, class_level=self.class_level, term=self.term,
            name='Exam', weight_percentage='60', max_score='60',
        )
        Score.objects.create(student=self.students[0], assessment_component=ca, score='10', entered_by=self.admin)
        Score.objects.create(student=self.students[0], assessment_component=exam, score='60', entered_by=self.admin)
        TermResultSummary.objects.create(
            student=self.students[0], term=self.term, overall_average='80.00',
            class_position=1, teacher_remark='Good work',
        )
        response = self._get(
            '/api/assessment/exports/class-results/',
            class_level=str(self.class_level.pk), arm=str(self.arm.pk), term=str(self.term.pk),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = _read(response)
        self.assertEqual(
            rows[0][:6], ['Position', 'Admission number', 'Student', 'Maths: CA (/20.00)',
                          'Maths: Exam (/60.00)', 'Maths: Total'],
        )
        self.assertEqual(len(rows), 4)
        top = rows[1]
        self.assertEqual(top[0], '1')
        self.assertEqual(top[3:7], ['10.00', '60.00', '80.00', '80.00'])
        self.assertEqual(top[7:10], ['0', 'No', 'Good work'])
        self.assertEqual(
            self._get('/api/assessment/exports/class-results/', user=self.teacher,
                      class_level=str(self.class_level.pk), arm=str(self.arm.pk),
                      term=str(self.term.pk)).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self._get('/api/assessment/exports/class-results/').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
