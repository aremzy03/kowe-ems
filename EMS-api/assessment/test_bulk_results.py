"""Saving a class's marks and recomputing its results: same rules at any size, few queries."""

import uuid
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import Arm, ClassLevel, ClassSubjectAssignment, Enrollment, Session, Student, Subject, Term
from assessment.models import AssessmentComponent, AuditLog, Score, TermResult, TermResultSummary
from assessment.services import recompute_class_term_summaries
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
SAVE = '/api/assessment/scores/bulk-upsert/'
RECOMPUTE = '/api/assessment/results/recompute/'


class BulkResultsTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.term = Term.objects.create(session=self.session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15), is_active=True)
        self.level = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(class_level=self.level, name='A')
        self.arm_b = Arm.objects.create(class_level=self.level, name='B')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')
        self.english = Subject.objects.create(name='English', code='ENG')
        self.ca = self._component(self.maths, 'CA', '40', '20')
        self.exam = self._component(self.maths, 'Exam', '60', '70')
        self.essay = self._component(self.english, 'Essay', '100', '30')
        self.admin = self._user('admin', SchoolMembership.Role.ADMIN)
        self.teacher = self._user('teacher', SchoolMembership.Role.TEACHER)
        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=self.maths, class_level=self.level, arm=self.arm, term=self.term,
        )
        self.ada, self.bola, self.chi, self.dayo = (self._student(n) for n in ('Ada', 'Bola', 'Chi', 'Dayo'))
        self.body = {'class_level': str(self.level.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk)}

    def _component(self, subject, name, weight, max_score):
        return AssessmentComponent.objects.create(
            subject=subject, class_level=self.level, term=self.term, name=name,
            weight_percentage=Decimal(weight), max_score=Decimal(max_score),
        )

    def _user(self, name, role):
        user = User.objects.create_user(email=f'{name}-bulk@example.com', password='x')
        SchoolMembership.objects.create(user=user, role=role)
        return user

    def _student(self, first, arm=None):
        student = Student.objects.create(
            first_name=first, last_name='Obi', date_of_birth=date(2014, 1, 1), gender='female',
            admission_number=f'BR-{first}', admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(
            student=student, class_level=self.level, arm=arm or self.arm, session=self.session, term=self.term,
        )
        return student

    def _post(self, url, body, user=None):
        api = APIClient()
        set_tenant_slug(api, self.tenant)
        api.force_authenticate(user=user or self.admin)
        return api.post(url, body, format='json')

    def _save(self, *entries, user=None):
        return self._post(SAVE, {'entries': [
            {'student_id': str(getattr(s, 'pk', s)), 'assessment_component_id': str(getattr(c, 'pk', c)), 'score': v}
            for s, c, v in entries
        ]}, user)

    # -- saving marks

    def test_create_change_and_repeat(self):
        first = self._save((self.ada, self.ca, '15'), (self.bola, self.ca, '10.5'))
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual([(r['success'], r['created'], r['changed']) for r in first.data['results']], [(True, True, True)] * 2)
        before = Score.objects.get(student=self.ada)

        second = self._save((self.ada, self.ca, '16'), (self.bola, self.ca, '10.50'), user=self.teacher)
        self.assertEqual([(r['created'], r['changed']) for r in second.data['results']], [(False, True), (False, False)])
        ada, bola = Score.objects.get(student=self.ada), Score.objects.get(student=self.bola)
        self.assertEqual((ada.pk, ada.score, ada.entered_by), (before.pk, Decimal('16'), self.teacher))
        self.assertGreater(ada.updated_at, before.updated_at)
        self.assertEqual(second.data['results'][0]['id'], str(ada.pk))
        self.assertEqual(second.data['results'][0]['updated_at'], ada.updated_at.isoformat())
        self.assertEqual((bola.entered_by, second.data['results'][1]['updated_at']), (self.admin, bola.updated_at.isoformat()))

        # One audit row per real change, none for the repeat.
        log = AuditLog.objects.order_by('timestamp').values_list('student', 'old_value', 'new_value', 'changed_by')
        self.assertCountEqual(list(log), [
            (self.ada.pk, None, Decimal('15'), self.admin.pk),
            (self.bola.pk, None, Decimal('10.5'), self.admin.pk),
            (self.ada.pk, Decimal('15'), Decimal('16'), self.teacher.pk),
        ])

    def test_bad_rows_fail_alone_with_their_own_message(self):
        other_class = self._student('Other', arm=self.arm_b)
        not_enrolled = Student.objects.create(
            first_name='No', last_name='Class', date_of_birth=date(2014, 1, 1), gender='male',
            admission_number='BR-none', admission_date=date(2026, 9, 1),
        )
        missing = uuid.uuid4()
        response = self._save(
            (self.ada, self.ca, '15'), (missing, self.ca, '1'), (self.ada, missing, '1'), (not_enrolled, self.ca, '1'),
            (self.bola, self.ca, '20.5'), (self.bola, self.exam, '-1'), (self.bola, self.essay, '9'), (other_class, self.ca, '9'),
            user=self.teacher,
        )
        self.assertEqual((response.status_code, response.data['succeeded'], response.data['failed']), (207, 1, 7))
        not_assigned = [
            'You are not assigned to teach this class/subject/term. Ask a school admin to create a ClassSubjectAssignment.',
        ]
        self.assertEqual([r.get('errors') for r in response.json()['results']], [
            None,
            {'student_id': 'Student not found.'},
            {'assessment_component_id': 'Assessment component not found.'},
            {'student_id': ["Student has no active enrollment for this component's class level and term."]},
            {'score': ['Score 20.50 exceeds max score 20.00 for CA.']},
            {'score': ['Score cannot be negative.']},
            not_assigned,
            not_assigned,
        ])
        self.assertEqual((Score.objects.count(), AuditLog.objects.count()), (1, 1))

    def test_published_students_are_frozen(self):
        TermResultSummary.objects.create(student=self.ada, term=self.term, overall_average=50, is_published=True)
        response = self._save((self.ada, self.ca, '15'), (self.bola, self.ca, '15'))
        self.assertEqual(response.status_code, 207)
        self.assertIn('are published', response.data['results'][0]['errors'][0])
        self.assertEqual(list(Score.objects.values_list('student', flat=True)), [self.bola.pk])

    def test_the_same_cell_twice_keeps_the_last_value(self):
        response = self._save((self.ada, self.ca, '5'), (self.ada, self.ca, '7'), (self.ada, self.ca, '7'))
        self.assertEqual([(r['created'], r['changed']) for r in response.data['results']], [(True, True), (False, True), (False, False)])
        self.assertEqual(len({r['id'] for r in response.data['results']}), 1)
        self.assertEqual(Score.objects.get().score, Decimal('7'))
        self.assertEqual(
            list(AuditLog.objects.order_by('timestamp').values_list('old_value', 'new_value')),
            [(None, Decimal('5')), (Decimal('5'), Decimal('7'))],
        )

    def test_a_score_added_by_someone_else_meanwhile_is_updated(self):
        real, calls = Score.objects.bulk_create, []

        def race(objs, *args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise IntegrityError('uniq_score_student_component')
            return real(objs, *args, **kwargs)

        with mock.patch.object(Score.objects, 'bulk_create', side_effect=race):
            response = self._save((self.ada, self.ca, '5'))
        self.assertEqual((response.status_code, len(calls)), (200, 2))
        self.assertEqual((Score.objects.get().score, AuditLog.objects.count()), (Decimal('5'), 1))

    def test_saving_marks_takes_the_same_queries_for_one_student_or_many(self):
        students = [self.ada, self.bola, self.chi, self.dayo, *(self._student(f'Extra{i}') for i in range(12))]

        def queries(rows, value):
            with CaptureQueriesContext(connection, ) as captured:
                self.assertEqual(self._save(*((s, self.ca, value) for s in rows), user=self.teacher).status_code, 200)
            return len(captured)

        self._save((self.ada, self.exam, '1'))  # warm caches
        self.assertEqual(queries(students[:1], '3'), queries(students[1:], '3'))  # create
        self.assertEqual(queries(students[:1], '4'), queries(students[1:], '4'))  # change

    # -- recomputing

    def _scores(self, *rows):
        for student, component, value in rows:
            Score.objects.create(student=student, assessment_component=component, score=Decimal(value), entered_by=self.admin)

    def test_totals_averages_and_shared_ranks(self):
        self._scores(
            (self.ada, self.ca, '13'), (self.ada, self.exam, '47'), (self.ada, self.essay, '17'),
            (self.bola, self.ca, '20'), (self.bola, self.exam, '70'),
            (self.chi, self.essay, '30'),
        )
        response = self._post(RECOMPUTE, self.body)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([response.data[k] for k in ('students', 'subjects', 'term_results_upserted')], [4, 2, 8])
        # Ada: Maths 26 + 40.2857 = 66.29, English 56.67. Bola and Chi share first; Dayo has no marks.
        self.assertEqual(
            [(s['student_name'], s['overall_average'], s['class_position'], s['term_name']) for s in response.data['summaries']],
            [('Obi, Bola', '100.00', 1, '1st'), ('Obi, Chi', '100.00', 1, '1st'), ('Obi, Ada', '61.48', 3, '1st'), ('Obi, Dayo', '0.00', 4, '1st')],
        )
        totals = {(r.student_id, r.subject_id): (r.computed_score, r.is_assessed) for r in TermResult.objects.all()}
        self.assertEqual(totals[self.ada.pk, self.maths.pk], (Decimal('66.29'), True))
        self.assertEqual(totals[self.ada.pk, self.english.pk], (Decimal('56.67'), True))
        self.assertEqual(totals[self.bola.pk, self.english.pk], (Decimal('0.00'), False))
        self.assertEqual(len(totals), 8)

    def test_recompute_again_updates_rows_and_keeps_remarks_and_publication(self):
        self._scores((self.ada, self.ca, '10'))
        recompute_class_term_summaries(class_level=self.level, arm=self.arm, term=self.term)
        TermResultSummary.objects.filter(student=self.ada).update(teacher_remark='Good', admin_remark='Well done', is_published=True)
        result_ids = set(TermResult.objects.values_list('pk', flat=True))
        before = TermResultSummary.objects.get(student=self.ada)

        Score.objects.filter(student=self.ada).update(score=Decimal('20'))
        result = recompute_class_term_summaries(class_level=self.level, arm=self.arm, term=self.term)
        after = TermResultSummary.objects.get(student=self.ada)
        self.assertEqual((after.pk, after.overall_average), (before.pk, Decimal('40.00')))
        self.assertEqual((after.teacher_remark, after.admin_remark, after.is_published), ('Good', 'Well done', True))
        self.assertGreater(after.computed_at, before.computed_at)
        self.assertEqual(set(TermResult.objects.values_list('pk', flat=True)), result_ids)
        returned = next(s for s in result['summaries'] if s.student_id == self.ada.pk)
        self.assertEqual((returned.pk, returned.teacher_remark, returned.is_published), (after.pk, 'Good', True))

    def test_recompute_of_an_empty_class(self):
        response = self._post(RECOMPUTE, {**self.body, 'arm': str(self.arm_b.pk)})
        self.assertEqual((response.status_code, response.data['students'], response.data['summaries']), (200, 0, []))

    def test_recompute_takes_the_same_queries_for_any_class_size(self):
        self._post(RECOMPUTE, self.body)
        with CaptureQueriesContext(connection) as small:
            self._post(RECOMPUTE, self.body)
        for i in range(12):
            self._scores((self._student(f'Extra{i}'), self.ca, '9'))
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(self._post(RECOMPUTE, self.body).data['students'], 16)
        self.assertEqual(len(small), len(large))
