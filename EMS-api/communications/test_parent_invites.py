"""Parent invites: grouping, codes, queueing and delivery by WhatsApp and email."""

from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from academics.models import Guardian, StudentGuardianLink, StudentLinkingCode
from communications.exceptions import TransientNotificationError
from communications.models import ParentInvite
from communications.parent_invites import plan_invites, prepare_codes, queue_invites
from communications.tasks import send_parent_invite
from finance.tests import FinanceInvoicingTestCase


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    WHATSAPP_BACKEND='console',
)
class ParentInviteTests(FinanceInvoicingTestCase):
    """Fixture: 3 students in JSS1 A; students[0] already has a parent signed up."""

    def _contact(self, student, primary=True, **fields):
        guardian = Guardian.objects.create(**fields)
        StudentGuardianLink.objects.create(student=student, guardian=guardian, is_primary_contact=primary)
        return guardian

    def _code(self, student):
        return StudentLinkingCode.objects.filter(student=student, is_used=False).order_by('-created_at').first()

    def _codes(self):
        for student in self.students:
            if self._code(student) is None:
                student.generate_unused_linking_code()

    def _queue(self, plan):
        with mock.patch('communications.tasks.send_parent_invite.delay') as delay, \
                mock.patch('communications.tasks.send_parent_invite.apply_async') as later:
            with self.captureOnCommitCallbacks(execute=True):
                batches = queue_invites(plan['groups'], sent_by=self.admin)
        return batches, delay, later

    def _send(self, batch):
        return send_parent_invite.apply(args=(batch, self.tenant.schema_name))

    def test_siblings_share_one_message_and_linked_students_are_left_out(self):
        _a, b, c = self.students
        self._contact(b, full_name='Ngozi Obi', phone_number='0803 123 4567')
        self._contact(c, full_name='Ngozi Obi', phone_number='+2348031234567')
        plan = plan_invites()
        self.assertEqual(plan['already_linked'], 1)
        self.assertEqual(len(plan['groups']), 1)
        group = plan['groups'][0]
        self.assertEqual((group['channel'], group['to']), ('whatsapp', '+2348031234567'))
        self.assertEqual({s['id'] for s in group['students']}, {str(b.pk), str(c.pk)})
        self.assertEqual(group['students'][0]['class_name'], 'JSS1 A')
        self.assertEqual(plan['totals']['messages'], 1)
        self.assertEqual(ParentInvite.objects.count(), 0)  # planning writes nothing

    def test_no_contact_bad_phone_and_email_fallback(self):
        _a, b, c = self.students
        self._contact(b, full_name='Bad Phone', phone_number='12')
        self._contact(c, full_name='Has Email', phone_number='12', email='Mum@Example.com')
        plan = plan_invites()
        self.assertEqual(plan['invalid'][0]['id'], str(b.pk))
        self.assertIn('is not valid', plan['invalid'][0]['reason'])
        self.assertEqual(plan['groups'][0]['channel'], 'email')
        self.assertEqual(plan['groups'][0]['to'], 'mum@example.com')
        # WhatsApp only: the email contact can't be reached either.
        plan = plan_invites(channels=('whatsapp',))
        self.assertEqual(len(plan['invalid']), 2)
        self.assertEqual(plan['groups'], [])

    def test_student_with_no_contact_needs_a_slip(self):
        plan = plan_invites()
        self.assertEqual({s['id'] for s in plan['no_contact']}, {str(s.pk) for s in self.students[1:]})

    def test_code_rule(self):
        _a, b, c = self.students
        self._codes()
        expired = self._code(b)
        expired.expires_at = timezone.now() - timedelta(days=1)
        expired.save()
        short = self._code(c)
        short.expires_at = timezone.now() + timedelta(days=3)
        short.save()
        codes = prepare_codes([b, c])
        expired.refresh_from_db()
        self.assertTrue(expired.is_used)  # retired
        self.assertNotEqual(codes[b.pk], expired.code)
        short.refresh_from_db()
        self.assertEqual(codes[c.pk], short.code)  # same code, longer life
        self.assertGreater(short.expires_at, timezone.now() + timedelta(days=20))

    def test_student_without_a_code_gets_one(self):
        b = self.students[1]
        self.assertIsNone(self._code(b))
        codes = prepare_codes([b])
        self.assertEqual(codes[b.pk], self._code(b).code)

    def test_whatsapp_batch_sends_once_and_marks_rows(self):
        _a, b, c = self.students
        self._codes()
        self._contact(b, full_name='Ngozi Obi', phone_number='08031234567')
        self._contact(c, full_name='Ngozi Obi', phone_number='08031234567')
        batches, delay, later = self._queue(plan_invites())
        self.assertEqual(len(batches), 1)
        self.assertEqual(delay.call_count + later.call_count, 1)
        self.assertEqual(ParentInvite.objects.filter(status='queued').count(), 2)

        with mock.patch('communications.whatsapp_service._deliver') as deliver:
            self._send(batches[0])
        deliver.assert_called_once()
        to, template, params = deliver.call_args.args
        self.assertEqual(to, '+2348031234567')
        self.assertEqual(template.name, 'kowe_parent_invite_v2')
        self.assertEqual(params[0], 'Ngozi Obi')
        self.assertEqual(params[1], 'Test School')
        self.assertIn('First1 Last1 (JSS1 A)', params[2])
        self.assertIn('/parents/signup?codes=', params[3])
        for student in (b, c):
            # Codes only in the link: Meta rejects them in the text.
            self.assertNotIn(self._code(student).code, ' '.join(params[:3]))
            self.assertIn(self._code(student).code, params[3])
        self.assertEqual(ParentInvite.objects.filter(status='sent').count(), 2)
        self.assertEqual(ParentInvite.objects.get(student=b).sent_by, self.admin)

    def test_email_batch(self):
        b = self.students[1]
        self._codes()
        self._contact(b, full_name='Ngozi Obi', email='ngozi@example.com')
        batches, *_ = self._queue(plan_invites())
        self._send(batches[0])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['ngozi@example.com'])
        self.assertEqual(message.subject, 'Set up your parent account for Test School')
        code = self._code(b).code
        self.assertIn(f'{code[:4]} {code[4:]}', message.body)
        self.assertIn(f'/parents/signup?codes={code}', message.body)
        self.assertEqual(ParentInvite.objects.get().status, 'sent')

    def test_parent_who_signed_up_meanwhile_is_not_messaged(self):
        b = self.students[1]
        self._codes()
        contact = self._contact(b, full_name='Ngozi Obi', phone_number='08031234567')
        batches, *_ = self._queue(plan_invites())
        contact.user = self.other_parent
        contact.save()
        with mock.patch('communications.whatsapp_service._deliver') as deliver:
            self._send(batches[0])
        deliver.assert_not_called()
        self.assertEqual(ParentInvite.objects.get().status, 'cancelled')

    def test_transient_error_retries_then_fails(self):
        b = self.students[1]
        self._codes()
        self._contact(b, full_name='Ngozi Obi', phone_number='08031234567')
        batches, *_ = self._queue(plan_invites())
        with mock.patch(
            'communications.whatsapp_service._deliver', side_effect=TransientNotificationError('rate limited'),
        ), mock.patch('communications.tasks.retry_countdown', return_value=0):
            self._send(batches[0])
        row = ParentInvite.objects.get()
        self.assertEqual(row.status, 'failed')
        self.assertEqual(row.error_message, 'rate limited')

    def test_permanent_error_fails_without_retry(self):
        b = self.students[1]
        self._codes()
        self._contact(b, full_name='Ngozi Obi', phone_number='08031234567')
        batches, *_ = self._queue(plan_invites())
        from communications.exceptions import PermanentNotificationError

        with mock.patch(
            'communications.whatsapp_service._deliver', side_effect=PermanentNotificationError('template rejected'),
        ) as deliver:
            self._send(batches[0])
        self.assertEqual(deliver.call_count, 1)
        self.assertEqual(ParentInvite.objects.get().status, 'failed')
