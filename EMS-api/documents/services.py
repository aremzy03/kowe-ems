"""
Stored documents: look up, store, discard and serve.

Callers never touch storage keys or ``default_storage`` directly; they go
through these functions (and ``documents.storage`` underneath).
"""

import hashlib
import logging
import uuid
from collections.abc import Callable, Iterable, Sequence

from django.db import IntegrityError, connection, transaction
from django.db.models import Max
from django.http import HttpResponse

from documents import storage
from documents.models import StoredDocument

logger = logging.getLogger(__name__)

PDF = 'application/pdf'

# Students per generate_report_cards task: small enough that a retry or a
# worker restart redoes little work, large enough to keep queue overhead low.
REPORT_CARD_CHUNK = 25

# Files per delete_objects task.
DELETE_CHUNK = 500

KeyParts = Sequence | Callable[[int], Sequence]


def current_document(kind, object_id, template_version) -> StoredDocument | None:
    """The current stored document, or None if missing or made from an older template."""
    doc = StoredDocument.objects.filter(kind=kind, object_id=object_id, is_current=True).first()
    if doc is None or doc.template_version != template_version:
        return None
    return doc


def _unique_key(key_parts: KeyParts, version: int) -> str:
    """``key_parts`` as a key no other write uses: ``v1.pdf`` -> ``v1-3f9c2ab17d04.pdf``.

    Two writers can pick the same version at once (the PDF task and the
    receipt email do), and the loser deletes what it wrote. With a shared
    name that deleted the winner's file.
    """
    *folders, name = key_parts(version) if callable(key_parts) else key_parts
    stem, dot, extension = str(name).rpartition('.')
    token = uuid.uuid4().hex[:12]
    return storage.tenant_key(*folders, f'{stem}-{token}.{extension}' if dot else f'{name}-{token}')


def store_document(
    *,
    kind,
    object_id,
    data: bytes,
    key_parts: KeyParts,
    template_version: str,
    student=None,
    term=None,
    student_id=None,
    term_id=None,
    created_by=None,
    content_type: str = PDF,
) -> StoredDocument:
    """Write ``data`` and record it as the new current version.

    ``key_parts`` is the tuple passed to ``storage.tenant_key``, or a
    callable that takes the new version number and returns it (receipts use
    ``v{n}.pdf``). A random token is added to the file name, so every write
    has its own object. The previous current row is kept as history.

    If a concurrent writer stores the same (kind, object_id) first, the
    object written here is deleted and the winner's row is returned.
    """
    sha = hashlib.sha256(data).hexdigest()
    rows = StoredDocument.objects.filter(kind=kind, object_id=object_id)
    try:
        with transaction.atomic():
            # Locks the current row on Postgres so concurrent writers queue
            # here; the unique constraints catch the first-write race.
            previous = rows.select_for_update().filter(is_current=True).first()
            version = (rows.aggregate(top=Max('version'))['top'] or 0) + 1
            key = storage.save_bytes(_unique_key(key_parts, version), data, content_type)
            try:
                if previous is not None:
                    previous.is_current = False
                    previous.save(update_fields=['is_current'])
                return StoredDocument.objects.create(
                    kind=kind,
                    object_id=object_id,
                    student_id=student.pk if student is not None else student_id,
                    term_id=term.pk if term is not None else term_id,
                    version=version,
                    storage_key=key,
                    sha256=sha,
                    size_bytes=len(data),
                    template_version=template_version,
                    is_current=True,
                    created_by=created_by,
                )
            except Exception:
                storage.delete(key)
                raise
    except IntegrityError:
        winner = rows.filter(is_current=True).first()
        if winner is None:
            raise
        return winner


def discard_current(kind, object_ids: Iterable) -> int:
    """Mark the current documents of these objects as not current and
    delete their files after commit. Returns how many were discarded."""
    docs = StoredDocument.objects.filter(kind=kind, object_id__in=list(object_ids), is_current=True)
    keys = list(docs.values_list('storage_key', flat=True))
    if not keys:
        return 0
    count = docs.update(is_current=False)
    schema_name = connection.schema_name

    def _enqueue():
        from documents.tasks import delete_objects

        delete_objects.delay(keys, schema_name)

    # robust: a broker error must not fail the caller's committed change;
    # an orphaned object only costs storage.
    transaction.on_commit(_enqueue, robust=True)
    return count


def delete_documents(docs) -> int:
    """Delete these documents for good: every version's row, and its file
    after commit. For erasing data; ``discard_current`` keeps the history."""
    keys = list(docs.values_list('storage_key', flat=True))
    if not keys:
        return 0
    docs.delete()
    schema_name = connection.schema_name

    def _enqueue():
        from documents.tasks import delete_objects

        for start in range(0, len(keys), DELETE_CHUNK):
            chunk = keys[start:start + DELETE_CHUNK]
            try:
                delete_objects.delay(chunk, schema_name)
            except Exception:
                # The rows are gone, so nothing would find these files again.
                logger.exception('Could not queue file deletion; deleting now')
                delete_objects.apply(args=(chunk, schema_name))

    transaction.on_commit(_enqueue, robust=True)
    return len(keys)


