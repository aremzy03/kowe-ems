"""PostHog event from parent invites: parent_invites_sent, once per send."""

from unittest import mock

from django.db import transaction
from django.test import override_settings

from academics.models import Guardian, StudentGuardianLink
from communications.parent_invites import plan_invites, queue_invites
from communications.tasks import send_parent_invite
from config.analytics_testing import AnalyticsCaptureMixin
from finance.tests import FinanceInvoicingTestCase


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    WHATSAPP_BACKEND='console',
)
class ParentInviteEventTests(AnalyticsCaptureMixin, FinanceInvoicingTestCase):
    """3 students in JSS1 A; students[0] already has a parent signed up."""

    def setUp(self):
        super().setUp()
        self.accept_analytics(self.admin)
        _a, b, c = self.students
        for student, fields in (
            (b, {'full_name': 'Ngozi Obi', 'phone_number': '0803 123 4567'}),
            (c, {'full_name': 'Ada Eze', 'phone_number': '12', 'email': 'mum@example.com'}),
        ):
            guardian = Guardian.objects.create(**fields)
            StudentGuardianLink.objects.create(
                student=student, guardian=guardian, is_primary_contact=True,
            )

    def _queue(self):
        plan = plan_invites()
        with mock.patch('communications.tasks.send_parent_invite.delay'), \
                mock.patch('communications.tasks.send_parent_invite.apply_async'):
            with self.committed():
                return queue_invites(plan['groups'], sent_by=self.admin)

    def test_one_event_per_send_with_channel_counts(self):
        self._queue()
        sent = self.assert_event(
            'parent_invites_sent',
            distinct_id=self.admin.pk,
            properties={
                'whatsapp_count': 1, 'email_count': 1, 'student_count': 2, 'role': 'admin',
            },
        )
        self.assertNotIn('Ngozi', str(sent))
        self.assertNotIn('mum@example.com', str(sent))

    def test_delivering_a_batch_sends_no_event(self):
        batches = self._queue()
        self.sdk.capture.reset_mock()
        for batch in batches:
            send_parent_invite.apply(args=(batch, self.tenant.schema_name))
        self.sdk.capture.assert_not_called()

    def test_rolled_back_send_sends_nothing(self):
        plan = plan_invites()
        with self.committed():
            try:
                with transaction.atomic():
                    queue_invites(plan['groups'], sent_by=self.admin)
                    raise RuntimeError('roll back')
            except RuntimeError:
                pass
        self.assert_not_sent('parent_invites_sent')

    def test_nothing_to_send_sends_nothing(self):
        with self.committed():
            queue_invites([], sent_by=self.admin)
        self.assert_not_sent('parent_invites_sent')
