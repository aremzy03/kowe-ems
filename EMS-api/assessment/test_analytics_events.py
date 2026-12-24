"""PostHog events from results: results_published, report_card_generated, transcript_issued."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.db import transaction

from assessment.models import TranscriptRequest
from assessment.services import publish_class_term_results
from assessment.test_transcripts import TranscriptFixture
from assessment.transcripts import issue_transcript
from config import analytics
from config.analytics_testing import AnalyticsCaptureMixin
from documents.tasks import generate_report_cards
from documents.test_report_cards import DELAY, ReportCardFixture
from memberships.models import SchoolMembership

User = get_user_model()


class ResultsEventTests(AnalyticsCaptureMixin, ReportCardFixture):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email='admin-ev@example.com', password='x')
        self.accept_analytics(self.admin)
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)

    def _publish_as_admin(self):
        with mock.patch(DELAY), \
                mock.patch('assessment.services._queue_result_published_notifications'):
            with self.committed():
                return publish_class_term_results(
                    class_level=self.class_level, arm=self.arm, term=self.term,
                    allow_missing_marks=True, actor=self.admin,
                )

    def test_results_published(self):
        self._publish_as_admin()
        self.assert_event(
            'results_published',
            distinct_id=self.admin.pk,
            properties={
                'class_level': 'JSS1',
                'term_id': str(self.term.pk),
                'newly_published_count': 2,
                'role': 'admin',
            },
        )

    def test_publishing_again_sends_nothing_new(self):
        self._publish_as_admin()
        self._publish_as_admin()
        self.assertEqual(len(self.captured('results_published')), 1)

    def test_rolled_back_publish_sends_nothing(self):
        with mock.patch(DELAY), \
                mock.patch('assessment.services._queue_result_published_notifications'):
            with self.committed():
                try:
                    with transaction.atomic():
                        publish_class_term_results(
                            class_level=self.class_level, arm=self.arm, term=self.term,
                            allow_missing_marks=True, actor=self.admin,
                        )
                        raise RuntimeError('roll back')
                except RuntimeError:
                    pass
        self.assert_not_sent('results_published')

    def test_report_cards_generated_once_per_batch(self):
        self._publish_without_tasks()
        self.sdk.capture.reset_mock()
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assert_event(
            'report_card_generated',
            distinct_id=analytics.SCHOOL,
            properties={'count': 2, 'failed_count': 0},
        )

    def test_report_card_render_failure_is_counted(self):
        self._publish_without_tasks()
        self.sdk.capture.reset_mock()
        from assessment.report_cards import render_report_card_pdf as real_render

        def flaky(*, student, term):
            if student.pk == self.students[0].pk:
                raise ValueError('bad data')
            return real_render(student=student, term=term)

        with mock.patch('assessment.report_cards.render_report_card_pdf', side_effect=flaky), \
                self.assertLogs('documents.tasks', level='ERROR'):
            generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assert_event(
            'report_card_generated',
            distinct_id=analytics.SCHOOL,
            properties={'count': 1, 'failed_count': 1},
        )

    def test_unchanged_report_cards_send_nothing(self):
        self._publish_without_tasks()
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.sdk.capture.reset_mock()
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assert_not_sent('report_card_generated')


class TranscriptEventTests(AnalyticsCaptureMixin, TranscriptFixture):
    def setUp(self):
        super().setUp()
        self.accept_analytics(self.admin)

    def test_transcript_issued_directly(self):
        with self.committed():
            issue_transcript(student=self.child, actor=self.admin)
        self.assert_event(
            'transcript_issued',
            distinct_id=self.admin.pk,
            properties={'from_request': False, 'role': 'admin'},
        )

    def test_transcript_issued_from_a_parent_request(self):
        row = TranscriptRequest.objects.create(
            student=self.child, requested_by=self.parent, purpose='Visa',
        )
        with self.committed():
            issue_transcript(student=self.child, actor=self.admin, request_obj=row)
        self.assert_event(
            'transcript_issued',
            distinct_id=self.admin.pk,
            properties={'from_request': True, 'role': 'admin'},
        )

    def test_rolled_back_transcript_sends_nothing(self):
        with self.committed():
            try:
                with transaction.atomic():
                    issue_transcript(student=self.child, actor=self.admin)
                    raise RuntimeError('roll back')
            except RuntimeError:
                pass
        self.assert_not_sent('transcript_issued')
