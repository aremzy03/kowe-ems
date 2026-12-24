"""PostHog event from attendance: attendance_marked."""

from datetime import date

from django.contrib.auth import get_user_model
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import (
    Arm, ClassLevel, ClassTeacherAssignment, Enrollment, Session, Student, Term,
)
from config.analytics_testing import AnalyticsCaptureMixin
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/attendance/daily/bulk-upsert/'


class AttendanceEventTests(AnalyticsCaptureMixin, TenantTestCase):
    def setUp(self):
        super().setUp()
        session = Session.objects.create(
            name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 31),
            is_active=True,
        )
        self.term = Term.objects.create(
            session=session, name=Term.Name.FIRST, start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 15), is_active=True,
        )
        self.class_level = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(name='A', class_level=self.class_level)
        self.teacher = User.objects.create_user(email='teacher-ev@example.com', password='x')
        self.accept_analytics(self.teacher)
        SchoolMembership.objects.create(
            user=self.teacher, role=SchoolMembership.Role.TEACHER, is_active=True,
        )
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        self.students = []
        for i in range(2):
            student = Student.objects.create(
                first_name=f'Pupil{i}', last_name='Okeke', admission_number=f'EV-{i}',
                gender=Student.Gender.FEMALE, date_of_birth=date(2014, 3, 1),
                admission_date=date(2026, 9, 1),
            )
            Enrollment.objects.create(
                student=student, class_level=self.class_level, arm=self.arm, session=session,
                term=self.term, status=Enrollment.Status.ACTIVE,
            )
            self.students.append(student)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.teacher)

    def _mark(self, statuses):
        payload = {
            'class_level_id': str(self.class_level.id),
            'arm_id': str(self.arm.id),
            'term_id': str(self.term.id),
            'date': '2026-09-10',
            'entries': [
                {'student_id': str(s.id), 'status': value, 'remarks': ''}
                for s, value in zip(self.students, statuses)
            ],
        }
        with self.committed():
            response = self.api.post(URL, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_attendance_marked_counts_changes(self):
        self._mark(['present', 'present'])
        self.sdk.capture.reset_mock()
        self._mark(['present', 'absent'])
        self.assert_event(
            'attendance_marked',
            distinct_id=self.teacher.pk,
            properties={
                'date': '2026-09-10', 'record_count': 2, 'changed_count': 1, 'role': 'teacher',
            },
        )

    def test_first_register_counts_every_row_as_changed(self):
        self._mark(['present', 'absent'])
        sent = self.assert_event(
            'attendance_marked',
            distinct_id=self.teacher.pk,
            properties={
                'date': '2026-09-10', 'record_count': 2, 'changed_count': 2, 'role': 'teacher',
            },
        )
        self.assertNotIn('Pupil', str(sent))
