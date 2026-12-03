import uuid

from django.conf import settings
from django.db import models


class NotificationLog(models.Model):
    """
    Tenant-scoped record of one outbound notification attempt.

    One row is one recipient on one channel for one trigger (an invoice,
    a payment, or a published term-result summary). The Celery task in
    ``communications.tasks`` owns delivery. Request handlers insert a
    ``queued`` row and enqueue the task. An admin resend sets that same
    failed row back to ``queued`` and enqueues it again; it does not
    insert a second log.

    ``recipient`` is a cross-schema FK to the public User, same pattern as
    SchoolMembership. ``related_object_id`` stores the UUID primary key of
    the Invoice, Payment, or TermResultSummary that caused the send —
    those three models all use UUID PKs, so a single column is enough to
    trace the row without a content-type join.
    """

    class Channel(models.TextChoices):
        EMAIL = 'email', 'Email'
        WHATSAPP = 'whatsapp', 'WhatsApp'

    class TriggerType(models.TextChoices):
        INVOICE_GENERATED = 'invoice_generated', 'Invoice generated'
        PAYMENT_CONFIRMED = 'payment_confirmed', 'Payment confirmed'
        RESULT_PUBLISHED = 'result_published', 'Result published'
        FEE_REMINDER = 'fee_reminder', 'Fee reminder'
        ANNOUNCEMENT = 'announcement', 'Announcement'
        TRANSCRIPT_ISSUED = 'transcript_issued', 'Transcript issued'
        TRANSCRIPT_DECLINED = 'transcript_declined', 'Transcript request declined'

    class Status(models.TextChoices):
        QUEUED = 'queued', 'Queued'
        SENT = 'sent', 'Sent'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='notification_logs',
    )
    channel = models.CharField(max_length=20, choices=Channel.choices, db_index=True)
    trigger_type = models.CharField(
        max_length=32,
        choices=TriggerType.choices,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )
    related_object_id = models.UUIDField(
        db_index=True,
        help_text=(
            'Invoice (invoice / fee reminder), Payment, TermResultSummary or '
            'Announcement primary key.'
        ),
    )
    error_message = models.TextField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return (
            f'{self.trigger_type} via {self.channel} '
            f'→ {self.recipient_id} [{self.status}]'
        )


class Announcement(models.Model):
    """
    A message from the school to parents: "Resumption is on Monday".

    The audience is the whole school, one class level, or one arm, resolved
    against active placements in ``term`` when it is sent. Every guardian
    with an account and a child in the audience sees it in the parent app;
    ``channels`` says whether it is also emailed and/or sent by WhatsApp
    (one ``NotificationLog`` per guardian per channel, so a parent of two
    children in the audience gets one message, not two).
    """

    class Audience(models.TextChoices):
        SCHOOL = 'school', 'Whole school'
        CLASS_LEVEL = 'class_level', 'One class'
        ARM = 'arm', 'One arm'

    class Channels(models.TextChoices):
        PORTAL = 'portal', 'Parent app only'
        EMAIL = 'email', 'Email'
        WHATSAPP = 'whatsapp', 'WhatsApp'
        BOTH = 'both', 'Email and WhatsApp'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000)
    audience = models.CharField(max_length=20, choices=Audience.choices)
    term = models.ForeignKey(
        'academics.Term',
        on_delete=models.PROTECT,
        related_name='announcements',
    )
    class_level = models.ForeignKey(
        'academics.ClassLevel',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='announcements',
    )
    arm = models.ForeignKey(
        'academics.Arm',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='announcements',
    )
    channels = models.CharField(max_length=20, choices=Channels.choices)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='+',
    )
    recipient_count = models.PositiveIntegerField(
        default=0,
        help_text='Guardians with an account in the audience when it was sent.',
    )
    sent_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return self.title

    @property
    def audience_label(self):
        if self.audience == self.Audience.ARM and self.arm_id:
            return f'{self.arm.class_level.name} {self.arm.name}'
        if self.audience == self.Audience.CLASS_LEVEL and self.class_level_id:
            return self.class_level.name
        return 'Whole school'
