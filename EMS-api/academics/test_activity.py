"""Admin activity log: one feed over grade, payment, staff and school changes."""

from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

URL = '/api/audit/activity/'


class ActivityFeedTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def _feed(self, user=None, **params):
        self.api.force_authenticate(user=user or self.admin)
        response = self.api.get(URL, params)
        return response

    def _grade_change(self):
        from academics.models import Subject
        from assessment.models import AssessmentComponent, Score

        comp = AssessmentComponent.objects.create(
            subject=Subject.objects.create(name='Maths', code='MTH'),
            class_level=self.class_level, term=self.term, name='CA',
            weight_percentage='40', max_score='20',
        )
        score = Score.objects.create(
            student=self.students[0], assessment_component=comp, score='10',
            entered_by=self.teacher,
        )
        score.score = '14'
        score.save()

    def _reversal(self):
        from finance.models import Payment

        self._make_fees()
        self._generate(self.bursar)
        from finance.models import Invoice

        inv = Invoice.objects.get(student=self.students[0], term=self.term)
        self.api.force_authenticate(user=self.bursar)
        self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(inv.pk), 'amount': '5000.00', 'method': 'cash', 'reference': 'R-1'},
            format='json',
        )
        payment = Payment.objects.get(invoice=inv)
        self.api.force_authenticate(user=self.admin)
        reversed_ = self.api.post(
            f'/api/finance/payments/{payment.pk}/reverse/', {'reason': 'Wrong student'}, format='json',
        )
        self.assertEqual(reversed_.status_code, status.HTTP_200_OK, reversed_.data)
        return inv

    def _role_change(self):
        from memberships.models import SchoolMembership

        membership = SchoolMembership.objects.get(user=self.teacher)
        self.api.force_authenticate(user=self.admin)
        patched = self.api.patch(
            f'/api/memberships/members/{membership.pk}/', {'role': 'bursar'}, format='json',
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK, patched.data)

    def test_grade_reversal_and_role_change_in_one_feed(self):
        self._grade_change()
        inv = self._reversal()
        self._role_change()

        response = self._feed()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        rows = response.data['results']
        by_action = {r['action']: r for r in rows}

        grade = by_action['score_changed']
        self.assertEqual((grade['before'], grade['after']), ('10.00', '14.00'))
        self.assertEqual(grade['actor']['email'], self.teacher.email)
        self.assertIn('Maths CA for', grade['summary'])
        self.assertEqual(grade['link']['href'], f'/admin/students/{self.students[0].pk}')
        self.assertNotIn('score_entered', by_action)  # first entries hidden by default

        reversal = by_action['payment_reversed']
        self.assertEqual(reversal['actor']['email'], self.admin.email)
        self.assertIn('Wrong student', reversal['summary'])
        self.assertEqual(reversal['link']['href'], f'/admin/finance/invoices/{inv.pk}')

        role = by_action['role_changed']
        self.assertEqual((role['before'], role['after']), ('Teacher', 'Bursar'))
        self.assertEqual(role['summary'], self.teacher.email)

        stamps = [r['at'] for r in rows]
        self.assertEqual(stamps, sorted(stamps, reverse=True))

    def test_filters(self):
        self._grade_change()
        self._role_change()
        self.assertEqual(
            {r['area'] for r in self._feed(area='staff').data['results']}, {'staff'},
        )
        by_teacher = self._feed(actor=str(self.teacher.pk)).data['results']
        self.assertEqual({r['action'] for r in by_teacher}, {'score_changed'})
        with_first = self._feed(area='grades', include_first='true').data['results']
        self.assertEqual([r['action'] for r in with_first], ['score_changed', 'score_entered'])

        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(self._feed(**{'from': tomorrow}).data['results'], [])
        today = timezone.localdate().isoformat()
        self.assertTrue(self._feed(to=today).data['results'])

        self.assertEqual(self._feed(area='nope').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._feed(actor='x').status_code, status.HTTP_400_BAD_REQUEST)

    def test_paging_with_cursor(self):
        from memberships.models import MembershipAuditLog

        for i in range(5):
            MembershipAuditLog.objects.create(
                action='invite_sent', actor=self.admin, target_email=f'p{i}@example.com',
            )
        with mock.patch('academics.activity.PAGE_SIZE', 2):
            first = self._feed(area='staff').data
            self.assertEqual(len(first['results']), 2)
            self.assertIsNotNone(first['next'])
            second = self._feed(area='staff', before=first['next']).data
            seen = {r['id'] for r in first['results']} | {r['id'] for r in second['results']}
            self.assertEqual(len(seen), 4)

    def test_admin_only(self):
        for user in (self.bursar, self.teacher, self.parent):
            self.assertEqual(self._feed(user=user).status_code, status.HTTP_403_FORBIDDEN)

    def test_import_and_unpublish_are_logged(self):
        from academics.models import ActivityLog
        from assessment.models import TermResultSummary

        csv_body = (
            'first_name,last_name,admission_number,date_of_birth,gender,admission_date,'
            'guardian_name,guardian_phone,guardian_relationship,class,arm\n'
            'Ada,Obi,ADM-IMP-1,14/03/2014,female,2026-09-01,Ngozi Obi,08031234567,mother,JSS1,A\n'
        )
        self.api.force_authenticate(user=self.admin)
        imported = self.api.post(
            '/api/academics/students/import/',
            {
                'file': SimpleUploadedFile('kids.csv', csv_body.encode(), content_type='text/csv'),
                'term': str(self.term.pk),
                'dry_run': 'false',
            },
            format='multipart',
        )
        self.assertEqual(imported.status_code, status.HTTP_200_OK, imported.data)

        TermResultSummary.objects.create(
            student=self.students[0], term=self.term, overall_average='60.00', is_published=True,
        )
        unpublished = self.api.post(
            '/api/assessment/results/unpublish/',
            {'class_level': str(self.class_level.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk)},
            format='json',
        )
        self.assertEqual(unpublished.status_code, status.HTTP_200_OK, unpublished.data)

        self.assertEqual(
            set(ActivityLog.objects.values_list('action', flat=True)),
            {'students_imported', 'results_unpublished'},
        )
        rows = {r['action']: r for r in self._feed(area='school').data['results']}
        self.assertEqual(rows['students_imported']['summary'], '1 student from kids.csv')
        self.assertEqual(rows['results_unpublished']['after'], 'Hidden')
        self.assertIn('JSS1 A', rows['results_unpublished']['summary'])
