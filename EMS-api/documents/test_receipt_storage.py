"""Receipts are deterministic and stored as records when issued."""

import tempfile
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from communications.email_service import EmailNotificationService
from documents import storage
from documents.models import StoredDocument
from documents.services import current_document
from documents.tasks import store_receipt
from finance.receipts import RECEIPT_TEMPLATE_VERSION, receipt_payment_queryset, render_receipt_pdf
from finance.tests import FinanceInvoicingTestCase

RECEIPT = StoredDocument.Kind.RECEIPT
DELAY = 'documents.tasks.store_receipt.delay'
RENDER = 'finance.receipts.render_receipt_pdf'


class ReceiptStorageTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from finance.models import Invoice

        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

        self._make_fees()
        self._generate(self.admin)
        self.invoice = Invoice.objects.get(student=self.students[0])

    def _manual(self, amount='50000.00'):
        from finance.models import Payment

        self.api.force_authenticate(user=self.bursar)
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.api.post(
                    '/api/finance/payments/manual/',
                    {
                        'invoice': str(self.invoice.id), 'amount': amount, 'method': 'cash',
                        'reference': f'CASH-{amount}-{timezone.now().timestamp()}',
                    },
                    format='json',
                )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.queued = delay
        return Payment.objects.get(pk=response.data['payment_id'])

    def _full(self, payment):
        return receipt_payment_queryset().get(pk=payment.pk)

    def _store(self, payment):
        return store_receipt.apply(args=(str(payment.pk), self.tenant.schema_name)).get()

    def _current(self, payment):
        return current_document(RECEIPT, payment.pk, RECEIPT_TEMPLATE_VERSION)

    def _reverse(self, payment):
        self.api.force_authenticate(user=self.admin)
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.api.post(
                    f'/api/finance/payments/{payment.id}/reverse/', {'reason': 'Wrong child.'}, format='json',
                )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return delay

    def test_rendering_the_same_payment_twice_gives_identical_bytes(self):
        payment = self._full(self._manual())
        self.assertIsNotNone(payment.receipt_issued_at)
        self.assertEqual(render_receipt_pdf(payment), render_receipt_pdf(payment))

    def test_issuing_queues_storage_once_and_later_saves_do_not(self):
        payment = self._manual()
        self.queued.assert_called_once_with(str(payment.pk), self.tenant.schema_name)
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                payment.notes = 'slip 42'
                payment.save(update_fields=['notes'])
        delay.assert_not_called()

    def test_the_task_stores_v1_under_the_schools_receipts_prefix(self):
        payment = self._manual()
        self.assertEqual(self._store(payment), 1)
        doc = self._current(payment)
        self.assertTrue(doc.storage_key.startswith(f'{self.tenant.schema_name}/receipts/{payment.pk}/v1-'))
        self.assertEqual((doc.student_id, doc.term_id), (self.invoice.student_id, self.invoice.term_id))
        self.assertEqual(storage.read_bytes(doc.storage_key), render_receipt_pdf(self._full(payment)))

    def test_reversal_stores_v2_and_keeps_v1(self):
        payment = self._manual()
        self._store(payment)
        v1 = self._current(payment)
        delay = self._reverse(payment)
        delay.assert_called_once_with(str(payment.pk), self.tenant.schema_name)
        self.assertEqual(self._store(payment), 2)
        v1.refresh_from_db()
        v2 = self._current(payment)
        self.assertFalse(v1.is_current)
        self.assertTrue(storage.exists(v1.storage_key))
        self.assertTrue(v2.storage_key.startswith(f'{self.tenant.schema_name}/receipts/{payment.pk}/v2-'))
        self.assertNotEqual(v1.sha256, v2.sha256)

    def test_staff_and_parent_downloads_serve_the_stored_copy_without_rendering(self):
        payment = self._manual()
        self._store(payment)
        stored = storage.read_bytes(self._current(payment).storage_key)
        with mock.patch(RENDER) as render:
            self.api.force_authenticate(user=self.bursar)
            staff = self.api.get(f'/api/finance/payments/{payment.id}/receipt/')
            self.api.force_authenticate(user=self.parent)
            parent = self.api.get(f'/api/finance/my-payments/{payment.id}/receipt/')
        render.assert_not_called()
        for response in (staff, parent):
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.content, stored)
            self.assertEqual(
                response['Content-Disposition'], f'attachment; filename="receipt-{payment.receipt_number}.pdf"',
            )
            self.assertEqual(response['Content-Length'], str(len(stored)))

    def test_data_changed_after_issue_does_not_change_the_stored_receipt(self):
        payment = self._manual()
        self._store(payment)
        stored = storage.read_bytes(self._current(payment).storage_key)
        student = self.invoice.student
        student.first_name = 'Renamed'
        student.save(update_fields=['first_name'])
        self.assertNotEqual(render_receipt_pdf(self._full(payment)), stored)  # a re-render would differ
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(self.api.get(f'/api/finance/payments/{payment.id}/receipt/').content, stored)

    def test_a_missing_receipt_is_rendered_and_stored_on_download(self):
        payment = self._manual()
        self.api.force_authenticate(user=self.parent)
        response = self.api.get(f'/api/finance/my-payments/{payment.id}/receipt/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        doc = self._current(payment)
        self.assertEqual((doc.version, doc.created_by), (1, self.parent))
        self.assertEqual(storage.read_bytes(doc.storage_key), response.content)
        self.assertEqual(self._store(payment), 1)  # the task then finds identical bytes

    def test_a_lost_file_is_put_back_on_the_next_download(self):
        payment = self._manual()
        self._store(payment)
        doc = self._current(payment)
        stored = storage.read_bytes(doc.storage_key)
        storage.delete(doc.storage_key)
        self.api.force_authenticate(user=self.bursar)
        url = f'/api/finance/payments/{payment.id}/receipt/'
        with self.assertLogs('finance.receipts', level='ERROR') as logs:
            response = self.api.get(url)
        self.assertEqual((response.status_code, response.content), (status.HTTP_200_OK, stored))
        self.assertEqual(len(logs.records), 1)
        restored = self._current(payment)
        self.assertEqual((restored.pk, restored.version), (doc.pk, 1))  # same bytes, same version
        self.assertEqual(storage.read_bytes(restored.storage_key), stored)
        with self.assertNoLogs('finance.receipts', level='ERROR'):
            self.assertEqual(self.api.get(url).content, stored)

    def test_a_reversed_payment_never_serves_the_pre_reversal_copy(self):
        payment = self._manual()
        self._store(payment)
        v1 = self._current(payment)
        self._reverse(payment)  # store task mocked: not run yet
        self.api.force_authenticate(user=self.bursar)
        response = self.api.get(f'/api/finance/payments/{payment.id}/receipt/')
        self.assertNotEqual(response.content, storage.read_bytes(v1.storage_key))
        v2 = self._current(payment)
        self.assertEqual(v2.version, 2)
        self.assertEqual(storage.read_bytes(v2.storage_key), response.content)

    def test_the_emailed_receipt_is_the_stored_file(self):
        payment = self._manual()
        self._store(payment)
        stored = storage.read_bytes(self._current(payment).storage_key)
        with mock.patch(RENDER) as render:
            rendered = EmailNotificationService().render_payment_confirmed(self._full(payment), self.parent)
        render.assert_not_called()
        self.assertEqual(len(rendered.attachments), 1)
        filename, content, mimetype = rendered.attachments[0]
        self.assertEqual((filename, mimetype), (f'receipt-{payment.receipt_number}.pdf', 'application/pdf'))
        self.assertEqual(content, stored)

    def test_a_storage_error_retries_the_task(self):
        payment = self._manual()
        with mock.patch('documents.services.storage.save_bytes', side_effect=OSError('R2 down')), \
                mock.patch.object(store_receipt, 'retry', side_effect=RuntimeError('retry')) as retry:
            result = store_receipt.apply(args=(str(payment.pk), self.tenant.schema_name))
        self.assertTrue(result.failed())
        retry.assert_called_once()
        self.assertIsNone(self._current(payment))
