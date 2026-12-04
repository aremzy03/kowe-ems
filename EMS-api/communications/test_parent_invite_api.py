"""Parent invite API: summary, preview, send (24-hour guard), list, resend, slips PDF, setup step."""

from datetime import timedelta
from unittest import mock

from django.template.loader import render_to_string
from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from academics.models import Guardian, StudentGuardianLink
from communications.models import ParentInvite
from finance.tests import FinanceInvoicingTestCase

URL = '/api/communications/parent-invites/'


@override_settings(WHATSAPP_BACKEND='console')
class ParentInviteApiTests(FinanceInvoicingTestCase):
    """Fixture: 3 students in JSS1 A; students[0] already has a parent signed up."""

    def setUp(self):
        super().setUp()
        self.api.force_authenticate(user=self.admin)
        _a, self.b, self.c = self.students
        for student in self.students:
            student.generate_unused_linking_code()
        self._contact(self.b, full_name='Ngozi Obi', phone_number='08031234567')

    def _contact(self, student, **fields):
        guardian = Guardian.objects.create(**fields)
        StudentGuardianLink.objects.create(student=student, guardian=guardian, is_primary_contact=True)
        return guardian

    def _send(self, **body):
        with mock.patch('communications.tasks.send_parent_invite.delay'), \
                mock.patch('communications.tasks.send_parent_invite.apply_async'):
            with self.captureOnCommitCallbacks(execute=True):
                return self.api.post(URL + 'send/', body, format='json')

    def test_admin_only(self):
        for user in (self.bursar, self.teacher, self.parent):
            self.api.force_authenticate(user=user)
            self.assertEqual(self.api.get(URL + 'summary/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.post(URL + 'send/', {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.api.get(URL + 'slips.pdf').status_code, status.HTTP_403_FORBIDDEN)

    def test_summary_counts_each_student_once(self):
        data = self.api.get(URL + 'summary/').data
        self.assertEqual(data['totals'], {
            'students': 3, 'linked': 1, 'invited': 0, 'failed': 0, 'no_contact': 1, 'not_invited': 1,
        })
        self.assertEqual(data['classes'][0]['class_name'], 'JSS1 A')
        self.assertEqual(data['classes'][0]['students'], 3)

    def test_preview_writes_nothing(self):
        response = self.api.post(URL + 'preview/', {'channels': ['whatsapp']}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['totals']['messages'], 1)
        self.assertEqual(response.data['totals']['no_contact'], 1)
        self.assertEqual(ParentInvite.objects.count(), 0)
        bad = self.api.post(URL + 'preview/', {'channels': ['sms']}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_send_then_24_hour_guard_then_resend_flag(self):
        response = self._send()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(response.data['batches']), 1)
        self.assertEqual(ParentInvite.objects.filter(student=self.b, status='queued').count(), 1)

        again = self._send()
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('last 24 hours', again.data['detail'])
        self.assertEqual(again.data['totals']['recently_invited'], 1)

        forced = self._send(resend=True)
        self.assertEqual(forced.status_code, status.HTTP_201_CREATED, forced.data)
        self.assertEqual(ParentInvite.objects.filter(student=self.b).count(), 2)

    def test_send_filters_by_class(self):
        from academics.models import Arm

        other = Arm.objects.create(class_level=self.other_class_level, name='A')
        response = self._send(class_arm_ids=[str(other.pk)])
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['detail'], 'There is no one to message.')

    def test_list_resend_and_summary_after_sending(self):
        batch = self._send().data['batches'][0]
        ParentInvite.objects.filter(batch=batch).update(status='failed', error_message='template rejected')

        listed = self.api.get(URL).data
        self.assertEqual(listed['count'], 1)
        entry = listed['results'][0]
        self.assertEqual(entry['status'], 'failed')
        self.assertEqual(entry['to'], '+2348031234567')
        self.assertEqual(entry['students'][0]['class_name'], 'JSS1 A')
        self.assertEqual(self.api.get(URL, {'status': 'sent'}).data['count'], 0)
        self.assertEqual(self.api.get(URL + 'summary/').data['totals']['failed'], 1)

        with mock.patch('communications.tasks.send_parent_invite.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.api.post(f'{URL}{batch}/resend/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        delay.assert_called_once_with(batch, self.tenant.schema_name)
        self.assertEqual(ParentInvite.objects.get(batch=batch).status, 'queued')
        # Nothing left to resend now.
        self.assertEqual(self.api.post(f'{URL}{batch}/resend/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.api.get(URL + 'summary/').data['totals']['invited'], 1)

    def test_slips_pdf_records_printed_invites(self):
        response = self.api.get(URL + 'slips.pdf')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        printed = ParentInvite.objects.filter(channel='print')
        self.assertEqual(set(printed.values_list('student_id', flat=True)), {self.b.pk, self.c.pk})

        only = self.api.get(URL + 'slips.pdf', {'only_without_contact': 'true'})
        self.assertEqual(only.status_code, status.HTTP_200_OK)
        self.assertEqual(ParentInvite.objects.filter(channel='print').count(), 3)  # + students c only

        summary = self.api.get(URL + 'summary/').data['totals']
        self.assertEqual(summary['invited'], 2)

    def test_nine_students_make_two_pages(self):
        from datetime import date

        from academics.models import Enrollment, Student

        for i in range(7):
            student = Student.objects.create_with_linking_code(
                first_name=f'Extra{i}', last_name='Pupil', date_of_birth=date(2014, 1, 1),
                gender='female', admission_number=f'X-{i}', admission_date=date(2026, 9, 1),
            )
            Enrollment.objects.create(
                student=student, class_level=self.class_level, arm=self.arm,
                session=self.session, term=self.term, status=Enrollment.Status.ACTIVE,
            )
        # 9 students without a parent account (2 + 7 extra) → 8 + 1 slips → 2 pages.
        with mock.patch(
            'communications.parent_invite_views.render_to_string', wraps=render_to_string,
        ) as render:
            response = self.api.get(URL + 'slips.pdf')
        pages = render.call_args.args[1]['pages']
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([len(p) for p in pages], [8, 1])

    def test_slips_with_nobody_left(self):
        guardian = Guardian.objects.get(user=self.parent)
        for student in (self.b, self.c):
            StudentGuardianLink.objects.create(student=student, guardian=guardian)
        response = self.api.get(URL + 'slips.pdf')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_setup_step_counts_invites(self):
        self.api.get(URL + 'slips.pdf')  # both remaining students get a printed slip
        steps = {s['key']: s for s in self.api.get('/api/academics/setup/').data['steps']}
        self.assertEqual(steps['parents']['state'], 'done')
        self.assertEqual(steps['parents']['counts']['invited'], 2)
        # An invite stops counting after 30 days.
        ParentInvite.objects.update(created_at=timezone.now() - timedelta(days=31))
        steps = {s['key']: s for s in self.api.get('/api/academics/setup/').data['steps']}
        self.assertEqual(steps['parents']['state'], 'in_progress')
