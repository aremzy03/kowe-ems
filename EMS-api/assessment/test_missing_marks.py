"""Subjects with no marks stay out of the average; publishing warns first."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Arm, ClassLevel, Enrollment, Session, Student, Subject, Term
from assessment.models import AssessmentComponent, Score, TermResult, TermResultSummary
from assessment.report_cards import build_report_card_context
from assessment.services import recompute_class_term_summaries
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()


class MissingMarksTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.term = Term.objects.create(session=session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15), is_active=True)
        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(class_level=self.jss1, name='A')
        maths = Subject.objects.create(name='Mathematics', code='MTH')
        english = Subject.objects.create(name='English', code='ENG')

        def component(subject, name, weight):
            return AssessmentComponent.objects.create(
                subject=subject, class_level=self.jss1, term=self.term, name=name,
                weight_percentage=Decimal(weight), max_score=Decimal('100'),
            )

        self.ca = component(maths, 'CA', '40')
        self.exam = component(maths, 'Exam', '60')
        self.english_exam = component(english, 'Exam', '100')

        self.admin = User.objects.create_user(email='admin-mm@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)

        def student(first, adm):
            s = Student.objects.create(
                first_name=first, last_name='Obi', date_of_birth=date(2014, 1, 1), gender='female',
                admission_number=adm, admission_date=date(2026, 9, 1),
            )
            Enrollment.objects.create(student=s, class_level=self.jss1, arm=self.arm, session=session, term=self.term)
            return s

        self.ada = student('Ada', 'MM-1')
        self.bola = student('Bola', 'MM-2')
        # Ada: full Maths (80), no English at all. Bola: Maths CA only.
        for comp, value in ((self.ca, '80'), (self.exam, '80')):
            Score.objects.create(student=self.ada, assessment_component=comp, score=Decimal(value), entered_by=self.admin)
        Score.objects.create(student=self.bola, assessment_component=self.ca, score=Decimal('50'), entered_by=self.admin)

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)
        self.body = {'class_level': str(self.jss1.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk)}

    def test_unmarked_subject_is_left_out_of_the_average(self):
        recompute_class_term_summaries(class_level=self.jss1, arm=self.arm, term=self.term)
        english = TermResult.objects.get(student=self.ada, subject__code='ENG')
        self.assertFalse(english.is_assessed)
        self.assertTrue(TermResult.objects.get(student=self.ada, subject__code='MTH').is_assessed)
        # Ada: Maths 80 only (was (80 + 0) / 2 = 40).
        self.assertEqual(TermResultSummary.objects.get(student=self.ada).overall_average, Decimal('80.00'))
        # Partly marked Maths still counts (missing CA/Exam score is 0): 50 × 40% = 20.
        self.assertEqual(TermResultSummary.objects.get(student=self.bola).overall_average, Decimal('20.00'))

        ctx = build_report_card_context(student=self.ada, term=self.term)
        english_row = next(s for s in ctx['subjects'] if s['subject_code'] == 'ENG')
        self.assertFalse(english_row['is_assessed'])

        results = self.api.get('/api/assessment/results/student/', {'student': str(self.ada.pk), 'term': str(self.term.pk)})
        flags = {r['subject_code']: r['is_assessed'] for r in results.data['subject_results']}
        self.assertEqual(flags, {'ENG': False, 'MTH': True})

    def test_class_status_lists_missing_marks(self):
        response = self.api.get('/api/assessment/results/class/', self.body)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        missing = response.data['missing_marks']
        # English: 2 missing (nobody marked); Maths: Bola's Exam.
        self.assertEqual(missing['missing_scores'], 3)
        self.assertEqual(missing['students_affected'], 2)
        by_name = {s['subject_name']: s for s in missing['subjects']}
        self.assertTrue(by_name['English']['unmarked'])
        self.assertFalse(by_name['Mathematics']['unmarked'])
        self.assertIn('English has no marks yet', missing['message'])
        rows = {r['student']: r['missing_marks'] for r in response.data['rows']}
        self.assertEqual(rows[str(self.ada.pk)], 1)
        self.assertEqual(rows[str(self.bola.pk)], 2)

    def test_publish_needs_confirmation_when_marks_are_missing(self):
        recompute_class_term_summaries(class_level=self.jss1, arm=self.arm, term=self.term)
        refused = self.api.post('/api/assessment/results/publish/', self.body, format='json')
        self.assertEqual(refused.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(refused.data['code'], 'missing_marks')
        self.assertEqual(refused.data['missing_marks']['missing_scores'], 3)
        self.assertIn('English has no marks yet', refused.data['detail'])
        self.assertFalse(TermResultSummary.objects.filter(is_published=True).exists())

        ok = self.api.post(
            '/api/assessment/results/publish/', {**self.body, 'allow_missing_marks': True}, format='json',
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.data)
        self.assertEqual(TermResultSummary.objects.filter(is_published=True).count(), 2)

    def test_complete_class_publishes_without_confirmation(self):
        Score.objects.create(student=self.bola, assessment_component=self.exam, score=Decimal('70'), entered_by=self.admin)
        for s in (self.ada, self.bola):
            Score.objects.create(student=s, assessment_component=self.english_exam, score=Decimal('60'), entered_by=self.admin)
        recompute_class_term_summaries(class_level=self.jss1, arm=self.arm, term=self.term)
        ok = self.api.post('/api/assessment/results/publish/', self.body, format='json')
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.data)
