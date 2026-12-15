"""School setup checklist: each step's state comes from real data; skip and finish are stored."""

from datetime import date

from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

URL = '/api/academics/setup/'


class SchoolSetupTests(FinanceInvoicingTestCase):
    def _setup(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.get(URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK, getattr(response, 'data', None))
        return response.data

    def _steps(self):
        return {s['key']: s for s in self._setup()['steps']}

    def _post(self, path, data=None):
        self.api.force_authenticate(user=self.admin)
        return self.api.post(URL + path, data or {}, format='json')

    def _assign_teachers(self):
        from academics.models import ClassSubjectAssignment, ClassTeacherAssignment, Subject

        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=Subject.objects.create(name='Maths', code='MTH'),
            class_level=self.class_level, arm=self.arm, term=self.term,
        )
        # And every subject on the class's list, so it counts as fully covered.
        for subject in self.class_level.subjects.all():
            ClassSubjectAssignment.objects.get_or_create(
                subject=subject, class_level=self.class_level, arm=self.arm, term=self.term,
                defaults={'teacher': self.teacher},
            )

    def _payment_account(self, active):
        from finance.models import SchoolPaymentAccount

        return SchoolPaymentAccount.objects.create(
            subaccount_code='ACCT_x', bank_name='Bank', bank_code='001',
            account_name='Test School', platform_commission_pct='1.50',
            is_verified=True, is_active=active, created_by=self.admin,
        )

    def _fill_profile(self):
        from academics.models import SchoolProfile

        profile = SchoolProfile.load()
        profile.logo_key = 'test/branding/logo.png'
        profile.signature_key = 'test/branding/signature.png'
        profile.address = '1 School Road'
        profile.phone = '08030000000'
        profile.save()

    def _finish_school_year(self):
        """The fixture has one term, an arm-less JSS2 and no subjects."""
        from academics.models import Arm, Subject, Term

        for name, start, end in (
            (Term.Name.SECOND, date(2027, 1, 4), date(2027, 4, 1)),
            (Term.Name.THIRD, date(2027, 4, 19), date(2027, 7, 23)),
        ):
            Term.objects.create(session=self.session, name=name, start_date=start, end_date=end)
        Arm.objects.create(class_level=self.other_class_level, name='A')
        english = Subject.objects.create(name='English', code='ENG')
        for level in (self.class_level, self.other_class_level):
            level.subjects.set([english])

    def _link_all_parents(self):
        from academics.models import Guardian, StudentGuardianLink

        guardian = Guardian.objects.get(user=self.parent)
        for student in self.students:
            StudentGuardianLink.objects.get_or_create(student=student, guardian=guardian)

    def test_admin_only(self):
        for user in (self.bursar, self.teacher, self.parent):
            self.api.force_authenticate(user=user)
            self.assertEqual(self.api.get(URL).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.post(URL + 'finish/').status_code, status.HTTP_403_FORBIDDEN)

    def test_without_a_current_term_later_steps_are_locked(self):
        from academics.models import Enrollment, Session, Term

        Enrollment.objects.all().delete()
        Term.objects.all().delete()
        Session.objects.all().delete()
        data = self._setup()
        steps = {s['key']: s for s in data['steps']}
        self.assertEqual([s['key'] for s in data['steps']], ['profile', 'school_year', 'students', 'staff', 'fees', 'parents'])
        self.assertEqual(steps['profile']['state'], 'not_started')
        self.assertEqual(steps['school_year']['state'], 'not_started')
        self.assertFalse(steps['school_year']['locked'])
        for key in ('students', 'staff', 'fees', 'parents'):
            self.assertTrue(steps[key]['locked'], key)
            self.assertEqual(steps[key]['summary'], 'Set the current term first.')
        self.assertEqual(data['done'], 0)
        self.assertFalse(data['can_finish'])

    def test_terms_without_a_current_one(self):
        from academics.models import Term

        Term.objects.update(is_active=False)
        self.assertEqual(self._steps()['school_year']['state'], 'in_progress')

    def test_school_year_names_missing_terms_classes_and_subjects(self):
        step = self._steps()['school_year']
        self.assertEqual(step['title'], 'School year, classes and subjects')
        self.assertEqual(step['state'], 'in_progress')
        self.assertEqual(
            [(g['label'], g['items']) for g in step['gaps']],
            [('Still to add', ['2nd term', '3rd term', 'subjects']), ('Classes with no arm', ['JSS2'])],
        )
        self._finish_school_year()
        step = self._steps()['school_year']
        self.assertEqual(step['state'], 'done')
        self.assertEqual(step['gaps'], [])

    def test_school_year_wants_each_class_to_have_its_subjects(self):
        from academics.models import Subject

        self._finish_school_year()
        self.other_class_level.subjects.clear()
        Subject.objects.create(name='Mathematics', code='MTH')
        step = self._steps()['school_year']
        self.assertEqual(step['state'], 'in_progress')
        self.assertEqual(
            [(g['label'], g['items']) for g in step['gaps']],
            [('Classes with no subjects chosen', ['JSS2'])],
        )

    def test_school_year_wants_classes(self):
        from academics.models import ClassLevel, Enrollment

        Enrollment.objects.all().delete()
        self._finish_school_year()
        ClassLevel.objects.all().delete()
        gaps = self._steps()['school_year']['gaps']
        self.assertEqual(gaps, [{'label': 'Still to add', 'items': ['classes'], 'more': 0}])

    def test_fixture_school_states(self):
        self._finish_school_year()
        steps = self._steps()
        self.assertEqual(steps['school_year']['state'], 'done')
        self.assertEqual(steps['students']['state'], 'done')
        self.assertEqual(steps['students']['counts']['enrolled'], 3)
        # A teacher is on staff, but JSS1 A has no form or subject teacher.
        self.assertEqual(steps['staff']['state'], 'in_progress')
        self.assertIn('1 class has no form teacher', steps['staff']['summary'])
        self.assertEqual(steps['fees']['state'], 'not_started')
        self.assertEqual(steps['parents']['state'], 'in_progress')
        self.assertEqual(
            steps['parents']['summary'],
            '1 of 3 students has a parent signed up. 2 need a printed slip.',
        )

    def test_unplaced_student_keeps_students_in_progress(self):
        from academics.models import Student

        Student.objects.create(
            first_name='New', last_name='Pupil', date_of_birth=date(2014, 1, 1),
            gender='female', admission_number='ADM-NEW', admission_date=date(2026, 9, 1),
        )
        step = self._steps()['students']
        self.assertEqual(step['state'], 'in_progress')
        self.assertEqual(step['href'], '/admin/enrollment')
        self.assertEqual(step['counts']['unplaced'], 1)

    def test_unplaced_students_are_named_in_the_gap(self):
        from academics.models import Student

        new = Student.objects.create(
            first_name='New', last_name='Pupil', date_of_birth=date(2014, 1, 1),
            gender='female', admission_number='ADM-NEW', admission_date=date(2026, 9, 1),
        )
        gaps = self._steps()['students']['gaps']
        self.assertEqual(gaps, [{
            'label': 'Not in a class yet', 'items': ['New Pupil'], 'more': 0, 'ids': [str(new.pk)],
        }])

    def test_staff_and_profile_gaps_name_what_is_missing(self):
        steps = self._steps()
        self.assertEqual(
            [(g['label'], g['items']) for g in steps['staff']['gaps']],
            [('No form teacher', ['JSS1 A']), ('Needs subject teachers', ['JSS1 A'])],
        )
        self.assertEqual(steps['profile']['gaps'][0]['label'], 'Still missing')
        self._fill_profile()
        self._assign_teachers()
        steps = self._steps()
        self.assertEqual(steps['profile']['gaps'], [])
        self.assertEqual(steps['staff']['gaps'], [])

    def test_parents_cannot_be_done_while_students_wait_for_a_class(self):
        from academics.models import Student

        self._link_all_parents()
        self.assertEqual(self._steps()['parents']['state'], 'done')
        Student.objects.create(
            first_name='New', last_name='Pupil', date_of_birth=date(2014, 1, 1),
            gender='female', admission_number='ADM-NEW', admission_date=date(2026, 9, 1),
        )
        step = self._steps()['parents']
        self.assertEqual(step['state'], 'in_progress')
        self.assertEqual(step['counts']['unplaced'], 1)
        self.assertIn("1 student is not in a class yet, so their parents can't be invited.", step['summary'])

    def test_empty_school_points_to_the_imports(self):
        from academics.models import Student
        from memberships.models import SchoolMembership

        Student.objects.all().delete()
        SchoolMembership.objects.filter(role=SchoolMembership.Role.TEACHER).delete()
        steps = self._steps()
        self.assertEqual(steps['students']['state'], 'not_started')
        self.assertEqual(steps['students']['href'], '/admin/students/import')
        self.assertEqual(steps['staff']['state'], 'not_started')
        self.assertEqual(steps['staff']['href'], '/admin/staff/import')
        self.assertEqual(steps['parents']['state'], 'not_started')

    def test_each_step_reaches_done(self):
        self._finish_school_year()
        self._fill_profile()
        self._assign_teachers()
        self._make_fees()
        self._payment_account(active=False)
        self._link_all_parents()
        steps = self._steps()
        self.assertEqual(steps['profile']['state'], 'done')
        self.assertEqual(steps['staff']['state'], 'done')
        self.assertEqual(steps['fees']['state'], 'waiting')
        self.assertEqual(steps['parents']['state'], 'done')

        from finance.models import SchoolPaymentAccount

        SchoolPaymentAccount.objects.update(is_active=True)
        data = self._setup()
        self.assertEqual(data['done'], 6)
        self.assertTrue(data['can_finish'])

    def test_skip_rules(self):
        response = self._post('skip/', {'step': 'students'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self._post('skip/', {'step': 'fees'})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        fees = {s['key']: s for s in response.data['steps']}['fees']
        self.assertEqual(fees['state'], 'skipped')
        response = self._post('skip/', {'step': 'fees', 'skipped': False})
        self.assertEqual({s['key']: s for s in response.data['steps']}['fees']['state'], 'not_started')

    def test_done_wins_over_skipped(self):
        self._fill_profile()
        self._post('skip/', {'step': 'profile'})
        self.assertEqual(self._steps()['profile']['state'], 'done')

    def test_finish_and_reopen(self):
        self._finish_school_year()
        response = self._post('finish/')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Staff and their classes', response.data['detail'])

        self._assign_teachers()
        for step in ('profile', 'fees', 'parents'):
            self._post('skip/', {'step': step})
        response = self._post('finish/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertIsNotNone(response.data['completed_at'])

        from academics.models import SchoolProfile

        self.assertEqual(SchoolProfile.load().setup_completed_by, self.admin)
        response = self._post('reopen/')
        self.assertIsNone(response.data['completed_at'])