def queue_report_cards(summary_ids: Iterable) -> int:
    """Generate and store report cards for these TermResultSummary ids.

    Enqueues one ``documents.generate_report_cards`` task per chunk of
    ``REPORT_CARD_CHUNK`` ids, after commit, on the ``pdf`` queue. Callers
    that also queue notifications must call this first so the PDF tasks
    are enqueued first (on_commit callbacks run in registration order).
    Returns how many ids were queued.
    """
    ids = [str(pk) for pk in summary_ids]
    if not ids:
        return 0
    schema_name = connection.schema_name

    def _enqueue():
        from documents.tasks import generate_report_cards

        for start in range(0, len(ids), REPORT_CARD_CHUNK):
            generate_report_cards.delay(ids[start:start + REPORT_CARD_CHUNK], schema_name)

    # robust: a broker error must not fail a committed publish; downloads
    # fall back to a live render (and store it) when a card is missing.
    transaction.on_commit(_enqueue, robust=True)
    return len(ids)


def regenerate_current_term_report_cards() -> int:
    """Queue regeneration of every published report card in the current term.

    Called after a change to something printed on every card (school
    profile details, logo, signature). Earlier terms keep the cards they
    were published with. Returns how many were queued.
    """
    from academics.models import Term
    from assessment.models import TermResultSummary

    term = Term.objects.filter(is_active=True).first()
    if term is None:
        return 0
    ids = TermResultSummary.objects.filter(term=term, is_published=True).values_list('pk', flat=True)
    return queue_report_cards(ids)


def store_if_changed(
    *, kind, object_id, pdf: bytes, template_version: str, key_parts, **fields,
) -> tuple[StoredDocument, bool]:
    """``store_document`` unless the current copy already has these bytes.

    Returns ``(doc, created)``. Rendering the same record twice gives the
    same bytes, so a task and a download fallback racing to store the same
    PDF don't add a second version. If the current copy's file is gone from
    storage, these bytes are written back for the same version.
    """
    sha = hashlib.sha256(pdf).hexdigest()
    current = current_document(kind, object_id, template_version)
    if current is not None and current.sha256 == sha:
        if not storage.exists(current.storage_key):
            logger.warning('Stored file %r was missing; writing it back', current.storage_key)
            current.storage_key = storage.save_bytes(_unique_key(key_parts, current.version), pdf, PDF)
            current.save(update_fields=['storage_key'])
        return current, False
    doc = store_document(
        kind=kind, object_id=object_id, data=pdf, key_parts=key_parts,
        template_version=template_version, **fields,
    )
    return doc, True


def store_report_card(summary, pdf: bytes, *, created_by=None) -> tuple[StoredDocument, bool]:
    """Store a rendered report card as the summary's current document.

    Returns ``(doc, created)``; identical bytes are not stored again. Used
    by the generation task and by the download fallback.
    """
    from assessment.report_cards import REPORT_CARD_TEMPLATE_VERSION

    sha = hashlib.sha256(pdf).hexdigest()
    return store_if_changed(
        kind=StoredDocument.Kind.REPORT_CARD,
        object_id=summary.pk,
        pdf=pdf,
        template_version=REPORT_CARD_TEMPLATE_VERSION,
        # The version makes every key unique, so deleting a discarded card
        # can never remove a regenerated one.
        key_parts=lambda version: (
            'report-cards', summary.term_id, summary.student_id, f'v{version}-{sha[:16]}.pdf',
        ),
        student_id=summary.student_id,
        term_id=summary.term_id,
        created_by=created_by,
    )


def store_receipt_pdf(payment, pdf: bytes, *, created_by=None) -> tuple[StoredDocument, bool]:
    """Store a rendered receipt as the payment's current document.

    ``v1`` is the receipt as issued; a reversal stores ``v2`` stamped
    REVERSED. Older versions are kept as the record. Identical bytes are
    not stored again.
    """
    from finance.receipts import RECEIPT_TEMPLATE_VERSION

    return store_if_changed(
        kind=StoredDocument.Kind.RECEIPT,
        object_id=payment.pk,
        pdf=pdf,
        template_version=RECEIPT_TEMPLATE_VERSION,
        key_parts=lambda version: ('receipts', payment.pk, f'v{version}.pdf'),
        student_id=payment.invoice.student_id,
        term_id=payment.invoice.term_id,
        created_by=created_by,
    )


def store_transcript_pdf(issued, pdf: bytes, *, created_by=None) -> tuple[StoredDocument, bool]:
    """Store an issued transcript's PDF as its current document.

    Rendered from the frozen ``IssuedTranscript.data``, so it only changes
    when the template version does. Identical bytes are not stored again.
    """
    from assessment.transcripts import TRANSCRIPT_TEMPLATE_VERSION

    return store_if_changed(
        kind=StoredDocument.Kind.TRANSCRIPT,
        object_id=issued.pk,
        pdf=pdf,
        template_version=TRANSCRIPT_TEMPLATE_VERSION,
        key_parts=lambda version: ('transcripts', issued.pk, f'v{version}.pdf'),
        student_id=issued.student_id,
        created_by=created_by,
    )


def pdf_response(data: bytes, filename: str, *, no_store: bool = False) -> HttpResponse:
    """The PDF download response the existing views send."""
    response = HttpResponse(data, content_type=PDF)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Content-Length'] = str(len(data))
    if no_store:
        response['Cache-Control'] = 'no-store'
    return response


def stored_pdf_response(doc: StoredDocument, filename: str, *, no_store: bool = False) -> HttpResponse:
    """Stream a stored document with the same headers as a live render.

    Permission checks must already have run: this reads storage.
    """
    return pdf_response(storage.read_bytes(doc.storage_key), filename, no_store=no_store)
