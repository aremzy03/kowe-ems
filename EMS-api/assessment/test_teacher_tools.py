"""Teacher tools (item 11): published lock, class list, progress, bulk remarks, marks ready."""

from datetime import date
from decimal import Decimal
from unittest import mock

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
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    Subject,
    Term,
)
from assessment.models import AssessmentComponent, MarksReady, Score, TermResultSummary
from attendance.models import DailyAttendance
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()


class TeacherToolsTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.session = Session.objects.create(
            name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1),
        )
        self.term = Term.objects.create(
            session=self.session, name='1st', start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 15), is_active=True,
        )
        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.arm_a = Arm.objects.create(class_level=self.jss1, name='A')
        self.arm_b = Arm.objects.create(class_level=self.jss1, name='B')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')

        def member(email, role):
            user = User.objects.create_user(email=email, password='x')
            SchoolMembership.objects.create(user=user, role=role)
            return user

        self.teacher = member('ada-tt@example.com', SchoolMembership.Role.TEACHER)
        self.other = member('other-tt@example.com', SchoolMembership.Role.TEACHER)
        self.admin = member('admin-tt@example.com', SchoolMembership.Role.ADMIN)
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.jss1, arm=self.arm_a, term=self.term,
        )
        ClassTeacherAssignment.objects.create(
            teacher=self.other, class_level=self.jss1, arm=self.arm_b, term=self.term,
        )
        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=self.maths, class_level=self.jss1, arm=self.arm_a, term=self.term,
        )
        self.ca = AssessmentComponent.objects.create(
            subject=self.maths, class_level=self.jss1, term=self.term, name='CA',
            weight_percentage=Decimal('40'), max_score=Decimal('40'),
        )
        self.exam = AssessmentComponent.objects.create(
            subject=self.maths, class_level=self.jss1, term=self.term, name='Exam',
            weight_percentage=Decimal('60'), max_score=Decimal('60'),
        )

        def student(n, arm):
            s = Student.objects.create(
                first_name=f'S{n}', last_name='Obi', date_of_birth=date(2014, 1, 1), gender='female',
                admission_number=f'TT-{n}', admission_date=date(2026, 9, 1),
            )
            Enrollment.objects.create(
                student=s, class_level=self.jss1, arm=arm, session=self.session, term=self.term,
            )
            return s

        self.s1 = student(1, self.arm_a)
        self.s2 = student(2, self.arm_a)
        self.b1 = student(3, self.arm_b)
        guardian = Guardian.objects.create(full_name='Mrs Obi', phone_number='08030000001')
        StudentGuardianLink.objects.create(student=self.s1, guardian=guardian, is_primary_contact=True)
        other_guardian = Guardian.objects.create(full_name='Mr Bello', phone_number='08030000009')
        StudentGuardianLink.objects.create(student=self.b1, guardian=other_guardian)

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def as_user(self, user):
        self.api.force_authenticate(user=user)
        return self.api

    # 11c -------------------------------------------------------------------
    def test_broadsheet_reports_published(self):
        params = {
            'class_level': str(self.jss1.pk), 'arm': str(self.arm_a.pk),
            'term': str(self.term.pk), 'subject': str(self.maths.pk),
        }
        response = self.as_user(self.teacher).get('/api/assessment/broadsheet/', params)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['is_published'])
        TermResultSummary.objects.create(student=self.s1, term=self.term, overall_average=Decimal('60'), is_published=True)
        response = self.as_user(self.teacher).get('/api/assessment/broadsheet/', params)
        self.assertTrue(response.data['is_published'])

    def test_broadsheet_carries_average_and_position(self):
        params = {
            'class_level': str(self.jss1.pk), 'arm': str(self.arm_a.pk),
            'term': str(self.term.pk), 'subject': str(self.maths.pk),
        }
        response = self.as_user(self.teacher).get('/api/assessment/broadsheet/', params)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['computed_at'])
        row = next(r for r in response.data['rows'] if r['student'] == str(self.s1.pk))
        self.assertIsNone(row['overall_average'])
        self.assertIsNone(row['class_position'])

        TermResultSummary.objects.create(
            student=self.s1, term=self.term, overall_average=Decimal('72.50'), class_position=1,
        )
        response = self.as_user(self.teacher).get('/api/assessment/broadsheet/', params)
        row = next(r for r in response.data['rows'] if r['student'] == str(self.s1.pk))
        self.assertEqual(row['overall_average'], '72.50')
        self.assertEqual(row['class_position'], 1)
        self.assertIsNotNone(response.data['computed_at'])

    def test_form_teacher_sees_whole_class_broadsheet_only(self):
        def get(arm):
            return self.as_user(self.other).get('/api/assessment/broadsheet/', {
                'class_level': str(self.jss1.pk), 'arm': str(arm.pk), 'term': str(self.term.pk),
            })

        response = get(self.arm_b)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['subjects'][0]['subject_name'], 'Mathematics')
        response = get(self.arm_a)
        self.assertEqual(response.status_code, 400)
        self.assertIn("don't teach", str(response.data))

    # 11e -------------------------------------------------------------------
    def test_form_teacher_sees_only_their_class_with_guardians(self):
        response = self.as_user(self.teacher).get('/api/academics/my-class/')
        self.assertEqual(response.status_code, 200, response.data)
        [klass] = response.data['classes']
        self.assertEqual(klass['class_name'], 'JSS1 A')
        names = [s['admission_number'] for s in klass['students']]
        self.assertEqual(sorted(names), ['TT-1', 'TT-2'])
        self.assertNotIn('TT-3', str(response.data))
        self.assertNotIn('08030000009', str(response.data))
        first = next(s for s in klass['students'] if s['admission_number'] == 'TT-1')
        self.assertEqual(first['guardians'][0]['name'], 'Mrs Obi')
        self.assertEqual(first['guardians'][0]['phone_number'], '08030000001')
        self.assertNotIn('fees', str(response.data).lower())

    def test_class_list_is_teacher_only_and_empty_without_assignment(self):
        self.assertEqual(self.as_user(self.admin).get('/api/academics/my-class/').status_code, 403)
        teacher = User.objects.create_user(email='none-tt@example.com', password='x')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        response = self.as_user(teacher).get('/api/academics/my-class/')
        self.assertEqual(response.data['classes'], [])

    # 11f -------------------------------------------------------------------
    def test_progress_counts_scores_register_and_remarks(self):
        Score.objects.create(student=self.s1, assessment_component=self.ca, score=Decimal('30'), entered_by=self.teacher)
        Score.objects.create(student=self.s1, assessment_component=self.exam, score=Decimal('50'), entered_by=self.teacher)
        Score.objects.create(student=self.s2, assessment_component=self.ca, score=Decimal('20'), entered_by=self.teacher)
        TermResultSummary.objects.create(student=self.s1, term=self.term, overall_average=Decimal('60'), teacher_remark='Good.')
        TermResultSummary.objects.create(student=self.s2, term=self.term, overall_average=Decimal('60'))

        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 9, 10)):
            response = self.as_user(self.teacher).get('/api/assessment/my-progress/')
        self.assertEqual(response.status_code, 200, response.data)
        [a] = response.data['assignments']
        self.assertEqual(a['student_count'], 2)
        self.assertEqual({c['name']: c['scored'] for c in a['components']}, {'CA': 2, 'Exam': 1})
        self.assertEqual(a['students_complete'], 1)
        self.assertFalse(a['is_complete'])
        [fc] = response.data['form_classes']
        self.assertEqual(fc['register_today'], 'not_taken')
        self.assertEqual(fc['remarks_written'], 1)
        self.assertEqual(fc['remarks_to_write'], 1)

        DailyAttendance.objects.create(
            student=self.s1, class_level=self.jss1, arm=self.arm_a, term=self.term,
            date=date(2026, 9, 10), status='present', marked_by=self.teacher,
        )
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 9, 10)):
            fc = self.as_user(self.teacher).get('/api/assessment/my-progress/').data['form_classes'][0]
        self.assertEqual(fc['register_today'], 'partial')

    # 11g -------------------------------------------------------------------
    def test_bulk_remarks_saves_rows_and_reports_failures(self):
        TermResultSummary.objects.create(student=self.s1, term=self.term, overall_average=Decimal('60'))
        # s2 has no summary yet; b1 is another teacher's class.
        TermResultSummary.objects.create(student=self.b1, term=self.term, overall_average=Decimal('60'))
        body = {
            'term': str(self.term.pk),
            'rows': [
                {'student': str(self.s1.pk), 'teacher_remark': 'A pleasure to teach.'},
                {'student': str(self.s2.pk), 'teacher_remark': 'Keep going.'},
                {'student': str(self.b1.pk), 'teacher_remark': 'Not mine.'},
            ],
        }
        response = self.as_user(self.teacher).patch('/api/assessment/results/remarks/bulk/', body, format='json')
        self.assertEqual(response.status_code, status.HTTP_207_MULTI_STATUS, response.data)
        self.assertEqual(response.data['succeeded'], 1)
        by_student = {r['student']: r for r in response.data['results']}
        self.assertTrue(by_student[str(self.s1.pk)]['success'])
        self.assertIn('Recompute', by_student[str(self.s2.pk)]['error'])
        self.assertFalse(by_student[str(self.b1.pk)]['success'])
        self.assertEqual(TermResultSummary.objects.get(student=self.s1).teacher_remark, 'A pleasure to teach.')
        self.assertEqual(TermResultSummary.objects.get(student=self.b1).teacher_remark, '')

    def test_bulk_remarks_rejects_duplicates(self):
        row = {'student': str(self.s1.pk), 'teacher_remark': 'x'}
        response = self.as_user(self.teacher).patch(
            '/api/assessment/results/remarks/bulk/', {'term': str(self.term.pk), 'rows': [row, row]}, format='json',
        )
        self.assertEqual(response.status_code, 400)

    # 11i -------------------------------------------------------------------
    def test_marks_ready_flag_round_trip(self):
        scope = {
            'subject': str(self.maths.pk), 'class_level': str(self.jss1.pk),
            'arm': str(self.arm_a.pk), 'term': str(self.term.pk),
        }
        response = self.as_user(self.teacher).post('/api/assessment/marks-ready/', scope, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(MarksReady.objects.count(), 1)

        status_response = self.as_user(self.admin).get(
            '/api/assessment/results/class/',
            {'class_level': scope['class_level'], 'arm': scope['arm'], 'term': scope['term']},
        )
        [subject] = status_response.data['subjects_ready']
        self.assertTrue(subject['is_ready'])
        self.assertEqual(subject['ready_by_name'], 'ada-tt@example.com')

        response = self.as_user(self.teacher).delete(
            '/api/assessment/marks-ready/?' + '&'.join(f'{k}={v}' for k, v in scope.items()),
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(MarksReady.objects.count(), 0)

    def test_marks_ready_needs_the_assignment(self):
        scope = {
            'subject': str(self.maths.pk), 'class_level': str(self.jss1.pk),
            'arm': str(self.arm_b.pk), 'term': str(self.term.pk),
        }
        response = self.as_user(self.teacher).post('/api/assessment/marks-ready/', scope, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn("don't teach", str(response.data))
