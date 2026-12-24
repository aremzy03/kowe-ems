"""Deleting a student, and a school's attendance, remarks and parent contacts."""

import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.test import override_settings
from rest_framework import status

from academics.models import (
    ActivityLog,
    Enrollment,
    Guardian,
    Student,
    StudentGuardianLink,
    Term,
)
from assessment.models import TermResultSummary
from attendance.models import AttendanceAuditLog, DailyAttendance
from documents.models import StoredDocument
from documents.services import store_document
from finance.models import Invoice, Payment
from finance.tests import FinanceInvoicingTestCase
from memberships.models import SchoolMembership

RECORDS = '/api/academics/records-deletion/'


def run_file_deletions():
    """Run queued file deletions in place; there is no worker in tests."""
    from documents.tasks import delete_objects

    return mock.patch.object(
        delete_objects, 'delay', side_effect=lambda *args: delete_objects.apply(args=args),
    )


class DeletionFixture(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.media = Path(media.name)
        self.old_term = Term.objects.create(
            session=self.session, name=Term.Name.SECOND,
            start_date=date(2026, 5, 1), end_date=date(2026, 7, 1),
        )
        self.child, self.other = self.students[0], self.students[1]
        for student in (self.child, self.other):
            for term, day in ((self.old_term, date(2026, 5, 4)), (self.term, date(2026, 9, 7))):
                DailyAttendance.objects.create(
                    student=student, class_level=self.class_level, arm=self.arm, term=term,
                    date=day, status='present', marked_by=self.teacher, remarks='Came in tears',
                )
                TermResultSummary.objects.create(
                    student=student, term=term, overall_average=Decimal('60'),
                    teacher_remark='Good', is_published=True,
                )
        self.api.force_authenticate(user=self.admin)

    def document(self, kind, student, term=None):
        import uuid

        return store_document(
            kind=kind, object_id=uuid.uuid4(), data=b'%PDF', key_parts=('files', 'v1.pdf'),
            template_version='1', student=student, term=term,
        )

    def delete_student(self, student):
        with run_file_deletions(), self.captureOnCommitCallbacks(execute=True):
            response = self.api.delete(f'/api/academics/students/{student.pk}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data

    def delete_records(self, expect=status.HTTP_200_OK, **body):
        with run_file_deletions(), self.captureOnCommitCallbacks(execute=True):
            response = self.api.post(RECORDS, body, format='json')
        self.assertEqual(response.status_code, expect, response.data)
        return response.data


class StudentDeletionTests(DeletionFixture):
    def test_without_payment_records_everything_goes(self):
        card = self.document(StoredDocument.Kind.REPORT_CARD, self.child, self.old_term)
        self.assertTrue((self.media / card.storage_key).exists())
        contact = Guardian.objects.create(full_name='Aunt', phone_number='0803')
        shared = Guardian.objects.create(full_name='Uncle')
        StudentGuardianLink.objects.create(student=self.child, guardian=contact)
        for student in (self.child, self.other):
            StudentGuardianLink.objects.create(student=student, guardian=shared)

        self.assertFalse(self.delete_student(self.child)['payment_records_kept'])

        self.assertFalse(Student.all_students.filter(pk=self.child.pk).exists())
        self.assertFalse(StoredDocument.objects.exists())
        self.assertFalse((self.media / card.storage_key).exists())
        self.assertFalse(Guardian.objects.filter(pk=contact.pk).exists())
        self.assertTrue(Guardian.objects.filter(pk=shared.pk).exists())
        self.assertEqual(DailyAttendance.objects.filter(student=self.other).count(), 2)
        entry = ActivityLog.objects.get(action='student_deleted')
        self.assertNotIn(self.child.last_name, str(entry.details))
        feed = self.api.get('/api/audit/activity/?area=school')
        self.assertIn('ADM-000', feed.data['results'][0]['summary'])

    def test_payment_records_keep_only_the_name(self):
        self._make_fees()
        self._generate(self.admin)
        invoice = Invoice.objects.get(student=self.child)
        payment = Payment.objects.create(
            invoice=invoice, amount=Decimal('1000'), reference='CASH-1', status='success',
            gateway='manual', method='cash', recorded_by=self.bursar,
        )
        receipt = self.document(StoredDocument.Kind.RECEIPT, self.child)
        self.document(StoredDocument.Kind.REPORT_CARD, self.child)
        self.api.force_authenticate(user=self.admin)

        self.assertTrue(self.delete_student(self.child)['payment_records_kept'])

        kept = Student.all_students.get(pk=self.child.pk)
        self.assertEqual((kept.first_name, kept.admission_number), ('First0', 'ADM-000'))
        self.assertIsNone(kept.date_of_birth)
        self.assertEqual(kept.gender, '')
        for name in ('enrollments', 'daily_attendance', 'attendance_audit_logs', 'guardian_links',
                     'term_result_summaries', 'scores', 'linking_codes'):
            self.assertFalse(getattr(kept, name).exists(), name)
        self.assertEqual(list(StoredDocument.objects.all()), [receipt])
        # Gone from the school's lists; still in finance.
        self.assertFalse(Student.objects.filter(pk=kept.pk).exists())
        self.assertEqual(
            self.api.get(f'/api/academics/students/{kept.pk}/').status_code, status.HTTP_404_NOT_FOUND,
        )
        row = self.api.get(f'/api/finance/invoices/{invoice.pk}/')
        self.assertEqual(row.status_code, status.HTTP_200_OK, row.data)
        self.assertEqual(
            self.api.get(f'/api/finance/students/{kept.pk}/fees/').status_code, status.HTTP_200_OK,
        )
        pdf = self.api.get(f'/api/finance/payments/{payment.pk}/receipt/')
        self.assertEqual(pdf.status_code, status.HTTP_200_OK)
        # A new student can take the admission number.
        body = {
            'first_name': 'New', 'last_name': 'Child', 'date_of_birth': '2014-02-02',
            'gender': 'female', 'admission_number': 'ADM-000', 'admission_date': '2026-09-01',
        }
        created = self.api.post('/api/academics/students/', body, format='json')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        again = self.api.post('/api/academics/students/', body, format='json')
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST, again.data)
        self.assertIn('admission_number', again.data)
        body.pop('date_of_birth')
        missing = self.api.post('/api/academics/students/', body, format='json')
        self.assertIn('date_of_birth', missing.data)

    def test_only_an_admin_can(self):
        for user in (self.bursar, self.teacher, self.parent):
            self.api.force_authenticate(user=user)
            self.assertEqual(
                self.api.delete(f'/api/academics/students/{self.child.pk}/').status_code, 403)
            self.assertEqual(
                self.api.post(RECORDS, {'what': 'contacts', 'dry_run': False}, format='json').status_code, 403)


class RecordsDeletionTests(DeletionFixture):
    def test_attendance_of_a_past_term(self):
        card = self.document(StoredDocument.Kind.REPORT_CARD, self.child, self.old_term)
        current_card = self.document(StoredDocument.Kind.REPORT_CARD, self.child, self.term)
        self.assertEqual(AttendanceAuditLog.objects.count(), 4)
        body = {'what': 'attendance', 'term': str(self.old_term.pk)}
        # Counting is the default and deletes nothing.
        self.assertEqual(self.delete_records(**body)['count'], 2)
        self.assertEqual(DailyAttendance.objects.count(), 4)

        self.delete_records(**body, dry_run=False)
        self.assertEqual(set(DailyAttendance.objects.values_list('term', flat=True)), {self.term.pk})
        self.assertEqual(AttendanceAuditLog.objects.count(), 2)
        self.assertEqual(list(StoredDocument.objects.all()), [current_card])
        self.assertFalse((self.media / card.storage_key).exists())
        entry = ActivityLog.objects.get(action='records_deleted')
        self.assertEqual(entry.details['count'], 2)

    def test_remarks_of_one_student(self):
        data = self.delete_records(what='remarks', student=str(self.child.pk), dry_run=False)
        self.assertEqual(data['count'], 4)
        self.assertFalse(DailyAttendance.objects.filter(student=self.child).exclude(remarks='').exists())
        self.assertFalse(
            TermResultSummary.objects.filter(student=self.child).exclude(teacher_remark='').exists())
        # The marks themselves, and other students, are untouched.
        self.assertEqual(DailyAttendance.objects.filter(student=self.child).count(), 2)
        self.assertEqual(TermResultSummary.objects.filter(teacher_remark='Good').count(), 2)

    def test_scope_is_checked(self):
        for body in (
            {'what': 'attendance'},
            {'what': 'attendance', 'term': str(self.term.pk)},  # current term
            {'what': 'remarks', 'term': str(self.old_term.pk), 'student': str(self.child.pk)},
            {'what': 'contacts', 'term': str(self.old_term.pk)},
            {'what': 'marks', 'term': str(self.old_term.pk)},
        ):
            self.delete_records(expect=400, **body, dry_run=False)
        self.assertEqual(DailyAttendance.objects.count(), 4)

    def test_contacts_of_students_who_left(self):
        third = self.students[2]
        Enrollment.objects.filter(student=self.child).update(status='withdrawn')
        # Left once, but came back: a later placement is active.
        Enrollment.objects.create(
            student=third, class_level=self.class_level, arm=self.arm, session=self.session,
            term=self.old_term, status='withdrawn',
        )
        shared = Guardian.objects.create(full_name='Both')
        back = Guardian.objects.create(full_name='Back')
        StudentGuardianLink.objects.create(student=third, guardian=back)
        for student in (self.child, self.other):
            StudentGuardianLink.objects.create(student=student, guardian=shared)

        preview = self.delete_records(what='contacts')
        self.assertEqual((preview['count'], preview['with_account']), (1, 1))
        self.delete_records(what='contacts', dry_run=False)
        self.assertEqual(set(Guardian.objects.all()), {shared, back})
        self.assertFalse(StudentGuardianLink.objects.filter(student=self.child).exists())
        self.assertFalse(SchoolMembership.objects.filter(user=self.parent).exists())
        self.assertTrue(SchoolMembership.objects.filter(user=self.other_parent).exists())
