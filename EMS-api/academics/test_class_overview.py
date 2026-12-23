"""The class page: arms, form teachers, subjects, attendance and results in one place."""

from datetime import date
from decimal import Decimal

from rest_framework import status

from academics.models import (
    Arm,
    CalendarEvent,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Student,
    Subject,
)
from assessment.models import TermResult, TermResultSummary
from attendance.models import DailyAttendance
from finance.tests import FinanceInvoicingTestCase

LEVELS = '/api/academics/class-levels/'


class ClassOverviewTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.api.force_authenticate(user=self.admin)
        self.maths = Subject.objects.create(code='MTH', name='Mathematics')
        self.english = Subject.objects.create(code='ENG', name='English Language')
        self.class_level.subjects.set([self.maths, self.english])
        self.arm_b = Arm.objects.create(class_level=self.class_level, name='B')
        self.in_b = self.enrol('B-001', self.arm_b)

    def enrol(self, number, arm, state=Enrollment.Status.ACTIVE):
        student = Student.objects.create(
            first_name='Bola', last_name=f'Zed {number}', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=number, admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(
            student=student, class_level=arm.class_level, arm=arm,
            session=self.session, term=self.term, status=state,
        )
        return student

    def mark(self, student, arm, day, state):
        DailyAttendance.objects.create(
            student=student, class_level=arm.class_level, arm=arm, term=self.term,
            date=day, status=state, marked_by=self.teacher,
        )

    def result(self, student, scores, average, published=False):
        for subject, score in scores.items():
            TermResult.objects.create(
                student=student, subject=subject, term=self.term,
                computed_score=Decimal(score or 0), is_assessed=score is not None,
            )
        TermResultSummary.objects.create(
            student=student, term=self.term, overall_average=Decimal(average),
            class_position=1, is_published=published,
        )

    def overview(self, **params):
        response = self.api.get(f'{LEVELS}{self.class_level.pk}/overview/', params)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data

    def test_arms_carry_their_own_teacher_attendance_and_average(self):
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        day = date(2026, 9, 10)
        self.mark(self.students[0], self.arm, day, 'present')
        self.mark(self.students[1], self.arm, day, 'late')
        self.mark(self.students[2], self.arm, day, 'absent')
        self.mark(self.in_b, self.arm_b, day, 'present')
        self.result(self.students[0], {self.maths: '80'}, '80', published=True)
        self.result(self.in_b, {self.maths: '40'}, '40')

        data = self.overview()
        a, b = data['arms']
        self.assertEqual((a['name'], a['students'], a['form_teacher']['id']), ('A', 3, str(self.teacher.pk)))
        self.assertEqual((a['attendance_rate'], a['days_marked']), ('66.67', 1))
        self.assertEqual((a['average'], a['results_status']), ('80.00', 'part_published'))
        self.assertIsNone(b['form_teacher'])
        self.assertEqual((b['attendance_rate'], b['average'], b['results_status']), ('100.00', '40.00', 'computed'))
        # Weighted by students, not a mean of the arms' rates.
        self.assertEqual(data['totals']['students'], 4)
        self.assertEqual(data['totals']['attendance_rate'], '75.00')
        self.assertEqual(data['totals']['average'], '60.00')

    def test_arm_filter_narrows_everything_but_the_choices(self):
        self.result(self.students[0], {self.maths: '80'}, '80')
        self.result(self.in_b, {self.maths: '40'}, '40')
        data = self.overview(arm=str(self.arm_b.pk))
        self.assertEqual([arm['name'] for arm in data['arms']], ['B'])
        self.assertEqual([arm['name'] for arm in data['arm_choices']], ['A', 'B'])
        self.assertEqual(data['totals']['average'], '40.00')
        maths = next(s for s in data['subjects'] if s['code'] == 'MTH')
        self.assertEqual((maths['average'], maths['assessed_count']), ('40.00', 1))

    def test_subject_scores_and_missing_teachers(self):
        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=self.maths, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        Arm.objects.create(class_level=self.class_level, name='C')  # nobody in it yet
        self.result(self.students[0], {self.maths: '80', self.english: None}, '80')
        self.result(self.students[1], {self.maths: '50.5'}, '50.5')
        data = self.overview()
        english, maths = data['subjects']
        self.assertEqual((maths['average'], maths['lowest'], maths['highest']), ('65.25', '50.50', '80.00'))
        self.assertIsNone(english['average'])
        self.assertEqual([t['missing'] for t in maths['teachers']], [False, True, False])
        self.assertEqual([t['missing'] for t in english['teachers']], [True, True, False])
        self.assertEqual(data['totals']['subjects_without_teacher'], 2)

    def test_a_student_with_no_marks_does_not_drag_the_average_down(self):
        self.result(self.students[0], {self.maths: '70'}, '70')
        self.result(self.students[1], {self.maths: None}, '0')
        data = self.overview()
        self.assertEqual(data['totals']['average'], '70.00')
        self.assertEqual(data['arms'][0]['computed_count'], 2)

    def test_nothing_computed_or_marked_is_empty_not_zero(self):
        data = self.overview()
        self.assertIsNone(data['totals']['average'])
        self.assertIsNone(data['totals']['attendance_rate'])
        self.assertEqual(data['arms'][0]['results_status'], 'not_computed')

    def test_marks_on_a_closed_day_do_not_count(self):
        self.mark(self.students[0], self.arm, date(2026, 9, 10), 'present')
        self.mark(self.students[0], self.arm, date(2026, 10, 1), 'absent')
        CalendarEvent.objects.create(
            title='Independence Day', kind=CalendarEvent.CLOSED_KINDS[0],
            start_date=date(2026, 10, 1), end_date=date(2026, 10, 1),
        )
        a = self.overview()['arms'][0]
        self.assertEqual((a['attendance_rate'], a['days_marked']), ('100.00', 1))

    def test_withdrawn_students_leave_and_graduated_ones_stay(self):
        self.enrol('W-1', self.arm_b, Enrollment.Status.WITHDRAWN)
        self.enrol('G-1', self.arm_b, Enrollment.Status.GRADUATED)
        self.assertEqual(self.overview()['arms'][1]['students'], 2)

    def test_list_has_a_row_per_class(self):
        response = self.api.get(f'{LEVELS}overview/', {'term': str(self.term.pk)})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        first, second = response.data['classes']
        self.assertEqual((first['name'], first['students'], len(first['arms'])), ('JSS1', 4, 2))
        self.assertEqual(first['arms_without_form_teacher'], ['A', 'B'])
        self.assertEqual(first['subjects_without_teacher'], 2)
        self.assertEqual((second['name'], second['students'], second['average']), ('JSS2', 0, None))

    def test_students_are_paged_and_searchable(self):
        self.mark(self.in_b, self.arm_b, date(2026, 9, 10), 'absent')
        self.result(self.in_b, {self.maths: '40'}, '40')
        url = f'{LEVELS}{self.class_level.pk}/students/'
        page = self.api.get(url, {'page_size': 2})
        self.assertEqual((page.data['count'], len(page.data['results'])), (4, 2))
        self.assertIsNone(page.data['results'][0]['attendance_rate'])
        found = self.api.get(url, {'search': 'B-001'}).data['results']
        self.assertEqual(len(found), 1)
        self.assertEqual(
            (found[0]['arm_name'], found[0]['attendance_rate'], found[0]['average'], found[0]['position']),
            ('B', '0.00', '40.00', 1),
        )
        self.assertEqual(self.api.get(url, {'arm': str(self.arm.pk)}).data['count'], 3)

    def test_bad_scope_is_refused(self):
        other_arm = Arm.objects.create(class_level=self.other_class_level, name='A')
        url = f'{LEVELS}{self.class_level.pk}/overview/'
        self.assertEqual(self.api.get(url, {'term': 'nope'}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.api.get(url, {'arm': str(other_arm.pk)}).status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_admins(self):
        for user in (self.teacher, self.bursar, self.parent):
            self.api.force_authenticate(user=user)
            for path in ('overview/', f'{self.class_level.pk}/overview/', f'{self.class_level.pk}/students/'):
                self.assertEqual(self.api.get(LEVELS + path).status_code, status.HTTP_403_FORBIDDEN, path)

    def test_list_queries_do_not_grow_with_classes(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from academics.class_overview import build_class_list
        from academics.models import ClassLevel

        with CaptureQueriesContext(connection) as before:
            build_class_list(self.term)
        for i in range(5):
            arm = Arm.objects.create(class_level=ClassLevel.objects.create(name=f'X{i}'), name='A')
            self.enrol(f'X-{i}', arm)
        with CaptureQueriesContext(connection) as after:
            build_class_list(self.term)
        self.assertEqual(len(after), len(before))
