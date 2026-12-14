"""Issued transcripts are stored as records of what was issued."""

import tempfile
from unittest import mock

from django.test import override_settings

from assessment.models import IssuedTranscript
from assessment.test_transcripts import BASE, TranscriptFixture
from assessment.transcripts import TRANSCRIPT_TEMPLATE_VERSION, render_transcript_pdf
from documents import storage
from documents.models import StoredDocument
from documents.services import current_document
from documents.tasks import store_transcript

TRANSCRIPT = StoredDocument.Kind.TRANSCRIPT
DELAY = 'documents.tasks.store_transcript.delay'
RENDER = 'assessment.transcripts.render_transcript_pdf'


class TranscriptStorageTests(TranscriptFixture):
    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def _issue(self):
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.as_user(self.admin).post(
                    f'{BASE}/issue/', {'student': str(self.child.pk)}, format='json',
                )
        self.assertEqual(response.status_code, 201, response.data)
        self.queued = delay
        return IssuedTranscript.objects.get(pk=response.data['id'])

    def _store(self, issued):
        return store_transcript.apply(args=(str(issued.pk), self.tenant.schema_name)).get()

    def _current(self, issued):
        return current_document(TRANSCRIPT, issued.pk, TRANSCRIPT_TEMPLATE_VERSION)

    def _download(self, user, issued):
        return self.as_user(user).get(f'{BASE}/issued/{issued.pk}/pdf/')

    def test_issuing_queues_one_store_after_commit(self):
        issued = self._issue()
        self.queued.assert_called_once_with(str(issued.pk), self.tenant.schema_name)

    def test_the_task_stores_the_transcript_rendered_from_its_frozen_data(self):
        issued = self._issue()
        self.assertEqual(self._store(issued), 1)
        doc = self._current(issued)
        self.assertTrue(doc.storage_key.startswith(f'{self.tenant.schema_name}/transcripts/{issued.pk}/v1-'))
        self.assertEqual(doc.student_id, self.child.pk)
        expected = render_transcript_pdf(data=issued.data, code=issued.code, issued_at=issued.issued_at)
        self.assertEqual(storage.read_bytes(doc.storage_key), expected)
        self.assertEqual(self._store(issued), 1)  # same bytes: no new version

    def test_parent_and_admin_downloads_serve_the_stored_copy_without_rendering(self):
        issued = self._issue()
        self._store(issued)
        stored = storage.read_bytes(self._current(issued).storage_key)
        with mock.patch(RENDER) as render:
            parent = self._download(self.parent, issued)
            admin = self._download(self.admin, issued)
        render.assert_not_called()
        for response in (parent, admin):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, stored)
            self.assertIn('transcript-TR-1-KWE-', response['Content-Disposition'])
            self.assertEqual(response['Cache-Control'], 'no-store')

    def test_a_missing_copy_is_rendered_and_stored_on_download(self):
        issued = self._issue()
        response = self._download(self.parent, issued)
        self.assertEqual(response.status_code, 200)
        doc = self._current(issued)
        self.assertEqual((doc.version, doc.created_by), (1, self.parent))
        self.assertEqual(storage.read_bytes(doc.storage_key), response.content)

    def test_other_parents_and_bursars_are_refused_before_any_storage_read(self):
        issued = self._issue()
        self._store(issued)
        with mock.patch('assessment.transcripts.render_transcript_pdf') as render, \
                mock.patch('documents.storage.read_bytes') as read:
            self.assertEqual(self._download(self.other_parent, issued).status_code, 404)
            self.assertEqual(self._download(self.bursar, issued).status_code, 403)
        render.assert_not_called()
        read.assert_not_called()

    def test_a_revoked_transcript_is_rendered_live_and_the_issued_copy_kept(self):
        issued = self._issue()
        self._store(issued)
        doc = self._current(issued)
        original = storage.read_bytes(doc.storage_key)
        revoked = self.as_user(self.admin).post(
            f'{BASE}/issued/{issued.pk}/revoke/', {'reason': 'Typo'}, format='json',
        )
        self.assertEqual(revoked.status_code, 200)
        issued.refresh_from_db()
        response = self._download(self.admin, issued)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content,
            render_transcript_pdf(data=issued.data, code=issued.code, issued_at=issued.issued_at, revoked=True),
        )
        self.assertNotEqual(response.content, original)
        self.assertEqual(StoredDocument.objects.filter(kind=TRANSCRIPT).count(), 1)  # nothing new stored
        self.assertEqual(storage.read_bytes(self._current(issued).storage_key), original)

    def test_revoked_before_the_task_ran_still_stores_the_issued_copy(self):
        issued = self._issue()
        self.as_user(self.admin).post(f'{BASE}/issued/{issued.pk}/revoke/', {'reason': 'Typo'}, format='json')
        self.assertEqual(self._store(issued), 1)
        stored = storage.read_bytes(self._current(issued).storage_key)
        self.assertEqual(stored, render_transcript_pdf(data=issued.data, code=issued.code, issued_at=issued.issued_at))

    def test_previews_are_never_stored(self):
        response = self.as_user(self.admin).get(f'{BASE}/preview/{self.child.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(StoredDocument.objects.exists())

    def test_verify_still_works_without_login(self):
        issued = self._issue()
        self._store(issued)
        response = self.anon().get(f'{BASE}/verify/{issued.code}/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['valid'])
