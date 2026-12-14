"""Stored documents: tenant-safe keys, versioning, discard and serving."""

import hashlib
import tempfile
import uuid
from pathlib import Path
from pathlib import Path
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import get_public_schema_name, schema_context

from documents import storage
from documents.models import StoredDocument
from documents.services import (
    current_document,
    discard_current,
    store_document,
    stored_pdf_response,
)
from documents.tasks import delete_objects

REPORT_CARD = StoredDocument.Kind.REPORT_CARD
RECEIPT = StoredDocument.Kind.RECEIPT


class StorageTestCase(TenantTestCase):
    """Each test writes into its own empty MEDIA_ROOT."""

    def setUp(self):
        super().setUp()
        self._media = tempfile.TemporaryDirectory()
        self.addCleanup(self._media.cleanup)
        media = override_settings(MEDIA_ROOT=self._media.name)
        media.enable()
        self.addCleanup(media.disable)
        self.schema = self.tenant.schema_name

    def media_path(self, key):
        return Path(self._media.name) / key


class TenantKeyTests(StorageTestCase):
    def test_key_starts_with_the_active_schema(self):
        term_id, student_id = uuid.uuid4(), uuid.uuid4()
        key = storage.tenant_key('report-cards', term_id, student_id, 'abc.pdf')
        self.assertEqual(key, f'{self.schema}/report-cards/{term_id}/{student_id}/abc.pdf')

    def test_refuses_the_public_schema(self):
        with schema_context(get_public_schema_name()):
            with self.assertRaises(storage.StorageKeyError):
                storage.tenant_key('branding', 'logo.png')

    def test_refuses_path_tricks(self):
        for parts in [
            (),
            ('',),
            ('/etc', 'passwd'),
            ('..', 'other_school', 'x.pdf'),
            ('receipts', 'a/../b.pdf'),
            ('receipts', 'a//b.pdf'),
            ('receipts', './b.pdf'),
            ('receipts', 'a\\b.pdf'),
        ]:
            with self.subTest(parts=parts), self.assertRaises(storage.StorageKeyError):
                storage.tenant_key(*parts)

    def test_two_schools_get_different_keys_for_the_same_logical_file(self):
        mine = storage.tenant_key('branding', 'logo.png')
        with schema_context('other_school'):
            theirs = storage.tenant_key('branding', 'logo.png')
        self.assertNotEqual(mine, theirs)
        self.assertTrue(theirs.startswith('other_school/'))

    def test_another_school_cannot_read_or_delete_this_schools_key(self):
        key = storage.save_bytes(storage.tenant_key('branding', 'logo.png'), b'png', 'image/png')
        with schema_context('other_school'):
            with self.assertRaises(storage.StorageKeyError):
                storage.read_bytes(key)
            with self.assertRaises(storage.StorageKeyError):
                storage.delete(key)
            with self.assertRaises(storage.StorageKeyError):
                storage.exists(key)
        self.assertEqual(storage.read_bytes(key), b'png')

    def test_save_read_exists_delete_round_trip(self):
        key = storage.save_bytes(storage.tenant_key('transcripts', 'x.pdf'), b'%PDF-1', 'application/pdf')
        self.assertTrue(self.media_path(key).is_file())
        self.assertTrue(storage.exists(key))
        self.assertEqual(storage.read_bytes(key), b'%PDF-1')
        storage.delete(key)
        self.assertFalse(storage.exists(key))
        storage.delete(key)  # already gone: no error


