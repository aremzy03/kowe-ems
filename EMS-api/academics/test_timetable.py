"""Timetable (item 14): bell times, placing lessons, clashes, copy, access."""

from datetime import date, time
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import (
    Arm,
    BellPeriod,
    BellSchedule,
    ClassLevel,
    ClassSubjectAssignment,
    Enrollment,
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    Subject,
    SubjectPeriodTarget,
    Term,
    TimetableSlot,
)
from academics.rollover import plan_rollover
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
API = '/api/academics'


class TimetableTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        # Inside the 1st term below, so these tests don't change with the calendar.
        today = mock.patch('django.utils.timezone.localdate', return_value=date(2026, 10, 1))
        today.start()
        self.addCleanup(today.stop)
        connection.set_tenant(self.tenant)
        session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 20))
        self.term = Term.objects.create(
            session=session, name='1st', start_date=date(2026, 9, 7), end_date=date(2026, 12, 11), is_active=True,
        )
        self.next_term = Term.objects.create(
            session=session, name='2nd', start_date=date(2027, 1, 5), end_date=date(2027, 4, 2),
        )
        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.sss1 = ClassLevel.objects.create(name='SSS1')
        self.a = Arm.objects.create(class_level=self.jss1, name='A')
        self.b = Arm.objects.create(class_level=self.jss1, name='B')
        self.s = Arm.objects.create(class_level=self.sss1, name='A')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')
        self.english = Subject.objects.create(name='English', code='ENG')

        def member(email, role, first='', last=''):
            user = User.objects.create_user(email=email, password='x', first_name=first, last_name=last)
            SchoolMembership.objects.create(user=user, role=role)
            return user

        self.admin = member('admin-tt@example.com', SchoolMembership.Role.ADMIN)
        self.eze = member('eze-tt@example.com', SchoolMembership.Role.TEACHER, 'Chidi', 'Eze')
        self.ada = member('ada-tt@example.com', SchoolMembership.Role.TEACHER, 'Ada', 'Obi')
        self.parent = member('mum-tt@example.com', SchoolMembership.Role.PARENT)
        self.bursar = member('bursar-tt@example.com', SchoolMembership.Role.BURSAR)
        for arm in (self.a, self.b, self.s):
            ClassSubjectAssignment.objects.create(
                teacher=self.eze, subject=self.maths, class_level=arm.class_level, arm=arm, term=self.term,
            )
        ClassSubjectAssignment.objects.create(
            teacher=self.ada, subject=self.english, class_level=self.jss1, arm=self.a, term=self.term,
        )

        # The default "School day" schedule from the migration; the test
        # levels were created after it, so they fall back to it.
        self.day = BellSchedule.objects.get(name='School day')
        self.p1 = self.day.periods.get(label='1st')  # 08:00–08:40
        self.p2 = self.day.periods.get(label='2nd')  # 08:40–09:20
        self.brk = self.day.periods.get(label='Break')

        child = Student.objects.create(
            first_name='Tobi', last_name='Ade', date_of_birth=date(2013, 1, 1), gender='male',
            admission_number='TT-1', admission_date=date(2026, 9, 7),
        )
        Enrollment.objects.create(student=child, class_level=self.jss1, arm=self.a, session=session, term=self.term)
        guardian = Guardian.objects.create(user=self.parent, full_name='Mum')
        StudentGuardianLink.objects.create(student=child, guardian=guardian)
        self.child = child

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def as_user(self, user):
        self.api.force_authenticate(user=user)
        return self.api

    def place(self, arm, weekday, period, subject, term=None):
        return self.as_user(self.admin).put(
            f'{API}/timetable/cell/',
            {
                'term': str((term or self.term).pk), 'arm': str(arm.pk), 'weekday': weekday,
                'period': str(period.pk), 'subject': str(subject.pk) if subject else None,
            },
            format='json',
        )

    # 14a ----------------------------------------------------------------------
    def test_default_schedule_and_level_fallback(self):
        data = self.as_user(self.admin).get(f'{API}/bell-schedules/').data
        [schedule] = data['schedules']
        self.assertEqual(schedule['name'], 'School day')
        self.assertEqual(len(schedule['periods']), 10)
        self.assertEqual({lv['name'] for lv in schedule['class_levels']}, {'JSS1', 'SSS1'})

    def test_schedule_checks(self):
        overlapping = {
            'name': 'Senior',
            'periods': [
                {'label': '1st', 'start': '08:00', 'end': '08:45'},
                {'label': '2nd', 'start': '08:40', 'end': '09:30'},
            ],
        }
        response = self.as_user(self.admin).post(f'{API}/bell-schedules/', overlapping, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('overlaps', str(response.data))
        backwards = {'name': 'Senior', 'periods': [{'label': '1st', 'start': '09:00', 'end': '08:00'}]}
        self.assertEqual(self.as_user(self.admin).post(f'{API}/bell-schedules/', backwards, format='json').status_code, 400)
        self.assertEqual(
            self.as_user(self.eze).post(f'{API}/bell-schedules/', {'name': 'x', 'periods': []}, format='json').status_code,
            403,
        )

    def test_period_with_lessons_cannot_be_removed(self):
        self.assertEqual(self.place(self.a, 1, self.p1, self.maths).status_code, 200)
        periods = [
            {'id': str(p.pk), 'label': p.label, 'start': p.start_time.strftime('%H:%M'),
             'end': p.end_time.strftime('%H:%M'), 'kind': p.kind}
            for p in self.day.periods.exclude(pk=self.p1.pk)
        ]
        response = self.as_user(self.admin).put(
            f'{API}/bell-schedules/{self.day.pk}/', {'name': 'School day', 'periods': periods}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('1st has 1 lesson', response.data['detail'])

    def test_moving_a_level_with_lessons_is_blocked(self):
        senior = BellSchedule.objects.create(name='Senior')
        BellPeriod.objects.create(schedule=senior, label='1st', start_time=time(8, 15), end_time=time(9, 0))
        self.place(self.a, 1, self.p1, self.maths)
        body = {'class_level': str(self.jss1.pk), 'schedule': str(senior.pk)}
        response = self.as_user(self.admin).put(f'{API}/bell-schedules/levels/', body, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Clear its timetable', response.data['detail'])
        ok = self.as_user(self.admin).put(
            f'{API}/bell-schedules/levels/', {'class_level': str(self.sss1.pk), 'schedule': str(senior.pk)}, format='json',
        )
        self.assertEqual(ok.status_code, 200)

    # 14b ----------------------------------------------------------------------
    def test_place_and_clear(self):
        response = self.place(self.a, 1, self.p1, self.maths)
        self.assertEqual(response.status_code, 200, response.data)
        [cell] = response.data['cells']
        self.assertEqual(cell['teacher_name'], 'Chidi Eze')
        self.assertEqual(response.data['subjects'][1]['placed'], 1)  # English, Mathematics
        self.assertEqual(self.place(self.a, 1, self.p1, self.english).data['cells'][0]['subject_name'], 'English')
        self.assertEqual(self.place(self.a, 1, self.p1, None).data['cells'], [])

    def test_blocked_cases(self):
        response = self.place(self.b, 1, self.p1, self.english)
        self.assertEqual(response.status_code, 400)
        self.assertIn('No teacher takes English in JSS1 B', response.data['detail'])
        self.assertIn('break', self.place(self.a, 1, self.brk, self.maths).data['detail'])

        self.place(self.a, 2, self.p1, self.maths)
        clash = self.place(self.b, 2, self.p1, self.maths)
        self.assertEqual(clash.status_code, 400)
        self.assertEqual(clash.data['detail'], 'Chidi Eze teaches JSS1 A Mathematics 08:00–08:40 on Tuesday.')
        # Same teacher, next period: fine.
        self.assertEqual(self.place(self.b, 2, self.p2, self.maths).status_code, 200)

    def test_clash_across_different_bell_times(self):
        senior = BellSchedule.objects.create(name='Senior')
        s1 = BellPeriod.objects.create(schedule=senior, label='1st', start_time=time(8, 30), end_time=time(9, 10))
        self.sss1.bell_schedule = senior
        self.sss1.save()
        self.place(self.a, 3, self.p2, self.maths)  # 08:40–09:20
        response = self.place(self.s, 3, s1, self.maths)  # 08:30–09:10 overlaps
        self.assertEqual(response.status_code, 400)
        self.assertIn('JSS1 A Mathematics 08:40–09:20', response.data['detail'])
        # JSS periods aren't on SSS1's grid.
        self.assertIn('bell times', self.place(self.s, 3, self.p1, self.maths).data['detail'])

    def test_assignment_change_shows_clash_and_warnings(self):
        self.place(self.a, 1, self.p1, self.english)
        self.place(self.b, 1, self.p1, self.maths)
        # English in JSS1 A moves to Eze, who already has JSS1 B then.
        ClassSubjectAssignment.objects.filter(subject=self.english).update(teacher=self.eze)
        SubjectPeriodTarget.objects.create(class_level=self.jss1, subject=self.maths, periods_per_week=5)
        data = self.as_user(self.admin).get(f'{API}/timetable/', {'arm': str(self.a.pk)}).data
        self.assertIn('Chidi Eze teaches JSS1 B Mathematics', data['cells'][0]['clash'])
        self.assertIn('1 lesson clashes', data['warnings'][0])
        self.assertIn('Mathematics: 0 of 5 lessons a week.', data['warnings'])

    def test_teacher_overload_warning(self):
        lessons = list(self.day.periods.filter(kind='lesson'))
        for i, period in enumerate(lessons[:7]):
            arm = (self.a, self.b, self.s)[i % 3]
            self.assertEqual(self.place(arm, 4, period, self.maths).status_code, 200)
        data = self.as_user(self.admin).get(f'{API}/timetable/', {'arm': str(self.a.pk)}).data
        self.assertIn('Chidi Eze has 7 lessons on Thursday.', data['warnings'])
        overview = self.as_user(self.admin).get(f'{API}/timetable/teachers/').data['teachers']
        eze = next(t for t in overview if t['name'] == 'Chidi Eze')
        self.assertEqual(eze['per_day'], [0, 0, 0, 7, 0])
        self.assertEqual(eze['overloaded'], ['Thursday'])

    # 14c ----------------------------------------------------------------------
    def test_copy_forward_skips_with_reasons(self):
        self.place(self.a, 1, self.p1, self.maths)
        self.place(self.a, 1, self.p2, self.english)
        ClassSubjectAssignment.objects.create(
            teacher=self.eze, subject=self.maths, class_level=self.jss1, arm=self.a, term=self.next_term,
        )
        response = self.as_user(self.admin).post(
            f'{API}/timetable/copy/', {'source_term': str(self.term.pk), 'target_term': str(self.next_term.pk)},
            format='json',
        )
        self.assertEqual(response.data['created'], 1)
        [skip] = response.data['skipped']
        self.assertEqual(skip['subject'], 'English')
        self.assertIn('No teacher takes English', skip['reason'])
        # Copying again adds nothing.
        again = self.as_user(self.admin).post(
            f'{API}/timetable/copy/', {'source_term': str(self.term.pk), 'target_term': str(self.next_term.pk)},
            format='json',
        )
        self.assertEqual(again.data['created'], 0)

    def test_rollover_copies_timetable(self):
        self.place(self.a, 1, self.p1, self.maths)
        result = plan_rollover(source_term=self.term, target_term=self.next_term, dry_run=False)
        self.assertEqual(result['copies']['timetable_lessons'], 1)
        self.assertEqual(TimetableSlot.objects.filter(term=self.next_term).count(), 1)

    # 14d ----------------------------------------------------------------------
    def test_who_sees_what(self):
        self.place(self.a, 1, self.p1, self.maths)
        self.place(self.s, 1, self.p2, self.maths)
        # Ada teaches JSS1 A only.
        self.assertEqual(self.as_user(self.ada).get(f'{API}/timetable/', {'arm': str(self.a.pk)}).status_code, 200)
        self.assertEqual(self.as_user(self.ada).get(f'{API}/timetable/', {'arm': str(self.s.pk)}).status_code, 404)
        week = self.as_user(self.eze).get(f'{API}/timetable/teacher/').data
        self.assertEqual([(lesson['class_name'], lesson['start']) for lesson in week['lessons']], [('JSS1 A', '08:00'), ('SSS1 A', '08:40')])
        # A teacher can't read another teacher's week.
        other = self.as_user(self.ada).get(f'{API}/timetable/teacher/', {'teacher': str(self.eze.pk)}).data
        self.assertEqual(other['teacher']['name'], 'Ada Obi')
        mine = self.as_user(self.parent).get(f'{API}/timetable/', {'student': str(self.child.pk)})
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine.data['class']['name'], 'JSS1 A')
        self.assertFalse(mine.data['editable'])
        self.assertEqual(self.as_user(self.parent).get(f'{API}/timetable/', {'arm': str(self.s.pk)}).status_code, 404)
        self.assertEqual(self.as_user(self.bursar).get(f'{API}/timetable/', {'arm': str(self.a.pk)}).status_code, 404)
        self.assertEqual(self.place(self.a, 2, self.p1, self.maths).status_code, 200)
        self.api.force_authenticate(user=self.eze)
        response = self.api.put(
            f'{API}/timetable/cell/',
            {'term': str(self.term.pk), 'arm': str(self.a.pk), 'weekday': 3, 'period': str(self.p1.pk), 'subject': str(self.maths.pk)},
            format='json',
        )
        self.assertEqual(response.status_code, 403)

    # 14e ----------------------------------------------------------------------
    def test_pdfs(self):
        self.place(self.a, 1, self.p1, self.maths)
        for user, params in (
            (self.admin, {'arm': str(self.a.pk)}),
            (self.admin, {'all': '1'}),
            (self.admin, {'teacher': str(self.eze.pk)}),
            (self.eze, {}),
            (self.parent, {'student': str(self.child.pk)}),
        ):
            response = self.as_user(user).get(f'{API}/timetable/pdf/', params)
            self.assertEqual(response.status_code, 200, (user.email, params))
            self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(self.as_user(self.parent).get(f'{API}/timetable/pdf/', {'all': '1'}).status_code, 404)
