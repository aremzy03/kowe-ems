"""Bulk student import (CSV) and the student profile endpoint."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import (
    Arm,
    ClassLevel,
    Enrollment,
    Session,
    Student,
    StudentGuardianLink,
    Term,
)
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
IMPORT_URL = '/api/academics/students/import/'

GOOD = (
    'First Name,Surname,Admission No,DOB,Sex,Guardian,Phone,Relationship,Class,Arm\n'
    'Ada,Obi,ADM-1,14/03/2014,F,Ngozi Obi,08031234567,mother,JSS1,A\n'
    'Bola,Ade,ADM-2,2014-05-01,male,,,,JSS1,\n'
)


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.admin = User.objects.create_user(email='adm-imp@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.term = Term.objects.create(session=self.session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 1), is_active=True)
        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.jss1a = Arm.objects.create(class_level=self.jss1, name='A')
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)


class StudentImportTests(_Base):
    def _upload(self, text, **fields):
        upload = SimpleUploadedFile('students.csv', text.encode('utf-8-sig'), content_type='text/csv')
        return self.api.post(IMPORT_URL, {'file': upload, **fields}, format='multipart')

    def test_preview_accepts_forgiving_headers_and_writes_nothing(self):
        response = self._upload(GOOD, term=str(self.term.pk))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['totals'], {'rows': 2, 'valid': 2, 'errors': 0, 'will_enroll': 2})
        # Single-arm class: the blank arm resolves to JSS1 A.
        self.assertEqual(response.data['rows'][1]['arm_name'], 'A')
        self.assertFalse(Student.objects.exists())

    def test_import_creates_students_codes_guardians_and_enrollments(self):
        response = self._upload(GOOD, term=str(self.term.pk), dry_run='false')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['applied'])
        ada = Student.objects.get(admission_number='ADM-1')
        self.assertEqual(ada.date_of_birth, date(2014, 3, 14))  # day-first
        self.assertEqual(ada.gender, 'female')
        self.assertEqual(StudentGuardianLink.objects.get(student=ada).guardian.phone_number, '08031234567')
        self.assertEqual(Enrollment.objects.filter(term=self.term).count(), 2)
        codes = [row['linking_code'] for row in response.data['created']]
        self.assertTrue(all(codes))

    def test_errors_block_import_unless_skipping(self):
        Student.objects.create(
            first_name='X', last_name='Y', date_of_birth=date(2014, 1, 1), gender='male',
            admission_number='ADM-OLD', admission_date=date(2026, 9, 1),
        )
        text = (
            'first_name,last_name,admission_number,date_of_birth,gender,class\n'
            'Ok,Row,ADM-9,01/01/2014,f,JSS1\n'
            ',NoFirst,ADM-10,01/01/2014,f,\n'
            'Dup,Old,ADM-OLD,01/01/2014,m,\n'
            'Bad,Date,ADM-11,31/02/2014,m,\n'
            'Bad,Class,ADM-12,01/01/2014,m,SS9\n'
            'Twice,One,ADM-13,01/01/2014,m,\n'
            'Twice,Two,ADM-13,01/01/2014,m,\n'
        )
        preview = self._upload(text, term=str(self.term.pk))
        self.assertEqual(preview.data['totals']['valid'], 1)
        errors = {r['admission_number']: ' '.join(r['errors']) for r in preview.data['rows'] if r['errors']}
        self.assertIn('First name is required', errors['ADM-10'])
        self.assertIn('already exists', errors['ADM-OLD'])
        self.assertIn('not a date', errors['ADM-11'])
        self.assertIn('Unknown class', errors['ADM-12'])
        self.assertIn('more than once', errors['ADM-13'])

        blocked = self._upload(text, term=str(self.term.pk), dry_run='false')
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Student.objects.filter(admission_number='ADM-9').exists())

        partial = self._upload(text, term=str(self.term.pk), dry_run='false', skip_invalid='true')
        self.assertEqual(partial.status_code, status.HTTP_200_OK, partial.data)
        self.assertEqual(len(partial.data['created']), 1)

    def test_missing_classes_and_arms_need_admin_opt_in(self):
        Arm.objects.create(class_level=self.jss1, name='B')
        text = (
            'first_name,last_name,admission_number,date_of_birth,gender,relationship,class,arm\n'
            'Ada,Obi,ADM-20,01/01/2014,f,aunt,JSS2,A\n'
            'Bola,Ade,ADM-21,01/01/2014,m,mother,jss2,A\n'
            'Chi,Eze,ADM-22,01/01/2014,m,,JSS1,C\n'
            'Dan,Ibe,ADM-23,01/01/2014,m,,JSS1,A\n'
            'Eve,Oke,ADM-24,01/01/2014,f,,SS3,\n'
        )
        preview = self._upload(text, term=str(self.term.pk))
        self.assertEqual(preview.data['totals']['valid'], 1)
        self.assertEqual(preview.data['missing']['classes'], ['JSS2'])
        self.assertIn({'class_name': 'JSS1', 'arm_name': 'C'}, preview.data['missing']['arms'])
        self.assertIn({'class_name': 'JSS2', 'arm_name': 'A'}, preview.data['missing']['arms'])
        # Unknown relationships become "guardian" with a warning, not an error.
        self.assertIn('saved as guardian', preview.data['rows'][0]['warnings'][0])

        allowed = self._upload(text, term=str(self.term.pk), create_missing='true')
        self.assertEqual(allowed.data['totals'], {'rows': 5, 'valid': 4, 'errors': 1, 'will_enroll': 4})
        self.assertFalse(ClassLevel.objects.filter(name='JSS2').exists())  # preview writes nothing
        self.assertIn('fill the arm column', ' '.join(allowed.data['rows'][4]['errors']))

        done = self._upload(text, term=str(self.term.pk), create_missing='true', skip_invalid='true', dry_run='false')
        self.assertEqual(done.status_code, status.HTTP_200_OK, done.data)
        self.assertEqual(done.data['created_classes'], ['JSS2'])
        jss2 = ClassLevel.objects.get(name='JSS2')
        self.assertEqual(list(jss2.arms.values_list('name', flat=True)), ['A'])  # created once
        self.assertTrue(Arm.objects.filter(class_level=self.jss1, name='C').exists())
        self.assertEqual(Enrollment.objects.filter(class_level=jss2, arm__name='A').count(), 2)
        self.assertFalse(ClassLevel.objects.filter(name__iexact='SS3').exists())

    def test_missing_required_columns_is_a_file_error(self):
        response = self._upload('name,class\nAda,JSS1\n')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Missing columns', str(response.data))

    def test_without_term_class_is_ignored_with_warning(self):
        response = self._upload(GOOD)
        self.assertEqual(response.data['totals']['will_enroll'], 0)
        self.assertIn('choose a term', response.data['rows'][0]['warnings'][0])

    def test_template_download_and_admin_only(self):
        template = self.api.get(IMPORT_URL)
        self.assertEqual(template.status_code, status.HTTP_200_OK)
        self.assertIn(b'admission_number', template.content)
        teacher = User.objects.create_user(email='t-imp@example.com', password='x')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        self.api.force_authenticate(user=teacher)
        self.assertEqual(self._upload(GOOD).status_code, status.HTTP_403_FORBIDDEN)


def _xlsx(rows):
    import io

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class StudentImportExcelTests(_Base):
    def _upload(self, data, name='students.xlsx', **fields):
        upload = SimpleUploadedFile(
            name, data,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        return self.api.post(IMPORT_URL, {'file': upload, **fields}, format='multipart')

    def test_xlsx_with_date_cells_and_numeric_phone(self):
        from datetime import datetime

        data = _xlsx([
            ['First Name', 'Surname', 'Admission No', 'DOB', 'Sex', 'Guardian', 'Phone', 'Class'],
            ['Ada', 'Obi', 'ADM-1', datetime(2014, 3, 14), 'F', 'Ngozi Obi', 8031234567, 'JSS1'],
            [None, None, None, None, None, None, None, None],  # blank row skipped
            ['Bola', 'Ade', 1002, '01/05/2014', 'male', None, None, 'JSS1'],
        ])
        preview = self._upload(data, term=str(self.term.pk))
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        self.assertEqual(preview.data['totals']['valid'], 2)

        done = self._upload(data, term=str(self.term.pk), dry_run='false')
        self.assertTrue(done.data['applied'], done.data)
        ada = Student.objects.get(admission_number='ADM-1')
        self.assertEqual(ada.date_of_birth, date(2014, 3, 14))
        self.assertEqual(StudentGuardianLink.objects.get(student=ada).guardian.phone_number, '08031234567')
        # A whole number in Excel is "1002", not "1002.0".
        self.assertEqual(Student.objects.get(admission_number='1002').date_of_birth, date(2014, 5, 1))

    def test_bad_and_old_excel_files_are_clear_errors(self):
        broken = self._upload(b'PK\x03\x04 not really a workbook')
        self.assertEqual(broken.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Excel', str(broken.data['file']))
        old = self._upload(b'\xd0\xcf\x11\xe0' + b'0' * 64, name='students.xls')
        self.assertEqual(old.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('.xlsx', str(old.data['file']))
        missing = self._upload(_xlsx([['Name', 'Class'], ['Ada Obi', 'JSS1']]))
        self.assertIn('Missing columns', str(missing.data['file']))


class StudentProfileTests(_Base):
    def test_profile_collects_enrollment_results_attendance_and_fees(self):
        from assessment.models import TermResultSummary
        from finance.models import Invoice, Payment

        student = Student.objects.create_with_linking_code(
            first_name='Ada', last_name='Obi', date_of_birth=date(2014, 1, 1), gender='female',
            admission_number='ADM-P', admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(student=student, class_level=self.jss1, arm=self.jss1a, session=self.session, term=self.term)
        TermResultSummary.objects.create(student=student, term=self.term, overall_average=Decimal('71.50'), class_position=3)
        invoice = Invoice.objects.create(student=student, term=self.term, total_amount=Decimal('1000.00'))
        Payment.objects.create(
            invoice=invoice, amount=Decimal('400.00'), reference='manual-p1', status='success',
            gateway='manual', method='cash', recorded_by=self.admin,
        )

        response = self.api.get(f'/api/academics/students/{student.pk}/profile/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['current_enrollment']['class_name'], 'JSS1')
        self.assertTrue(response.data['linking_code'])
        term_row = response.data['terms'][0]
        self.assertEqual(term_row['results']['overall_average'], '71.50')
        self.assertFalse(term_row['results']['is_published'])
        self.assertIn('days_present', term_row['attendance'])
        self.assertEqual(response.data['finance']['paid_total'], '400.00')
        self.assertEqual(response.data['finance']['outstanding_total'], '600.00')
        self.assertEqual(len(response.data['finance']['recent_payments']), 1)


class ClassResultsStatusTests(_Base):
    def test_lists_enrolled_students_with_summary_and_publish_state(self):
        from assessment.models import TermResultSummary

        rows = []
        for i, name in enumerate(['Ada', 'Bola']):
            s = Student.objects.create(
                first_name=name, last_name='T', date_of_birth=date(2014, 1, 1), gender='female',
                admission_number=f'ADM-C{i}', admission_date=date(2026, 9, 1),
            )
            Enrollment.objects.create(student=s, class_level=self.jss1, arm=self.jss1a, session=self.session, term=self.term)
            rows.append(s)
        TermResultSummary.objects.create(
            student=rows[0], term=self.term, overall_average=Decimal('80'), class_position=1, is_published=True,
        )
        response = self.api.get(
            '/api/assessment/results/class/',
            {'class_level': str(self.jss1.pk), 'arm': str(self.jss1a.pk), 'term': str(self.term.pk)},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual((response.data['student_count'], response.data['with_summary'], response.data['published_count']), (2, 1, 1))
        self.assertEqual(response.data['rows'][0]['student_name'], 'T, Ada')
        self.assertTrue(response.data['rows'][0]['is_published'])
        self.assertFalse(response.data['rows'][1]['has_summary'])