class StoreDocumentTests(StorageTestCase):
    def _store(self, object_id, data=b'%PDF-a', template_version='1', **kwargs):
        kwargs.setdefault('key_parts', ('report-cards', object_id, f'{hashlib.sha256(data).hexdigest()[:16]}.pdf'))
        return store_document(
            kind=REPORT_CARD, object_id=object_id, data=data, template_version=template_version, **kwargs,
        )

    def test_first_store_is_version_one_and_current(self):
        object_id = uuid.uuid4()
        doc = self._store(object_id)
        self.assertEqual((doc.version, doc.is_current), (1, True))
        self.assertEqual(doc.sha256, hashlib.sha256(b'%PDF-a').hexdigest())
        self.assertEqual(doc.size_bytes, 6)
        self.assertTrue(doc.storage_key.startswith(f'{self.schema}/report-cards/{object_id}/'))
        self.assertEqual(storage.read_bytes(doc.storage_key), b'%PDF-a')

    def test_storing_again_adds_a_version_and_keeps_the_old_row(self):
        object_id = uuid.uuid4()
        first = self._store(object_id, data=b'%PDF-a')
        second = self._store(object_id, data=b'%PDF-b')
        first.refresh_from_db()
        self.assertEqual(second.version, 2)
        self.assertTrue(second.is_current)
        self.assertFalse(first.is_current)
        self.assertEqual(StoredDocument.objects.filter(object_id=object_id).count(), 2)
        self.assertTrue(storage.exists(first.storage_key))  # history stays readable

    def test_callable_key_parts_receive_the_new_version(self):
        payment_id = uuid.uuid4()

        def receipt_key(version):
            return ('receipts', payment_id, f'v{version}.pdf')

        for expected in (1, 2):
            doc = store_document(
                kind=RECEIPT, object_id=payment_id, data=b'%PDF', key_parts=receipt_key, template_version='1',
            )
            self.assertRegex(doc.storage_key, rf'^{self.schema}/receipts/{payment_id}/v{expected}-[0-9a-f]{{12}}\.pdf$')

    def test_versions_continue_after_a_discard(self):
        object_id = uuid.uuid4()
        self._store(object_id)
        with mock.patch('documents.tasks.delete_objects.delay'):
            discard_current(REPORT_CARD, [object_id])
        again = self._store(object_id, data=b'%PDF-new')
        self.assertEqual(again.version, 2)

    def test_concurrent_writer_wins_and_the_loser_object_is_removed(self):
        # Another worker's row is current; our insert then hits a unique
        # constraint. Our savepoint rolls back (the winner stays current),
        # the object we wrote is deleted and the winner is returned.
        object_id = uuid.uuid4()
        winner = StoredDocument.objects.create(
            kind=REPORT_CARD, object_id=object_id, version=1, storage_key='winner', sha256='0' * 64,
            size_bytes=1, template_version='1', is_current=True,
        )
        written = []
        real_save = storage.save_bytes

        def save_and_track(key, data, content_type):
            written.append(real_save(key, data, content_type))
            return written[-1]

        with mock.patch('documents.services.storage.save_bytes', side_effect=save_and_track), \
                mock.patch.object(StoredDocument.objects, 'create', side_effect=IntegrityError):
            doc = self._store(object_id)
        self.assertEqual(doc, winner)
        winner.refresh_from_db()
        self.assertTrue(winner.is_current)
        self.assertEqual(len(written), 1)
        self.assertFalse(storage.exists(written[0]))  # our orphan was deleted

    def test_losing_a_race_never_deletes_the_winners_file(self):
        # R2 has no "create only if absent" here: two writers that both saw
        # the name free both write to it. Staging lost a receipt this way
        # (2026-12-14): the PDF task and the receipt email both stored v1.
        object_id = uuid.uuid4()
        key_parts = ('receipts', object_id, 'v1.pdf')
        winner = self._store(object_id, key_parts=key_parts)

        def overwrite(key, data, content_type):
            path = Path(storage.default_storage.path(key))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return key

        with mock.patch('documents.services.storage.save_bytes', side_effect=overwrite), \
                mock.patch.object(StoredDocument.objects, 'create', side_effect=IntegrityError):
            self.assertEqual(self._store(object_id, key_parts=key_parts), winner)
        self.assertEqual(storage.read_bytes(winner.storage_key), b'%PDF-a')

    def test_one_current_row_per_object_is_enforced_by_the_database(self):
        object_id = uuid.uuid4()
        self._store(object_id)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StoredDocument.objects.create(
                kind=REPORT_CARD, object_id=object_id, version=9, storage_key='k', sha256='0' * 64,
                size_bytes=1, template_version='1', is_current=True,
            )
        # A non-current row for the same object is fine.
        StoredDocument.objects.create(
            kind=REPORT_CARD, object_id=object_id, version=10, storage_key='k', sha256='0' * 64,
            size_bytes=1, template_version='1', is_current=False,
        )
        # The same object id under another kind is independent.
        StoredDocument.objects.create(
            kind=RECEIPT, object_id=object_id, version=1, storage_key='k', sha256='0' * 64,
            size_bytes=1, template_version='1', is_current=True,
        )


