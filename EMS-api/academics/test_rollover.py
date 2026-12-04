"""Term rollover and end-of-year promotion (POST /api/academics/rollover/)."""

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
from assessment.models import AssessmentComponent
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/academics/rollover/'


class RolloverTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.admin = User.objects.create_user(email='adm-ro@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.teacher = User.objects.create_user(email='t-ro@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.teacher, role=SchoolMembership.Role.TEACHER)

        self.s1 = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 20), is_active=True)
        self.s2 = Session.objects.create(name='2027/2028', start_date=date(2027, 9, 1), end_date=date(2028, 7, 20))
        self.t1 = Term.objects.create(session=self.s1, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15), is_active=True)
        self.t2 = Term.objects.create(session=self.s1, name='2nd', start_date=date(2027, 1, 5), end_date=date(2027, 4, 1))
        self.t3 = Term.objects.create(session=self.s1, name='3rd', start_date=date(2027, 4, 20), end_date=date(2027, 7, 20))
        self.n1 = Term.objects.create(session=self.s2, name='1st', start_date=date(2027, 9, 1), end_date=date(2027, 12, 15))

        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.jss2 = ClassLevel.objects.create(name='JSS2')
        self.jss3 = ClassLevel.objects.create(name='JSS3')
        self.jss1a = Arm.objects.create(class_level=self.jss1, name='A')
        self.jss1b = Arm.objects.create(class_level=self.jss1, name='B')
        self.jss2a = Arm.objects.create(class_level=self.jss2, name='A')
        self.jss3a = Arm.objects.create(class_level=self.jss3, name='A')
        self.math = Subject.objects.create(name='Mathematics', code='MTH')

        self.ada = self._student('Ada', 'ADM-1')
        self.bola = self._student('Bola', 'ADM-2')
        self.chidi = self._student('Chidi', 'ADM-3')
        self.dayo = self._student('Dayo', 'ADM-4')
        for term in (self.t1, self.t3):
            self._enroll(self.ada, self.jss1a, term)
            self._enroll(self.bola, self.jss1a, term)
            self._enroll(self.chidi, self.jss1b, term)
            self._enroll(self.dayo, self.jss3a, term)

        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=self.math, class_level=self.jss1, arm=self.jss1a, term=self.t1,
        )
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.jss1, arm=self.jss1a, term=self.t1,
        )
        for name, weight in (('CA', 40), ('Exam', 60)):
            AssessmentComponent.objects.create(
                subject=self.math, class_level=self.jss1, term=self.t1, name=name,
                weight_percentage=Decimal(weight), max_score=Decimal(weight),
            )

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)

    def _student(self, first, adm):
        return Student.objects.create(
            first_name=first, last_name='Test', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=adm, admission_date=date(2026, 9, 1),
        )

    def _enroll(self, student, arm, term):
        return Enrollment.objects.create(
            student=student, class_level=arm.class_level, arm=arm, session=term.session, term=term,
        )

    def _post(self, **body):
        return self.api.post(URL, body, format='json')

    def _target_rows(self, term):
        return {
            e.student.first_name: (e.class_level.name, e.arm.name)
            for e in Enrollment.objects.filter(term=term, status='active').select_related('student', 'class_level', 'arm')
        }

    # --- term rollover -----------------------------------------------------

    def test_term_rollover_preview_writes_nothing(self):
        response = self._post(source_term=str(self.t1.pk), target_term=str(self.t2.pk))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['mode'], 'term')
        self.assertFalse(response.data['applied'])
        self.assertEqual(response.data['totals']['enroll'], 4)
        self.assertEqual(response.data['copies'], {
            'subject_assignments': 1, 'form_teachers': 1, 'assessment_schemes': 1,
            'timetable_lessons': 0,
        })
        self.assertFalse(Enrollment.objects.filter(term=self.t2).exists())

    def test_term_rollover_run_copies_classes_and_is_rerunnable(self):
        response = self._post(source_term=str(self.t1.pk), target_term=str(self.t2.pk), dry_run=False)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['applied'])
        self.assertEqual(self._target_rows(self.t2), {
            'Ada': ('JSS1', 'A'), 'Bola': ('JSS1', 'A'), 'Chidi': ('JSS1', 'B'), 'Dayo': ('JSS3', 'A'),
        })
        self.assertTrue(ClassSubjectAssignment.objects.filter(term=self.t2, teacher=self.teacher).exists())
        self.assertTrue(ClassTeacherAssignment.objects.filter(term=self.t2).exists())
        self.assertEqual(AssessmentComponent.objects.filter(term=self.t2).count(), 2)

        again = self._post(source_term=str(self.t1.pk), target_term=str(self.t2.pk), dry_run=False)
        self.assertEqual(again.data['totals']['already_enrolled'], 4)
        self.assertEqual(again.data['totals']['enroll'], 0)
        self.assertEqual(again.data['copies'], {
            'subject_assignments': 0, 'form_teachers': 0, 'assessment_schemes': 0,
            'timetable_lessons': 0,
        })
        self.assertEqual(Enrollment.objects.filter(term=self.t2).count(), 4)

    def test_copies_can_be_switched_off_and_target_made_current(self):
        response = self._post(
            source_term=str(self.t1.pk), target_term=str(self.t2.pk), dry_run=False,
            copy_subject_assignments=False, copy_form_teachers=False,
            copy_assessment_schemes=False, make_target_current=True,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(ClassSubjectAssignment.objects.filter(term=self.t2).exists())
        self.t1.refresh_from_db(); self.t2.refresh_from_db()
        self.assertFalse(self.t1.is_active)
        self.assertTrue(self.t2.is_active)

    def test_inactive_teacher_assignments_are_not_copied(self):
        SchoolMembership.objects.filter(user=self.teacher).update(is_active=False)
        response = self._post(source_term=str(self.t1.pk), target_term=str(self.t2.pk))
        self.assertEqual(response.data['copies']['subject_assignments'], 0)
        self.assertEqual(response.data['copies_skipped'].get('subject_assignments_inactive_teacher'), 1)

    # --- promotion ---------------------------------------------------------

    def _promotion(self, **extra):
        body = {
            'source_term': str(self.t3.pk),
            'target_term': str(self.n1.pk),
            'class_map': [
                {'from': str(self.jss1.pk), 'to': str(self.jss2.pk)},
                {'from': str(self.jss3.pk), 'to': None},
            ],
        }
        body.update(extra)
        return self._post(**body)

    def test_preview_suggests_next_class_but_run_needs_full_map(self):
        preview = self._post(source_term=str(self.t3.pk), target_term=str(self.n1.pk))
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        mapping = {c['from_class_name']: (c['to_class_name'], c['suggested']) for c in preview.data['classes']}
        self.assertEqual(mapping, {'JSS1': ('JSS2', True), 'JSS3': ('Graduate', True)})
        run = self._post(source_term=str(self.t3.pk), target_term=str(self.n1.pk), dry_run=False)
        self.assertEqual(run.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('JSS1', str(run.data))

    def test_missing_arm_is_a_conflict_that_blocks_the_run(self):
        preview = self._promotion()
        self.assertEqual(preview.data['mode'], 'promotion')
        self.assertEqual(preview.data['totals']['conflict'], 1)
        self.assertIn('no arm B', preview.data['conflicts'][0])
        run = self._promotion(dry_run=False)
        self.assertEqual(run.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Enrollment.objects.filter(term=self.n1).exists())

    def test_promotion_with_arm_map_graduates_and_exceptions(self):
        response = self._promotion(
            dry_run=False,
            class_map=[
                {'from': str(self.jss1.pk), 'to': str(self.jss2.pk), 'arm_map': {str(self.jss1b.pk): str(self.jss2a.pk)}},
                {'from': str(self.jss3.pk), 'to': None},
            ],
            student_actions={str(self.bola.pk): 'repeat'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self._target_rows(self.n1), {
            'Ada': ('JSS2', 'A'), 'Bola': ('JSS1', 'A'), 'Chidi': ('JSS2', 'A'),
        })
        dayo_source = Enrollment.objects.get(student=self.dayo, term=self.t3)
        self.assertEqual(dayo_source.status, Enrollment.Status.GRADUATED)
        self.assertEqual(response.data['totals']['graduate'], 1)

    def test_withdraw_marks_source_and_skips_target(self):
        response = self._promotion(
            dry_run=False,
            class_map=[
                {'from': str(self.jss1.pk), 'to': str(self.jss2.pk), 'arm_map': {str(self.jss1b.pk): str(self.jss2a.pk)}},
                {'from': str(self.jss3.pk), 'to': None},
            ],
            student_actions={str(self.ada.pk): 'withdraw'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertNotIn('Ada', self._target_rows(self.n1))
        self.assertEqual(Enrollment.objects.get(student=self.ada, term=self.t3).status, 'withdrawn')

    # --- guards ------------------------------------------------------------

    def test_target_must_be_later_and_different(self):
        self.assertEqual(self._post(source_term=str(self.t2.pk), target_term=str(self.t2.pk)).status_code, 400)
        self.assertEqual(self._post(source_term=str(self.t2.pk), target_term=str(self.t1.pk)).status_code, 400)

    def test_only_admins(self):
        self.api.force_authenticate(user=self.teacher)
        response = self._post(source_term=str(self.t1.pk), target_term=str(self.t2.pk))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
