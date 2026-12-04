"""School calendar: closed days cut school days, block marking, drop marks."""

from datetime import date

from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

EVENTS = '/api/academics/calendar-events/'
TERM_VIEW = '/api/academics/calendar/'
BULK = '/api/attendance/daily/bulk-upsert/'

# Fixture term: Tue 1 Sep – Fri 18 Dec 2026, 79 weekdays.
INDEPENDENCE = {'title': 'Independence Day', 'kind': 'holiday',
                'start_date': '2026-10-01', 'end_date': '2026-10-02'}  # Thu + Fri


class CalendarTests(FinanceInvoicingTestCase):
    def _add(self, user=None, **body):
        self.api.force_authenticate(user=user or self.admin)
        return self.api.post(EVENTS, body, format='json')

    def _days(self):
        self.api.force_authenticate(user=self.admin)
        return self.api.get(TERM_VIEW).data['school_days']

    def _mark(self, day, status_value='present', user=None):
        self.api.force_authenticate(user=user or self.admin)
        return self.api.post(BULK, {
            'class_level_id': str(self.class_level.id),
            'arm_id': str(self.arm.id),
            'term_id': str(self.term.id),
            'date': day,
            'entries': [{'student_id': str(self.students[0].id), 'status': status_value, 'remarks': ''}],
        }, format='json')

    def test_two_day_holiday_cuts_two_school_days(self):
        before = self._days()
        self.assertEqual(before['weekdays'], 79)
        self.assertEqual(before['calculated'], 79)
        created = self._add(**INDEPENDENCE)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.assertEqual(created.data['school_days_closed'], 2)
        after = self._days()
        self.assertEqual(after['calculated'], 77)
        self.assertEqual(after['effective'], 77)

        # A break over a weekend only removes its weekdays (Fri + Mon).
        self._add(title='Mid-term', kind='midterm', start_date='2026-10-30', end_date='2026-11-02')
        self.assertEqual(self._days()['calculated'], 75)
        # Events keep the school open.
        self._add(title='Sports day', kind='event', start_date='2026-11-06')
        self.assertEqual(self._days()['calculated'], 75)

    def test_override_wins_and_shows_both(self):
        self._add(**INDEPENDENCE)
        self.term.total_school_days = 70
        self.term.save(update_fields=['total_school_days'])
        days = self._days()
        self.assertEqual((days['effective'], days['calculated'], days['override']), (70, 77, 70))
        self.api.force_authenticate(user=self.admin)
        term = self.api.get(f'/api/academics/terms/{self.term.pk}/').data
        self.assertEqual((term['school_days'], term['calculated_school_days']), (70, 77))

    def test_no_marking_on_closed_day(self):
        self._add(**INDEPENDENCE)
        blocked = self._mark('2026-10-01')
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('closed', str(blocked.data))
        self.assertEqual(self._mark('2026-10-05').status_code, status.HTTP_200_OK)

    def test_marks_on_a_new_holiday_drop_out_of_percentages(self):
        from attendance.services import compute_term_attendance_summary

        self.assertEqual(self._mark('2026-10-01', 'absent').status_code, status.HTTP_200_OK)
        self.assertEqual(self._mark('2026-10-05', 'present').status_code, status.HTTP_200_OK)
        summary = compute_term_attendance_summary(student=self.students[0], term=self.term)
        self.assertEqual((summary.days_marked, str(summary.attendance_percentage)), (2, '50.00'))
        self.assertEqual(summary.total_school_days, 79)

        self._add(**INDEPENDENCE)
        summary = compute_term_attendance_summary(student=self.students[0], term=self.term)
        self.assertEqual((summary.days_marked, str(summary.attendance_percentage)), (1, '100.00'))
        self.assertEqual(summary.total_school_days, 77)

    def test_register_leaves_out_closed_days(self):
        self._add(**INDEPENDENCE)
        self.api.force_authenticate(user=self.admin)
        reg = self.api.get('/api/attendance/register/', {
            'class_level': str(self.class_level.id), 'arm': str(self.arm.id),
            'term': str(self.term.id), 'month': '2026-10',
        })
        self.assertEqual(reg.status_code, status.HTTP_200_OK, reg.data)
        self.assertNotIn('2026-10-01', reg.data['dates'])
        self.assertIn('2026-10-05', reg.data['dates'])
        self.assertEqual(reg.data['closed_days'][0]['title'], 'Independence Day')

    def test_roles_validation_and_activity(self):
        from academics.models import ActivityLog

        self.assertEqual(self._add(user=self.teacher, **INDEPENDENCE).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self._add(user=self.parent, **INDEPENDENCE).status_code, status.HTTP_403_FORBIDDEN)
        bad = self._add(title='X', kind='holiday', start_date='2026-10-05', end_date='2026-10-01')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        one_day = self._add(title='Eid', kind='holiday', start_date='2026-11-20')
        self.assertEqual(one_day.data['end_date'], '2026-11-20')

        # Parents and teachers can read the calendar.
        for user in (self.parent, self.teacher):
            self.api.force_authenticate(user=user)
            listed = self.api.get(EVENTS, {'term': str(self.term.pk)})
            self.assertEqual(listed.status_code, status.HTTP_200_OK)
            self.assertEqual([e['title'] for e in listed.data], ['Eid'])

        self.api.force_authenticate(user=self.admin)
        url = f"{EVENTS}{one_day.data['id']}/"
        self.assertEqual(self.api.patch(url, {'end_date': '2026-11-23'}, format='json').status_code, 200)
        self.assertEqual(self.api.delete(url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            list(ActivityLog.objects.order_by('created_at').values_list('action', flat=True)),
            ['calendar_added', 'calendar_changed', 'calendar_removed'],
        )
        feed = self.api.get('/api/audit/activity/', {'area': 'school'}).data['results']
        self.assertEqual(feed[0]['action_label'], 'Calendar entry removed')
        self.assertIn('Eid', feed[0]['summary'])
