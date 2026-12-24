"""
Celery tasks for stored documents. Every ``documents.*`` task is routed to
the ``pdf`` queue (``CELERY_TASK_ROUTES``), so PDF work never delays
notifications on ``default``.

Tasks take ``(<id(s)>, schema_name)`` and run inside ``schema_context``,
like ``communications.tasks``.
"""

import logging

from celery import shared_task
from django_tenants.utils import schema_context

from config import analytics
from documents import storage
from documents.models import StoredDocument

logger = logging.getLogger(__name__)


@shared_task(
    name='documents.delete_objects',
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=3,
)
def delete_objects(self, keys, schema_name):
    """Delete stored objects (discarded documents). Missing ones are fine.

    Keys outside ``schema_name`` are refused by ``documents.storage``.
    Storage errors retry with backoff; the rest of the batch still runs.
    """
    failed = []
    with schema_context(schema_name):
        for key in keys:
            try:
                storage.delete(key)
            except storage.StorageKeyError:
                logger.error('Refusing to delete %r outside schema %s', key, schema_name)
            except Exception:
                logger.exception('Could not delete stored object %r', key)
                failed.append(key)
    if failed:
        raise self.retry(args=(failed, schema_name), countdown=30 * 2 ** self.request.retries)
    return len(keys)


@shared_task(name='documents.delete_school_files', bind=True, acks_late=True, max_retries=5)
def delete_school_files(self, audit_id):
    """
    Delete the files of a deleted school, then mark its audit entry done.

    The nightly clean-up queues this again for any entry still not done.
    """
    from django_tenants.utils import get_public_schema_name

    from platform_admin.models import PlatformAuditLog

    with schema_context(get_public_schema_name()):
        entry = PlatformAuditLog.objects.get(pk=audit_id, action=PlatformAuditLog.Action.DELETED)
        try:
            count = storage.delete_school_files(entry.schema_name)
        except storage.StorageKeyError:
            logger.exception('Files of deleted school %s were not deleted', entry.schema_name)
            return None
        except Exception as exc:
            raise self.retry(exc=exc, countdown=60 * 2 ** self.request.retries)
        entry.details = {**entry.details, 'files': 'deleted', 'file_count': str(count)}
        entry.save(update_fields=['details'])
        return count


GENERATE_MAX_RETRIES = 3


@shared_task(
    name='documents.generate_report_cards',
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=GENERATE_MAX_RETRIES,
)
def generate_report_cards(self, summary_ids, schema_name):
    """Render and store the report card of each published summary.

    Summaries unpublished since they were queued are skipped. A card whose
    current stored copy already has the same bytes is left alone. One
    student's failure doesn't stop the rest: a render error is logged and
    skipped (the download falls back to a live render), a storage error is
    retried with backoff for just the students that failed.
    """
    from assessment.models import TermResultSummary
    from assessment.report_cards import render_report_card_pdf
    from documents.services import store_report_card

    stored = 0
    failed = []
    render_failed = 0
    with schema_context(schema_name):
        summaries = (
            TermResultSummary.objects.filter(pk__in=summary_ids, is_published=True)
            .select_related('student', 'term', 'term__session')
            .order_by('pk')
        )
        for summary in summaries:
            try:
                pdf = render_report_card_pdf(student=summary.student, term=summary.term)
            except Exception:
                logger.exception('Could not render report card for summary %s', summary.pk)
                render_failed += 1
                continue
            try:
                _doc, created = store_report_card(summary, pdf)
            except Exception:
                logger.exception('Could not store report card for summary %s', summary.pk)
                failed.append(str(summary.pk))
            else:
                stored += created
        retrying = bool(failed) and self.request.retries < self.max_retries
        # One event per attempt. A storage failure counts only when the task
        # gives up on it, so the counts add up across retries.
        failed_count = render_failed + (0 if retrying else len(failed))
        if stored or failed_count:
            analytics.capture(
                'report_card_generated',
                distinct_id=analytics.SCHOOL,
                properties={'count': stored, 'failed_count': failed_count},
            )
    if failed:
        if not retrying:
            logger.error('Gave up storing report cards for summaries %s in %s', failed, schema_name)
        else:
            raise self.retry(args=(failed, schema_name), countdown=30 * 2 ** self.request.retries)
    return stored


@shared_task(
    name='documents.store_receipt',
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=GENERATE_MAX_RETRIES,
)
def store_receipt(self, payment_id, schema_name):
    """Render and store a payment's receipt (v1 on issue, v2 on reversal).

    Rendered from the payment's state when the task runs, so a reversal
    stores the REVERSED stamp. A storage error retries with backoff; a
    render error is logged (downloads fall back to a live render).
    """
    from documents.services import store_receipt_pdf
    from finance.models import Payment
    from finance.receipts import receipt_payment_queryset, render_receipt_pdf

    with schema_context(schema_name):
        try:
            payment = receipt_payment_queryset().get(pk=payment_id)
        except Payment.DoesNotExist:
            logger.warning('No receipt to store for payment %s in %s', payment_id, schema_name)
            return None
        try:
            pdf = render_receipt_pdf(payment)
        except Exception:
            logger.exception('Could not render receipt for payment %s', payment_id)
            return None
        try:
            doc, _created = store_receipt_pdf(payment, pdf)
        except Exception as exc:
            if self.request.retries >= self.max_retries:
                logger.exception('Gave up storing receipt for payment %s in %s', payment_id, schema_name)
                return None
            logger.warning('Could not store receipt for payment %s; retrying', payment_id)
            raise self.retry(exc=exc, countdown=30 * 2 ** self.request.retries)
        return doc.version


@shared_task(
    name='documents.store_transcript',
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=GENERATE_MAX_RETRIES,
)
def store_transcript(self, issued_id, schema_name):
    """Render an issued transcript from its frozen data and store it.

    Stores the transcript as issued (no REVOKED stamp) even if it was
    revoked before this ran: the stored file is the record of what was
    issued; downloads of a revoked one are rendered live with the stamp.
    A storage error retries with backoff; a render error is logged.
    """
    from assessment.models import IssuedTranscript
    from assessment.transcripts import render_transcript_pdf
    from documents.services import store_transcript_pdf

    with schema_context(schema_name):
        issued = IssuedTranscript.objects.filter(pk=issued_id).first()
        if issued is None:
            return None
        try:
            pdf = render_transcript_pdf(data=issued.data, code=issued.code, issued_at=issued.issued_at)
        except Exception:
            logger.exception('Could not render transcript %s', issued_id)
            return None
        try:
            doc, _created = store_transcript_pdf(issued, pdf)
        except Exception as exc:
            if self.request.retries >= self.max_retries:
                logger.exception('Gave up storing transcript %s in %s', issued_id, schema_name)
                return None
            logger.warning('Could not store transcript %s; retrying', issued_id)
            raise self.retry(exc=exc, countdown=30 * 2 ** self.request.retries)
        return doc.version
