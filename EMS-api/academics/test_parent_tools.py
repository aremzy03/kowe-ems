"""Parent tools (item 12): class on the child list, grades, contact and message choices."""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import (
    Arm,
    ClassLevel,
    ClassTeacherAssignment,
    Enrollment,
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    Subject,
    Term,
)
from assessment.models import AssessmentComponent, GradeBand, Score, TermResult, TermResultSummary
from communications.models import NotificationLog
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()


class ParentToolsTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.old_term = Term.objects.create(
            session=session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15),
        )
        self.term = Term.objects.create(
            session=session, name='2nd', start_date=date(2027, 1, 5), end_date=date(2027, 4, 1), is_active=True,
        )
        jss1 = ClassLevel.objects.create(name='JSS1')
        jss2 = ClassLevel.objects.create(name='JSS2')
        self.arm = Arm.objects.create(class_level=jss2, name='A')
        old_arm = Arm.objects.create(class_level=jss1, name='B')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')

        def member(email, role, first=''):
            user = User.objects.create_user(email=email, password='x', first_name=first)
            SchoolMembership.objects.create(user=user, role=role)
            return user

        self.parent = member('mum-pt@example.com', SchoolMembership.Role.PARENT, 'Ngozi')
        self.admin = member('admin-pt@example.com', SchoolMembership.Role.ADMIN)
        teacher = User.objects.create_user(email='ft-pt@example.com', password='x', first_name='Ada', last_name='Eze')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        ClassTeacherAssignment.objects.create(teacher=teacher, class_level=jss2, arm=self.arm, term=self.term)

        self.child = Student.objects.create(
            first_name='Tobi', last_name='Ade', date_of_birth=date(2013, 1, 1), gender='male',
            admission_number='PT-1', admission_date=date(2025, 9, 1),
        )
        Enrollment.objects.create(student=self.child, class_level=jss1, arm=old_arm, session=session, term=self.old_term)
        Enrollment.objects.create(student=self.child, class_level=jss2, arm=self.arm, session=session, term=self.term)
        for n in range(2):
            other = Student.objects.create(
                first_name=f'O{n}', last_name='Obi', date_of_birth=date(2013, 1, 1), gender='female',
                admission_number=f'PT-O{n}', admission_date=date(2025, 9, 1),
            )
            Enrollment.objects.create(student=other, class_level=jss2, arm=self.arm, session=session, term=self.term)
        self.guardian = Guardian.objects.create(user=self.parent, full_name='Ngozi Ade', phone_number='08031234567')
        StudentGuardianLink.objects.create(student=self.child, guardian=self.guardian, is_primary_contact=True)

        comp = AssessmentComponent.objects.create(
            subject=self.maths, class_level=jss2, term=self.term, name='Exam',
            weight_percentage=Decimal('100'), max_score=Decimal('100'),
        )
        Score.objects.create(student=self.child, assessment_component=comp, score=Decimal('72'), entered_by=teacher)
        TermResult.objects.create(student=self.child, subject=self.maths, term=self.term, computed_score=Decimal('72'))
        TermResultSummary.objects.create(
            student=self.child, term=self.term, overall_average=Decimal('72'), class_position=1, is_published=True,
        )

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def as_user(self, user):
        self.api.force_authenticate(user=user)
        return self.api

    # 12a / 12f / 12h ---------------------------------------------------------
    def test_my_students_has_class_terms_and_form_teacher(self):
        [child] = self.as_user(self.parent).get('/api/academics/my-students/').data['results']
        self.assertEqual(child['current_class'], 'JSS2 A')
        self.assertEqual(child['current_term'], str(self.term.pk))
        self.assertEqual(child['form_teacher'], 'Ada Eze')
        self.assertEqual([t['name'] for t in child['enrolled_terms']], ['2nd', '1st'])
        self.assertEqual(child['enrolled_terms'][1]['class_name'], 'JSS1 B')

    # 12b ---------------------------------------------------------------------
    def test_results_show_grade_class_size_and_components(self):
        data = self.as_user(self.parent).get(
            '/api/assessment/results/student/', {'student': str(self.child.pk), 'term': str(self.term.pk)},
        ).data
        self.assertEqual(data['summary']['class_size'], 3)
        self.assertEqual(data['summary']['position_display'], '1st of 3')
        self.assertEqual(data['class_name'], 'JSS2 A')
        [subject] = data['subject_results']
        self.assertEqual(subject['grade'], 'B2')
        self.assertEqual(subject['components'][0]['score'], '72.00')
        self.assertEqual(data['grading_scale'][0]['range'], '75–100')

    def test_school_scale_replaces_the_default(self):
        bands = [
            {'grade': 'A', 'min_score': 70, 'remark': 'Excellent'},
            {'grade': 'B', 'min_score': 60},
            {'grade': 'F', 'min_score': 0, 'remark': 'Fail'},
        ]
        self.assertEqual(self.as_user(self.parent).put('/api/assessment/grading-scale/', {'bands': bands}, format='json').status_code, 403)
        response = self.as_user(self.admin).put('/api/assessment/grading-scale/', {'bands': bands}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['is_default'])
        self.assertEqual([b['range'] for b in response.data['bands']], ['70–100', '60–69', '0–59'])
        data = self.as_user(self.parent).get(
            '/api/assessment/results/student/', {'student': str(self.child.pk), 'term': str(self.term.pk)},
        ).data
        self.assertEqual(data['subject_results'][0]['grade'], 'A')

        response = self.as_user(self.admin).put('/api/assessment/grading-scale/', {'bands': []}, format='json')
        self.assertTrue(response.data['is_default'])
        self.assertEqual(GradeBand.objects.count(), 0)

    def test_scale_must_start_at_zero_and_not_repeat(self):
        bad = [{'grade': 'A', 'min_score': 70}, {'grade': 'B', 'min_score': 40}]
        response = self.as_user(self.admin).put('/api/assessment/grading-scale/', {'bands': bad}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('start at 0', str(response.data))
        dup = [{'grade': 'A', 'min_score': 70}, {'grade': 'a', 'min_score': 0}]
        self.assertEqual(self.as_user(self.admin).put('/api/assessment/grading-scale/', {'bands': dup}, format='json').status_code, 400)

    # 12c ---------------------------------------------------------------------
    def test_report_card_file_name_and_grades(self):
        from assessment.report_cards import render_report_card_html

        html = render_report_card_html(student=self.child, term=self.term)
        self.assertIn('JSS2 A', html)
        self.assertIn('1st of 3', html)
        self.assertIn('Grade: <strong>B2</strong>', html)
        with mock.patch('assessment.views.render_report_card_pdf', return_value=b'%PDF-1.4'):
            response = self.as_user(self.parent).get(
                '/api/assessment/report-cards/', {'student': str(self.child.pk), 'term': str(self.term.pk)},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn('report-card-PT-1-2026-2027-2nd.pdf', response['Content-Disposition'])

    # 12g ---------------------------------------------------------------------
    def test_parent_updates_phone_and_choices(self):
        response = self.as_user(self.parent).get('/api/academics/my-contact/')
        self.assertEqual(response.data, {'phone_number': '08031234567', 'notify_email': True, 'notify_whatsapp': True})
        response = self.as_user(self.parent).patch(
            '/api/academics/my-contact/', {'phone_number': '+234 805 000 1111', 'notify_whatsapp': False}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.guardian.refresh_from_db()
        self.assertEqual(self.guardian.phone_number, '+234 805 000 1111')
        self.assertFalse(self.guardian.notify_whatsapp)
        bad = self.as_user(self.parent).patch('/api/academics/my-contact/', {'phone_number': 'call me'}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.as_user(self.admin).get('/api/academics/my-contact/').status_code, 403)

    def test_turned_off_channel_is_not_queued(self):
        from communications.email_service import EmailNotificationService
        from communications.whatsapp_service import WhatsAppNotificationService

        summary = TermResultSummary.objects.get(student=self.child)
        self.guardian.notify_email = False
        self.guardian.save(update_fields=['notify_email'])
        with mock.patch('communications.tasks.send_notification.delay'):
            self.assertIsNone(EmailNotificationService().send_result_published(summary, self.parent))
            log = WhatsAppNotificationService().send_result_published(summary, self.parent)
        self.assertIsNotNone(log)
        self.assertEqual(
            list(NotificationLog.objects.values_list('channel', flat=True)),
            [NotificationLog.Channel.WHATSAPP],
        )
