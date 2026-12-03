"""Admin dashboard to-dos: each setup gap shows up, and goes away once fixed."""

from datetime import date

from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

URL = '/api/academics/todos/'


class AdminTodosTests(FinanceInvoicingTestCase):
    def _todos(self, user=None):
        self.api.force_authenticate(user=user or self.admin)
        response = self.api.get(URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK, getattr(response, 'data', None))
        return {t['key']: t for t in response.data['results']}

    def test_admin_only(self):
        for user in (self.bursar, self.teacher, self.parent):
            self.api.force_authenticate(user=user)
            self.assertEqual(self.api.get(URL).status_code, status.HTTP_403_FORBIDDEN)

    def test_fresh_term_lists_setup_gaps(self):
        todos = self._todos()
        self.assertEqual(todos['no_form_teacher']['items'], ['JSS1 A'])
        self.assertEqual(todos['no_subject_teachers']['count'], 1)
        self.assertEqual(todos['no_class_fees']['items'], ['JSS1'])
        self.assertIn('payment_account_missing', todos)
        self.assertIn('school_profile_incomplete', todos)
        self.assertNotIn('students_unbilled', todos)  # no fees yet, so nothing to bill
        self.assertNotIn('results_unpublished', todos)
        self.assertNotIn('students_unplaced', todos)
        # Blockers come first.
        self.api.force_authenticate(user=self.admin)
        severities = [t['severity'] for t in self.api.get(URL).data['results']]
        self.assertEqual(severities, sorted(severities, key=['blocker', 'warning', 'info'].index))

    def test_assignments_clear_their_todos(self):
        from academics.models import ClassSubjectAssignment, ClassTeacherAssignment, Subject

        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.class_level, arm=self.arm, term=self.term,
        )
        ClassSubjectAssignment.objects.create(
            teacher=self.teacher, subject=Subject.objects.create(name='Maths', code='MTH'),
            class_level=self.class_level, arm=self.arm, term=self.term,
        )
        todos = self._todos()
        self.assertNotIn('no_form_teacher', todos)
        self.assertNotIn('no_subject_teachers', todos)

    def test_fees_then_billing(self):
        self._make_fees()
        todos = self._todos()
        self.assertNotIn('no_class_fees', todos)
        self.assertEqual(todos['students_unbilled']['count'], 3)
        self._generate(self.bursar)
        self.assertNotIn('students_unbilled', self._todos())

    def test_unplaced_student_counts_but_leavers_do_not(self):
        from academics.models import Enrollment, Student

        new = Student.objects.create(
            first_name='New', last_name='Pupil', date_of_birth=date(2014, 1, 1),
            gender='female', admission_number='ADM-NEW', admission_date=date(2026, 9, 1),
        )
        self.assertEqual(self._todos()['students_unplaced']['count'], 1)
        Enrollment.objects.create(
            student=new, class_level=self.class_level, arm=self.arm,
            session=self.session, term=self.term, status=Enrollment.Status.WITHDRAWN,
        )
        self.assertNotIn('students_unplaced', self._todos())

    def test_unpublished_results(self):
        from assessment.models import TermResultSummary

        summary = TermResultSummary.objects.create(
            student=self.students[0], term=self.term, overall_average='70.00',
        )
        self.assertEqual(self._todos()['results_unpublished']['items'], ['JSS1 A'])
        summary.is_published = True
        summary.save(update_fields=['is_published'])
        self.assertNotIn('results_unpublished', self._todos())

    def test_payment_account(self):
        from finance.models import SchoolPaymentAccount

        # School days come from the calendar now, so a blank count is fine.
        self.term.total_school_days = None
        self.term.save(update_fields=['total_school_days'])
        self.assertNotIn('term_school_days', self._todos())

        SchoolPaymentAccount.objects.create(
            subaccount_code='ACCT_x', bank_name='Bank', bank_code='001',
            account_name='Test School', platform_commission_pct='1.50',
            is_verified=True, is_active=False, created_by=self.admin,
        )
        todos = self._todos()
        self.assertNotIn('payment_account_missing', todos)
        self.assertEqual(todos['payment_account_pending']['severity'], 'info')

    def test_no_current_term(self):
        from academics.models import Term

        Term.objects.update(is_active=False)
        todos = self._todos()
        self.assertEqual(todos['no_current_term']['title'], 'Set the current term')
        self.assertNotIn('no_form_teacher', todos)
