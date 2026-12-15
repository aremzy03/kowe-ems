"""Class subject lists, what each class still needs, and the assignments page's bulk tools."""

from datetime import date

from rest_framework import status

from academics.coverage import subject_gaps
from academics.models import Arm, ClassSubjectAssignment, ClassTeacherAssignment, Subject, Term
from finance.tests import FinanceInvoicingTestCase

LEVELS = '/api/academics/class-levels/'
CSA = '/api/academics/class-subject-assignments/'


class AssignmentCoverageTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self.api.force_authenticate(user=self.admin)
        self.maths = Subject.objects.create(code='MTH', name='Mathematics')
        self.english = Subject.objects.create(code='ENG', name='English Language')
        self.arm_b = Arm.objects.create(class_level=self.class_level, name='B')

    def assign(self, subject, arm, teacher=None):
        return ClassSubjectAssignment.objects.create(
            teacher=teacher or self.teacher, subject=subject,
            class_level=arm.class_level, arm=arm, term=self.term,
        )

    def test_set_subjects_gives_classes_the_same_list(self):
        response = self.api.post(LEVELS + 'set-subjects/', {
            'class_levels': [str(self.class_level.pk), str(self.other_class_level.pk)],
            'subjects': [str(self.maths.pk), str(self.english.pk)],
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(set(response.data[0]['subjects']), {self.maths.pk, self.english.pk})
        self.assertEqual(self.other_class_level.subjects.count(), 2)
        self.api.post(LEVELS + 'set-subjects/', {
            'class_levels': [str(self.class_level.pk)], 'subjects': [str(self.maths.pk)],
        }, format='json')
        self.assertEqual(list(self.class_level.subjects.all()), [self.maths])

    def test_gaps_name_each_subject_without_a_teacher(self):
        self.class_level.subjects.set([self.maths, self.english])
        self.assign(self.maths, self.arm)
        keys = [(self.class_level.pk, self.arm.pk), (self.class_level.pk, self.arm_b.pk)]
        self.assertEqual(subject_gaps(self.term, keys), {
            keys[0]: ['English Language'],
            keys[1]: ['English Language', 'Mathematics'],
        })
        self.assign(self.english, self.arm)
        self.assertNotIn(keys[0], subject_gaps(self.term, keys))

    def test_without_a_list_one_subject_teacher_covers_the_class(self):
        keys = [(self.class_level.pk, self.arm.pk)]
        self.assertEqual(subject_gaps(self.term, keys), {keys[0]: []})
        self.assign(self.maths, self.arm)
        self.assertEqual(subject_gaps(self.term, keys), {})

    def test_setup_counts_a_class_missing_one_listed_subject(self):
        self.class_level.subjects.set([self.maths, self.english])
        self.assign(self.maths, self.arm)
        response = self.api.get('/api/academics/setup/')
        staff = next(s for s in response.data['steps'] if s['key'] == 'staff')
        self.assertIn('1 class needs subject teachers', staff['summary'])

    def test_bulk_assigns_one_teacher_in_many_classes(self):
        other = self._make_user('teacher-two', 'teacher')
        self.assign(self.maths, self.arm_b, teacher=other)
        body = {
            'teacher': str(self.teacher.pk), 'subject': str(self.maths.pk), 'term': str(self.term.pk),
            'arms': [str(self.arm.pk), str(self.arm_b.pk)],
        }
        response = self.api.post(CSA + 'bulk/', body, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['created'], ['JSS1 A'])
        self.assertEqual(len(response.data['taken']), 1)
        self.assertIn('JSS1 B already has', response.data['taken'][0])

        again = self.api.post(CSA + 'bulk/', {**body, 'replace': True}, format='json')
        self.assertEqual(again.data['skipped'], ['JSS1 A'])
        self.assertEqual(again.data['replaced'], ['JSS1 B'])
        self.assertEqual(
            ClassSubjectAssignment.objects.get(arm=self.arm_b, subject=self.maths).teacher, self.teacher,
        )

    def test_bulk_refuses_someone_who_is_not_a_teacher(self):
        response = self.api.post(CSA + 'bulk/', {
            'teacher': str(self.bursar.pk), 'subject': str(self.maths.pk), 'term': str(self.term.pk),
            'arms': [str(self.arm.pk)],
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('teacher', response.data)
        self.assertFalse(ClassSubjectAssignment.objects.exists())

    def test_copy_from_another_term_adds_only_what_is_missing(self):
        self.assign(self.maths, self.arm)
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        second = Term.objects.create(
            session=self.session, name=Term.Name.SECOND, start_date=date(2027, 1, 4), end_date=date(2027, 4, 1),
        )
        body = {'from_term': str(self.term.pk), 'to_term': str(second.pk)}
        response = self.api.post(CSA + 'copy/', body, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual((response.data['subject_teachers'], response.data['form_teachers']), (1, 1))
        again = self.api.post(CSA + 'copy/', body, format='json')
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(again.data['already_there'], 2)

    def test_lists_filter_by_term(self):
        self.assign(self.maths, self.arm)
        other = Term.objects.create(
            session=self.session, name=Term.Name.THIRD, start_date=date(2027, 4, 19), end_date=date(2027, 7, 23),
        )
        self.assertEqual(len(self._rows(self.api.get(CSA, {'term': str(other.pk)}).data)), 0)
        self.assertEqual(len(self._rows(self.api.get(CSA, {'term': str(self.term.pk)}).data)), 1)

    def test_classes_in_use_lists_arms_with_students(self):
        # The fixture enrolls its students in JSS1 A; JSS1 B (self.arm_b) has none.
        response = self.api.get(CSA + 'classes-in-use/', {'term': str(self.term.pk)})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['arms'], [str(self.arm.pk)])

    @staticmethod
    def _rows(data):
        return data['results'] if isinstance(data, dict) else data
