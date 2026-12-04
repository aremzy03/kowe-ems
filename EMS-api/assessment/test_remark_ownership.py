"""The class teacher's report-card remark belongs to the form teacher."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import (
    Arm,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Session,
    Student,
    Subject,
    Term,
)
from assessment.models import TermResultSummary
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/assessment/results/remarks/'


class RemarkOwnershipTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.term = Term.objects.create(session=session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15), is_active=True)
        jss1 = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(class_level=jss1, name='A')
        maths = Subject.objects.create(name='Mathematics', code='MTH')

        def member(email, role):
            user = User.objects.create_user(email=email, password='x')
            SchoolMembership.objects.create(user=user, role=role)
            return user

        self.form_teacher = member('form@example.com', SchoolMembership.Role.TEACHER)
        self.maths_teacher = member('maths@example.com', SchoolMembership.Role.TEACHER)
        self.admin = member('admin-rm@example.com', SchoolMembership.Role.ADMIN)
        ClassTeacherAssignment.objects.create(teacher=self.form_teacher, class_level=jss1, arm=self.arm, term=self.term)
        ClassSubjectAssignment.objects.create(
            teacher=self.maths_teacher, subject=maths, class_level=jss1, arm=self.arm, term=self.term,
        )

        self.student = Student.objects.create(
            first_name='Ada', last_name='Obi', date_of_birth=date(2014, 1, 1), gender='female',
            admission_number='ADM-RM1', admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(student=self.student, class_level=jss1, arm=self.arm, session=session, term=self.term)
        self.summary = TermResultSummary.objects.create(
            student=self.student, term=self.term, overall_average=Decimal('70'), class_position=1,
            teacher_remark='Hardworking and kind.',
        )
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def _patch(self, user, **body):
        self.api.force_authenticate(user=user)
        return self.api.patch(
            URL,
            {'student': str(self.student.pk), 'term': str(self.term.pk), **body},
            format='json',
        )

    def test_form_teacher_can_write_the_remark(self):
        response = self._patch(self.form_teacher, teacher_remark='A pleasure to teach.')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.teacher_remark, 'A pleasure to teach.')

    def test_subject_teacher_cannot_overwrite_it(self):
        response = self._patch(self.maths_teacher, teacher_remark='Overwritten.')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('form teacher of JSS1 A', str(response.data))
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.teacher_remark, 'Hardworking and kind.')

    def test_admin_can_still_write_both_remarks(self):
        response = self._patch(self.admin, teacher_remark='Edited by admin.', admin_remark='Promoted.')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_teacher_cannot_write_admin_remark(self):
        response = self._patch(self.form_teacher, admin_remark='Promoted.')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def _roster(self, user):
        self.api.force_authenticate(user=user)
        return self.api.get(URL, {'term': str(self.term.pk)})

    def test_roster_lists_form_class_with_saved_remark(self):
        response = self._roster(self.form_teacher)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        [row] = response.data['results']
        self.assertEqual(row['student'], str(self.student.pk))
        self.assertEqual(row['class_name'], 'JSS1 A')
        self.assertEqual(row['teacher_remark'], 'Hardworking and kind.')
        self.assertTrue(row['can_edit'])

    def test_roster_is_empty_for_a_subject_teacher(self):
        response = self._roster(self.maths_teacher)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['results'], [])

    def test_roster_flags_published_and_missing_summary(self):
        self.summary.is_published = True
        self.summary.save(update_fields=['is_published'])
        self.assertFalse(self._roster(self.form_teacher).data['results'][0]['can_edit'])
        self.assertTrue(self._roster(self.admin).data['results'][0]['can_edit'])

        self.summary.delete()
        row = self._roster(self.form_teacher).data['results'][0]
        self.assertFalse(row['has_summary'])
        self.assertFalse(row['can_edit'])

    def test_roster_needs_a_term(self):
        self.api.force_authenticate(user=self.form_teacher)
        self.assertEqual(self.api.get(URL).status_code, status.HTTP_400_BAD_REQUEST)
