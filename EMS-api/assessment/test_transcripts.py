"""Transcripts (item 13): build from published terms, request, issue, verify."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import (
    ActivityLog,
    Arm,
    ClassLevel,
    Enrollment,
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    Subject,
    Term,
)
from assessment.models import IssuedTranscript, TermResult, TermResultSummary, TranscriptRequest
from assessment.transcripts import build_transcript_data, display_code, normalize_code
from communications.models import NotificationLog
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
BASE = '/api/assessment/transcripts'


class TranscriptFixture(TenantTestCase):
    """Tobi Ade with published results over two sessions; a linked parent."""

    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.s1 = Session.objects.create(name='2025/2026', start_date=date(2025, 9, 1), end_date=date(2026, 7, 20))
        self.s2 = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 20))
        self.t1 = Term.objects.create(session=self.s1, name='1st', start_date=date(2025, 9, 8), end_date=date(2025, 12, 12))
        self.t2 = Term.objects.create(session=self.s1, name='2nd', start_date=date(2026, 1, 6), end_date=date(2026, 4, 2))
        self.t3 = Term.objects.create(session=self.s1, name='3rd', start_date=date(2026, 4, 27), end_date=date(2026, 7, 17))
        self.u1 = Term.objects.create(session=self.s2, name='1st', start_date=date(2026, 9, 7), end_date=date(2026, 12, 11), is_active=True)
        jss1, jss2 = ClassLevel.objects.create(name='JSS1'), ClassLevel.objects.create(name='JSS2')
        a1, a2 = Arm.objects.create(class_level=jss1, name='A'), Arm.objects.create(class_level=jss2, name='B')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')
        self.french = Subject.objects.create(name='French', code='FRE')

        def member(email, role):
            user = User.objects.create_user(email=email, password='x', first_name=email.split('@')[0].title())
            SchoolMembership.objects.create(user=user, role=role)
            return user

        self.parent = member('mum-tr@example.com', SchoolMembership.Role.PARENT)
        self.other_parent = member('other-tr@example.com', SchoolMembership.Role.PARENT)
        self.admin = member('admin-tr@example.com', SchoolMembership.Role.ADMIN)
        self.bursar = member('bursar-tr@example.com', SchoolMembership.Role.BURSAR)

        self.child = Student.objects.create(
            first_name='Tobi', last_name='Ade', date_of_birth=date(2013, 1, 1), gender='male',
            admission_number='TR/1', admission_date=date(2025, 9, 8),
        )
        self.classmate = Student.objects.create(
            first_name='Ife', last_name='Obi', date_of_birth=date(2013, 1, 1), gender='female',
            admission_number='TR-2', admission_date=date(2025, 9, 8),
        )
        for term, level, arm, session in (
            (self.t1, jss1, a1, self.s1), (self.t2, jss1, a1, self.s1), (self.t3, jss1, a1, self.s1),
            (self.u1, jss2, a2, self.s2),
        ):
            for student in (self.child, self.classmate):
                Enrollment.objects.create(student=student, class_level=level, arm=arm, session=session, term=term)

        # Year one: Maths 60 / 70 / not assessed; French only in the 2nd term.
        # The 3rd term is not published, so it must not appear at all.
        self._result(self.t1, self.maths, '60', average='60', position=2, published=True)
        self._result(self.t2, self.maths, '70', average='72', position=1, published=True)
        self._result(self.t2, self.french, '74', published=None)
        self._result(self.t3, self.maths, '99', average='99', position=1, published=False)
        self._result(self.u1, self.maths, '50', average='50', position=2, published=True)
        TermResult.objects.create(
            student=self.child, subject=self.french, term=self.u1, computed_score=Decimal('0'), is_assessed=False,
        )

        guardian = Guardian.objects.create(user=self.parent, full_name='Mum Ade')
        StudentGuardianLink.objects.create(student=self.child, guardian=guardian, is_primary_contact=True)
        Guardian.objects.create(user=self.other_parent, full_name='Other')

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def _result(self, term, subject, score, *, average=None, position=None, published=None):
        TermResult.objects.create(student=self.child, subject=subject, term=term, computed_score=Decimal(score))
        if published is not None:
            TermResultSummary.objects.create(
                student=self.child, term=term, overall_average=Decimal(average),
                class_position=position, is_published=published,
            )

    def as_user(self, user):
        self.api.force_authenticate(user=user)
        return self.api

    def anon(self):
        client = APIClient()
        set_tenant_slug(client, self.tenant)
        return client


class TranscriptTests(TranscriptFixture):
    # 13a ----------------------------------------------------------------------

    def test_built_from_published_terms_only(self):
        data = build_transcript_data(self.child)
        self.assertEqual([s['name'] for s in data['sessions']], ['2025/2026', '2026/2027'])
        self.assertEqual(data['sessions_covered'], '2025/2026 – 2026/2027')
        year1, year2 = data['sessions']
        self.assertEqual(year1['class_name'], 'JSS1 A')
        self.assertEqual([t['name'] for t in year1['terms']], ['1st', '2nd'])
        self.assertEqual(year1['terms'][0]['position'], '2nd of 2')
        maths = next(s for s in year1['subjects'] if s['name'] == 'Mathematics')
        # The unpublished 3rd term (99) is left out of the scores and the average.
        self.assertEqual(maths['scores'], ['60.00', '70.00', None])
        self.assertEqual(maths['average'], '65.00')
        self.assertEqual(maths['grade'], 'B3')
        french = next(s for s in year1['subjects'] if s['name'] == 'French')
        self.assertEqual(french['scores'], [None, '74.00', None])
        self.assertEqual(french['average'], '74.00')
        self.assertEqual(year1['average'], '66.00')
        self.assertEqual(year2['class_name'], 'JSS2 B')
        not_assessed = next(s for s in year2['subjects'] if s['name'] == 'French')
        self.assertEqual(not_assessed['average'], None)
        self.assertEqual(not_assessed['grade'], None)

    def test_no_published_results_is_refused(self):
        response = self.as_user(self.admin).post(f'{BASE}/issue/', {'student': str(self.classmate.pk)}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('no published results', response.data['detail'])

    def test_codes(self):
        self.assertEqual(display_code('ABCD2345'), 'KWE-ABCD-2345')
        for raw in ('kwe-abcd-2345', 'ABCD 2345', 'abcd2345', ' KWE ABCD2345 '):
            self.assertEqual(normalize_code(raw), 'ABCD2345')

    # 13b ----------------------------------------------------------------------
    def test_parent_requests_admin_issues_parent_downloads(self):
        response = self.as_user(self.parent).post(
            f'{BASE}/requests/',
            {'student': str(self.child.pk), 'purpose': 'University of Lagos admission'},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        request_id = response.data['id']
        again = self.as_user(self.parent).post(
            f'{BASE}/requests/', {'student': str(self.child.pk), 'purpose': 'Again'}, format='json',
        )
        self.assertEqual(again.status_code, 400)
        self.assertIn('already waiting', again.data['detail'])

        rows = self.as_user(self.admin).get(f'{BASE}/requests/').data['results']
        self.assertEqual(rows[0]['status'], 'pending')
        self.assertEqual(rows[0]['published_terms'], 3)
        self.assertEqual(rows[0]['requested_by'], 'Mum-Tr')
        self.assertIn('owed', rows[0])

        with self.captureOnCommitCallbacks(execute=True):
            issued = self.as_user(self.admin).post(f'{BASE}/requests/{request_id}/issue/')
        self.assertEqual(issued.status_code, 201, issued.data)
        self.assertTrue(issued.data['code'].startswith('KWE-'))
        transcript = IssuedTranscript.objects.get()
        self.assertEqual(transcript.data['sessions_covered'], '2025/2026 – 2026/2027')
        self.assertEqual(TranscriptRequest.objects.get().status, 'issued')
        self.assertTrue(
            NotificationLog.objects.filter(recipient=self.parent, trigger_type='transcript_issued').exists()
        )
        self.assertTrue(ActivityLog.objects.filter(action='transcript_issued').exists())

        mine = self.as_user(self.parent).get(f'{BASE}/requests/').data['results']
        self.assertEqual(mine[0]['issued']['code'], issued.data['code'])
        self.assertNotIn('owed', mine[0])

        pdf = self.as_user(self.parent).get(f'{BASE}/issued/{transcript.pk}/pdf/')
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertIn('transcript-TR-1-KWE-', pdf['Content-Disposition'])
        self.assertEqual(self.as_user(self.other_parent).get(f'{BASE}/issued/{transcript.pk}/pdf/').status_code, 404)

        # Issuing twice is refused.
        self.assertEqual(self.as_user(self.admin).post(f'{BASE}/requests/{request_id}/issue/').status_code, 400)

    def test_issued_copy_is_frozen(self):
        issued = self.as_user(self.admin).post(f'{BASE}/issue/', {'student': str(self.child.pk)}, format='json')
        self.assertEqual(issued.status_code, 201)
        TermResult.objects.filter(student=self.child, term=self.t1).update(computed_score=Decimal('10'))
        transcript = IssuedTranscript.objects.get()
        maths = next(s for s in transcript.data['sessions'][0]['subjects'] if s['name'] == 'Mathematics')
        self.assertEqual(maths['scores'][0], '60.00')

    def test_decline_with_reason(self):
        row = TranscriptRequest.objects.create(student=self.child, requested_by=self.parent, purpose='Visa')
        self.assertEqual(
            self.as_user(self.admin).post(f'{BASE}/requests/{row.pk}/decline/', {}, format='json').status_code, 400,
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.as_user(self.admin).post(
                f'{BASE}/requests/{row.pk}/decline/', {'reason': 'Please collect in person.'}, format='json',
            )
        self.assertEqual(response.status_code, 200)
        mine = self.as_user(self.parent).get(f'{BASE}/requests/').data['results']
        self.assertEqual(mine[0]['status'], 'declined')
        self.assertEqual(mine[0]['decline_reason'], 'Please collect in person.')
        self.assertTrue(NotificationLog.objects.filter(trigger_type='transcript_declined').exists())

    def test_who_may_do_what(self):
        body = {'student': str(self.child.pk), 'purpose': 'x'}
        self.assertEqual(self.as_user(self.other_parent).post(f'{BASE}/requests/', body, format='json').status_code, 403)
        self.assertEqual(self.as_user(self.admin).post(f'{BASE}/requests/', body, format='json').status_code, 403)
        self.assertEqual(self.as_user(self.bursar).get(f'{BASE}/requests/').status_code, 403)
        self.assertEqual(self.as_user(self.bursar).get(f'{BASE}/issued/').status_code, 403)
        self.assertEqual(self.as_user(self.parent).post(f'{BASE}/issue/', {'student': str(self.child.pk)}).status_code, 403)
        self.assertEqual(self.as_user(self.parent).get(f'{BASE}/preview/{self.child.pk}/').status_code, 403)

    def test_admin_preview(self):
        response = self.as_user(self.admin).get(f'{BASE}/preview/{self.child.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('transcript-TR-1-preview.pdf', response['Content-Disposition'])
        self.assertEqual(IssuedTranscript.objects.count(), 0)

    # 13c ----------------------------------------------------------------------
    def test_verify_valid_then_revoked_never_scores(self):
        issued = self.as_user(self.admin).post(f'{BASE}/issue/', {'student': str(self.child.pk)}, format='json').data
        response = self.anon().get(f'{BASE}/verify/{issued["code"].lower()}/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['valid'])
        self.assertEqual(response.data['student_name'], 'Tobi Ade')
        self.assertEqual(response.data['sessions_covered'], '2025/2026 – 2026/2027')
        self.assertNotIn('sessions', response.data)
        self.assertNotIn('60.00', str(response.data))

        self.assertEqual(
            self.as_user(self.admin).post(f'{BASE}/issued/{issued["id"]}/revoke/', {}, format='json').status_code, 400,
        )
        revoked = self.as_user(self.admin).post(
            f'{BASE}/issued/{issued["id"]}/revoke/', {'reason': 'Issued with a typo'}, format='json',
        )
        self.assertEqual(revoked.status_code, 200)
        response = self.anon().get(f'{BASE}/verify/{issued["code"]}/')
        self.assertFalse(response.data['valid'])
        self.assertEqual(response.data['status'], 'revoked')
        self.assertNotIn('typo', str(response.data))
        self.assertTrue(ActivityLog.objects.filter(action='transcript_revoked').exists())

    def test_verify_unknown_code_says_nothing(self):
        for code in ('KWE-ZZZZ-ZZZZ', 'nonsense', '%27%20OR%201'):
            response = self.anon().get(f'{BASE}/verify/{code}/')
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data['status'], 'not_found')
            self.assertEqual(set(response.data), {'valid', 'status', 'detail'})
