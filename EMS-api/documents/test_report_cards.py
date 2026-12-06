"""Report cards are generated into storage when a class is published."""

import tempfile
import uuid
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django_tenants.test.cases import TenantTestCase

from academics.models import Arm, ClassLevel, Enrollment, Session, Student, Subject, Term
from assessment.models import TermResult, TermResultSummary
from assessment.report_cards import REPORT_CARD_TEMPLATE_VERSION
from assessment.services import publish_class_term_results, unpublish_class_term_results
from documents import storage
from documents.models import StoredDocument
from documents.services import REPORT_CARD_CHUNK, current_document, queue_report_cards
from documents.tasks import generate_report_cards

REPORT_CARD = StoredDocument.Kind.REPORT_CARD
DELAY = 'documents.tasks.generate_report_cards.delay'


class ReportCardFixture(TenantTestCase):
    """A JSS1 A class with two students who have result summaries."""

    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

        session = Session.objects.create(
            name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 31), is_active=True,
        )
        self.session = session
        self.term = Term.objects.create(
            session=session, name=Term.Name.FIRST, start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 18), is_active=True,
        )
        self.class_level = ClassLevel.objects.create(name='JSS1')
        self.arm = Arm.objects.create(class_level=self.class_level, name='A')
        self.subject = Subject.objects.create(name='Mathematics', code='MTH')
        self.students = [self._enroll(i) for i in range(2)]
        self.summaries = [
            TermResultSummary.objects.create(
                student=s, term=self.term, overall_average=Decimal('80.00'), class_position=i + 1,
            )
            for i, s in enumerate(self.students)
        ]
        for s in self.students:
            TermResult.objects.create(student=s, subject=self.subject, term=self.term, computed_score=Decimal('80'))

    def _enroll(self, i):
        student = Student.objects.create(
            first_name=f'Student{i}', last_name='Test', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=f'ADM-{i}', admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(
            student=student, class_level=self.class_level, arm=self.arm, session=self.session,
            term=self.term, status=Enrollment.Status.ACTIVE,
        )
        return student

    def _publish(self):
        return publish_class_term_results(
            class_level=self.class_level, arm=self.arm, term=self.term, allow_missing_marks=True,
        )

    def _unpublish(self):
        return unpublish_class_term_results(class_level=self.class_level, arm=self.arm, term=self.term)

    def _ids(self):
        return [str(s.pk) for s in self.summaries]

    def _publish_without_tasks(self):
        with mock.patch(DELAY), mock.patch('assessment.services._queue_result_published_notifications'):
            with self.captureOnCommitCallbacks(execute=True):
                self._publish()


class ReportCardGenerationTests(ReportCardFixture):

    # --- queueing ---------------------------------------------------------

    def test_publish_queues_generation_after_commit_before_notifications(self):
        order = []
        with mock.patch(DELAY, side_effect=lambda *a: order.append(('pdf', a))), \
                mock.patch(
                    'assessment.services._queue_result_published_notifications',
                    side_effect=lambda ids: order.append(('notify', ids)),
                ):
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                self._publish()
            self.assertEqual(order, [])  # nothing before commit
            for callback in callbacks:
                callback()
        self.assertEqual([kind for kind, _ in order], ['pdf', 'notify'])
        ids, schema = order[0][1]
        self.assertEqual(sorted(ids), sorted(self._ids()))
        self.assertEqual(schema, self.tenant.schema_name)

    def test_publishing_again_queues_nothing_new(self):
        with mock.patch(DELAY):
            with self.captureOnCommitCallbacks(execute=True):
                self._publish()
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self._publish()
        delay.assert_not_called()

    def test_ids_are_queued_in_chunks(self):
        ids = [uuid.uuid4() for _ in range(REPORT_CARD_CHUNK * 2 + 3)]
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(queue_report_cards(ids), len(ids))
        sizes = [len(call.args[0]) for call in delay.call_args_list]
        self.assertEqual(sizes, [REPORT_CARD_CHUNK, REPORT_CARD_CHUNK, 3])
        queued = [i for call in delay.call_args_list for i in call.args[0]]
        self.assertEqual(queued, [str(i) for i in ids])

    def test_a_broker_error_does_not_fail_the_publish(self):
        with mock.patch(DELAY, side_effect=ConnectionError('broker down')), \
                mock.patch('assessment.services._queue_result_published_notifications'):
            with self.captureOnCommitCallbacks(execute=True):
                result = self._publish()
        self.assertEqual(result['newly_published_count'], 2)

    # --- the task -----------------------------------------------------------

    def test_task_stores_one_current_card_per_student(self):
        self._publish_without_tasks()
        result = generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assertEqual(result.get(), 2)
        for summary in self.summaries:
            doc = current_document(REPORT_CARD, summary.pk, REPORT_CARD_TEMPLATE_VERSION)
            self.assertIsNotNone(doc)
            self.assertEqual((doc.student_id, doc.term_id, doc.version), (summary.student_id, self.term.pk, 1))
            prefix = f'{self.tenant.schema_name}/report-cards/{self.term.pk}/{summary.student_id}/v1-'
            self.assertTrue(doc.storage_key.startswith(prefix), doc.storage_key)
            self.assertTrue(storage.read_bytes(doc.storage_key).startswith(b'%PDF'))

    def test_running_again_with_unchanged_data_stores_nothing_new(self):
        self._publish_without_tasks()
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        result = generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assertEqual(result.get(), 0)
        self.assertEqual(StoredDocument.objects.count(), 2)

    def test_a_summary_unpublished_before_the_task_runs_is_skipped(self):
        self._publish_without_tasks()
        TermResultSummary.objects.filter(pk=self.summaries[0].pk).update(is_published=False)
        result = generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assertEqual(result.get(), 1)
        self.assertIsNone(current_document(REPORT_CARD, self.summaries[0].pk, REPORT_CARD_TEMPLATE_VERSION))

    def test_one_render_failure_does_not_stop_the_rest(self):
        self._publish_without_tasks()
        from assessment.report_cards import render_report_card_pdf as real_render

        def flaky(*, student, term):
            if student.pk == self.students[0].pk:
                raise ValueError('bad data')
            return real_render(student=student, term=term)

        with mock.patch('assessment.report_cards.render_report_card_pdf', side_effect=flaky), \
                self.assertLogs('documents.tasks', level='ERROR'):
            result = generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assertEqual(result.get(), 1)
        self.assertIsNotNone(current_document(REPORT_CARD, self.summaries[1].pk, REPORT_CARD_TEMPLATE_VERSION))

    def test_a_storage_failure_retries_only_the_failed_students(self):
        self._publish_without_tasks()
        from documents.services import store_document as real_store

        def flaky(**kwargs):
            if kwargs['object_id'] == self.summaries[0].pk:
                raise OSError('R2 timeout')
            return real_store(**kwargs)

        with mock.patch('documents.services.store_document', side_effect=flaky), \
                mock.patch.object(generate_report_cards, 'retry', side_effect=RuntimeError('retry')) as retry, \
                self.assertLogs('documents.tasks', level='ERROR'):
            result = generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        self.assertTrue(result.failed())
        self.assertEqual(retry.call_args.kwargs['args'], ([str(self.summaries[0].pk)], self.tenant.schema_name))
        self.assertIsNotNone(current_document(REPORT_CARD, self.summaries[1].pk, REPORT_CARD_TEMPLATE_VERSION))

    # --- unpublish ----------------------------------------------------------

    def test_unpublish_discards_cards_and_republish_regenerates(self):
        self._publish_without_tasks()
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        old_keys = list(StoredDocument.objects.values_list('storage_key', flat=True))

        with mock.patch('documents.tasks.delete_objects.delay') as delete:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self._unpublish()['unpublished_count'], 2)
        self.assertFalse(StoredDocument.objects.filter(is_current=True).exists())
        keys, schema = delete.call_args.args
        self.assertEqual(sorted(keys), sorted(old_keys))
        self.assertEqual(schema, self.tenant.schema_name)

        with mock.patch(DELAY) as delay, mock.patch('assessment.services._queue_result_published_notifications'):
            with self.captureOnCommitCallbacks(execute=True):
                self._publish()
        self.assertEqual(sorted(delay.call_args.args[0]), sorted(self._ids()))
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))
        for summary in self.summaries:
            doc = current_document(REPORT_CARD, summary.pk, REPORT_CARD_TEMPLATE_VERSION)
            self.assertEqual(doc.version, 2)
            self.assertNotIn(doc.storage_key, old_keys)  # a late delete can't hit it
