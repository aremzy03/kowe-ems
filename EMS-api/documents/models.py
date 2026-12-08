import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class StoredDocument(models.Model):
    """
    One stored PDF: a report card, a receipt or an issued transcript.

    ``object_id`` is the pk of the record the PDF was made from
    (``TermResultSummary``, ``Payment`` or ``IssuedTranscript``; all UUIDs).
    Every regeneration adds a row with the next ``version``; at most one row
    per (kind, object_id) is current. Older rows are kept as history:
    receipts and transcripts are records of what was issued.

    A row whose ``template_version`` differs from the renderer's
    ``TEMPLATE_VERSION`` is treated as missing (see
    ``documents.services.current_document``), so a template change
    refreshes files lazily without a migration.
    """

    class Kind(models.TextChoices):
        REPORT_CARD = 'report_card', 'Report card'
        RECEIPT = 'receipt', 'Receipt'
        TRANSCRIPT = 'transcript', 'Transcript'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    object_id = models.UUIDField()
    student = models.ForeignKey(
        'academics.Student', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    term = models.ForeignKey(
        'academics.Term', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    version = models.PositiveIntegerField()
    storage_key = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveIntegerField()
    template_version = models.CharField(max_length=20)
    is_current = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['kind', 'object_id'],
                condition=Q(is_current=True),
                name='documents_one_current_per_object',
            ),
            models.UniqueConstraint(
                fields=['kind', 'object_id', 'version'],
                name='documents_unique_version',
            ),
        ]
        indexes = [
            models.Index(fields=['kind', 'object_id', 'is_current'], name='documents_lookup_idx'),
        ]

    def __str__(self):
        return f'{self.kind} {self.object_id} v{self.version}'