class CurrentDocumentTests(StorageTestCase):
    def test_returns_the_current_row_for_the_same_template_version(self):
        object_id = uuid.uuid4()
        doc = store_document(
            kind=REPORT_CARD, object_id=object_id, data=b'%PDF', key_parts=('report-cards', 'a.pdf'),
            template_version='1',
        )
        self.assertEqual(current_document(REPORT_CARD, object_id, '1'), doc)

    def test_an_older_template_version_counts_as_missing(self):
        object_id = uuid.uuid4()
        store_document(
            kind=REPORT_CARD, object_id=object_id, data=b'%PDF', key_parts=('report-cards', 'a.pdf'),
            template_version='1',
        )
        self.assertIsNone(current_document(REPORT_CARD, object_id, '2'))

    def test_missing_or_other_kind_is_none(self):
        object_id = uuid.uuid4()
        self.assertIsNone(current_document(REPORT_CARD, object_id, '1'))
        store_document(
            kind=RECEIPT, object_id=object_id, data=b'%PDF', key_parts=('receipts', 'v1.pdf'),
            template_version='1',
        )
        self.assertIsNone(current_document(REPORT_CARD, object_id, '1'))


class DiscardTests(StorageTestCase):
    def test_discard_marks_not_current_and_deletes_after_commit(self):
        ids = [uuid.uuid4(), uuid.uuid4()]
        docs = [
            store_document(
                kind=REPORT_CARD, object_id=i, data=b'%PDF', key_parts=('report-cards', f'{i}.pdf'),
                template_version='1',
            )
            for i in ids
        ]
        with mock.patch('documents.tasks.delete_objects.delay') as delay:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                count = discard_current(REPORT_CARD, ids)
            delay.assert_not_called()  # nothing is deleted before commit
            for callback in callbacks:
                callback()
        self.assertEqual(count, 2)
        self.assertFalse(StoredDocument.objects.filter(object_id__in=ids, is_current=True).exists())
        delay.assert_called_once()
        keys, schema = delay.call_args.args
        self.assertEqual(sorted(keys), sorted(d.storage_key for d in docs))
        self.assertEqual(schema, self.schema)

    def test_discarding_nothing_enqueues_nothing(self):
        with mock.patch('documents.tasks.delete_objects.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(discard_current(REPORT_CARD, [uuid.uuid4()]), 0)
        delay.assert_not_called()

    def test_delete_task_removes_objects_and_refuses_other_schools(self):
        key = storage.save_bytes(storage.tenant_key('report-cards', 'a.pdf'), b'%PDF', 'application/pdf')
        result = delete_objects.apply(args=([key, 'other_school/report-cards/b.pdf'], self.schema))
        self.assertTrue(result.successful())
        self.assertFalse(storage.exists(key))

    def test_documents_tasks_are_routed_to_the_pdf_queue(self):
        from config.celery import app

        route = app.amqp.router.route({}, 'documents.delete_objects')
        self.assertEqual(route['queue'].name, 'pdf')
        route = app.amqp.router.route({}, 'communications.tasks.send_notification')
        self.assertEqual(route['queue'].name, 'default')


class StoredPdfResponseTests(StorageTestCase):
    def test_streams_stored_bytes_with_download_headers(self):
        doc = store_document(
            kind=RECEIPT, object_id=uuid.uuid4(), data=b'%PDF-receipt', key_parts=('receipts', 'v1.pdf'),
            template_version='1',
        )
        response = stored_pdf_response(doc, 'receipt.pdf')
        self.assertEqual(response.content, b'%PDF-receipt')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['Content-Disposition'], 'attachment; filename="receipt.pdf"')
        self.assertEqual(response['Content-Length'], str(len(b'%PDF-receipt')))
        self.assertNotIn('Cache-Control', response)
        self.assertEqual(stored_pdf_response(doc, 'r.pdf', no_store=True)['Cache-Control'], 'no-store')
