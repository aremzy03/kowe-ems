"""Announcements: audience, preview, fan-out per guardian, delivery, parent view."""

from datetime import date
from unittest import mock

from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

URL = '/api/communications/announcements/'
MINE = '/api/communications/my-announcements/'
PUBLISH = 'communications.tasks.send_notification'


class AnnouncementTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from academics.models import Arm, Enrollment, Guardian, Student, StudentGuardianLink

        # A second arm in JSS1 with one student whose guardian is other_parent.
        self.arm_b = Arm.objects.create(class_level=self.class_level, name='B')
        self.b_student = Student.objects.create(
            first_name='Bola', last_name='Bee', date_of_birth=date(2014, 1, 1),
            gender='female', admission_number='ADM-B1', admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(
            student=self.b_student, class_level=self.class_level, arm=self.arm_b,
            session=self.session, term=self.term, status=Enrollment.Status.ACTIVE,
        )
        other = Guardian.objects.create(user=self.other_parent, phone_number='08031234567')
        StudentGuardianLink.objects.create(student=self.b_student, guardian=other)
        # self.parent also has students[1] in JSS1 A: one message, not two.
        StudentGuardianLink.objects.create(
            student=self.students[1], guardian=Guardian.objects.get(user=self.parent),
        )

    def _post(self, user=None, **body):
        payload = {
            'title': 'PTA meeting', 'body': 'Friday at 10am in the hall.',
            'audience': 'school', 'channels': 'email', **body,
        }
        self.api.force_authenticate(user=user or self.admin)
        with mock.patch(f'{PUBLISH}.delay'), mock.patch(f'{PUBLISH}.apply_async'):
            with self.captureOnCommitCallbacks(execute=True):
                return self.api.post(URL, payload, format='json')

    def test_preview_counts_each_guardian_once(self):
        from communications.models import Announcement

        preview = self._post(dry_run=True, channels='both')
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        self.assertEqual(preview.data['students'], 4)
        self.assertEqual(preview.data['guardians'], 2)
        self.assertEqual(preview.data['by_channel'], {'email': 2, 'whatsapp': 1})
        self.assertEqual(preview.data['skipped']['no_guardian'], 1)  # students[2]
        self.assertEqual(preview.data['skipped']['no_phone'], 1)
        self.assertFalse(Announcement.objects.exists())

    def test_send_to_one_arm_queues_per_guardian(self):
        from communications.models import NotificationLog

        sent = self._post(audience='arm', arm=str(self.arm.pk), channels='both')
        self.assertEqual(sent.status_code, status.HTTP_201_CREATED, sent.data)
        self.assertEqual(sent.data['announcement']['audience_label'], 'JSS1 A')
        logs = NotificationLog.objects.filter(trigger_type='announcement')
        # parent: email only (no phone); other_parent is in arm B, not reached.
        self.assertEqual(list(logs.values_list('recipient_id', 'channel')), [(self.parent.pk, 'email')])

        listed = self.api.get(URL)
        row = listed.data['results'][0]
        self.assertEqual(row['recipient_count'], 1)
        self.assertEqual(row['delivery'], {'email': {'queued': 1, 'sent': 0, 'failed': 0}})

    def test_validation_and_roles(self):
        self.assertEqual(self._post(audience='arm').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._post(audience='class_level').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._post(title='').status_code, status.HTTP_400_BAD_REQUEST)
        empty = self._post(audience='class_level', class_level=str(self.other_class_level.pk))
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)
        for user in (self.bursar, self.teacher, self.parent):
            self.assertEqual(self._post(user=user).status_code, status.HTTP_403_FORBIDDEN)

    def test_parent_sees_only_their_classes(self):
        self._post(title='For JSS1 B', audience='arm', arm=str(self.arm_b.pk))
        self._post(title='For everyone')
        self._post(title='For JSS1', audience='class_level', class_level=str(self.class_level.pk))

        self.api.force_authenticate(user=self.parent)
        titles = [a['title'] for a in self.api.get(MINE).data['results']]
        self.assertEqual(titles, ['For JSS1', 'For everyone'])
        self.api.force_authenticate(user=self.other_parent)
        titles = {a['title'] for a in self.api.get(MINE).data['results']}
        self.assertEqual(titles, {'For JSS1 B', 'For everyone', 'For JSS1'})
        self.api.force_authenticate(user=self.admin)
        self.assertEqual(self.api.get(MINE).status_code, status.HTTP_403_FORBIDDEN)

    def test_email_and_whatsapp_render(self):
        from communications.email_service import EmailNotificationService
        from communications.models import Announcement, NotificationLog
        from communications.whatsapp_service import WhatsAppNotificationService

        self._post(title='Resumption', body='School resumes Monday.\nCome in uniform.')
        announcement = Announcement.objects.get()
        email = EmailNotificationService().render_announcement(
            announcement, self.parent, school_name='Test School', portal_url='https://x/a',
        )
        self.assertEqual(email.subject, 'Resumption — Test School')
        self.assertIn('Come in uniform.', email.text_body)
        self.assertIn('<br>Come in uniform.', email.html_body)

        log = NotificationLog.objects.create(
            recipient=self.other_parent, channel=NotificationLog.Channel.WHATSAPP,
            trigger_type=NotificationLog.TriggerType.ANNOUNCEMENT,
            related_object_id=announcement.pk,
        )
        template, params = WhatsAppNotificationService()._parameters_for_log(log)
        self.assertEqual(template.name, 'kowe_announcement')
        self.assertEqual(params[2], 'Resumption')
        self.assertEqual(params[3], 'School resumes Monday. Come in uniform.')
        self.assertTrue(params[4].endswith('/parent/announcements'))

    def test_detail_lists_failures(self):
        from communications.models import NotificationLog

        sent = self._post()
        NotificationLog.objects.filter(recipient=self.parent).update(
            status='failed', error_message='Mailbox full',
        )
        self.api.force_authenticate(user=self.admin)
        detail = self.api.get(f"{URL}{sent.data['announcement']['id']}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data['failures'][0]['error'], 'Mailbox full')
