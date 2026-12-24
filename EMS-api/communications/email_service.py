"""
Email channel for tenant NotificationLog rows.

``EmailNotificationService.send_*`` inserts a queued log and calls
``enqueue_notification``. It does not render or send. The Celery task
from Prompt 1 calls the registered sender, which renders the HTML
template and hands it to Django's email backend (console locally,
generic SMTP in production).

Finance signal receivers call ``send_invoice_generated`` and
``send_payment_confirmed`` (Prompt 5). The assessment publish action
calls ``send_result_published``. This module does not listen for
signals and does not send WhatsApp.
"""

import logging
import smtplib
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import BadHeaderError
from django.core.validators import validate_email
from django.db import connection
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django_tenants.utils import get_public_schema_name, schema_context

from communications.exceptions import (
    PermanentNotificationError,
    TransientNotificationError,
)
from communications.models import NotificationLog
from communications.tasks import enqueue_notification, register_channel_sender

logger = logging.getLogger(__name__)

PARENT_FEES_PATH = '/parent/fees'
PARENT_RESULTS_PATH = '/parent/results'

_INVOICE = NotificationLog.TriggerType.INVOICE_GENERATED
_PAYMENT = NotificationLog.TriggerType.PAYMENT_CONFIRMED
_RESULT = NotificationLog.TriggerType.RESULT_PUBLISHED
_REMINDER = NotificationLog.TriggerType.FEE_REMINDER
PARENT_PAY_PATH = '/parent/fees/pay?invoice='
PARENT_ANNOUNCEMENTS_PATH = '/parent/announcements'
_ANNOUNCEMENT = NotificationLog.TriggerType.ANNOUNCEMENT
_TRANSCRIPT_ISSUED = NotificationLog.TriggerType.TRANSCRIPT_ISSUED
_TRANSCRIPT_DECLINED = NotificationLog.TriggerType.TRANSCRIPT_DECLINED
PARENT_TRANSCRIPTS_PATH = '/parent/results#transcripts'


class RenderedEmail:
    """Subject, plain text, and HTML for one message."""

    def __init__(self, subject, text_body, html_body, attachments=None):
        self.subject = subject
        self.text_body = text_body
        self.html_body = html_body
        # (filename, bytes, mimetype) tuples, e.g. the payment receipt PDF.
        self.attachments = list(attachments or [])


class EmailNotificationService:
    """Queue parent emails. Delivery happens inside the Celery task."""

    def send_invoice_generated(self, invoice, recipient):
        """Queue an invoice email. Does not send during the request."""
        _require_saved(invoice, 'invoice')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_INVOICE,
            related_object_id=invoice.pk,
        )

    def send_payment_confirmed(self, payment, recipient):
        """Queue a payment-receipt email. Does not send during the request."""
        _require_saved(payment, 'payment')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_PAYMENT,
            related_object_id=payment.pk,
        )

    def send_result_published(self, summary, recipient):
        """Queue a results-ready email. Does not send during the request."""
        _require_saved(summary, 'term result summary')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_RESULT,
            related_object_id=summary.pk,
        )

    def send_fee_reminder(self, invoice, recipient):
        """Queue a balance reminder email. The balance is read at delivery."""
        _require_saved(invoice, 'invoice')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_REMINDER,
            related_object_id=invoice.pk,
        )

    def send_announcement(self, announcement, recipient):
        """Queue an announcement email to one guardian."""
        _require_saved(announcement, 'announcement')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_ANNOUNCEMENT,
            related_object_id=announcement.pk,
        )

    def send_transcript_issued(self, transcript_request, recipient):
        """Tell the parent who asked that the transcript is ready (item 13)."""
        _require_saved(transcript_request, 'transcript request')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_TRANSCRIPT_ISSUED,
            related_object_id=transcript_request.pk,
        )

    def send_transcript_declined(self, transcript_request, recipient):
        """Tell the parent who asked that the request was declined, and why."""
        _require_saved(transcript_request, 'transcript request')
        _require_recipient(recipient)
        return self._queue(
            recipient=recipient,
            trigger_type=_TRANSCRIPT_DECLINED,
            related_object_id=transcript_request.pk,
        )

    def render_transcript(self, transcript_request, recipient, *, school_name=None, portal_url=None):
        if school_name is None or portal_url is None:
            resolved_name, origin = school_link_context()
            school_name = resolved_name if school_name is None else school_name
            if portal_url is None:
                portal_url = f'{origin.rstrip("/")}{PARENT_TRANSCRIPTS_PATH}'
        issued = transcript_request.status == 'issued'
        student_name = student_display_name(transcript_request.student)
        context = {
            'school_name': school_name,
            **school_contact_context(),
            'greeting_name': greeting_name(recipient),
            'student_name': student_name,
            'purpose': transcript_request.purpose,
            'issued': issued,
            'decline_reason': transcript_request.decline_reason,
            'portal_url': portal_url,
        }
        subject = (
            f'Transcript ready for {student_name}' if issued
            else f'Transcript request for {student_name} declined'
        )
        return self._render(
            subject,
            'communications/email/transcript.txt',
            'communications/email/transcript.html',
            context,
        )

    def render_announcement(self, announcement, recipient, *, school_name=None, portal_url=None):
        if school_name is None or portal_url is None:
            resolved_name, origin = school_link_context()
            school_name = resolved_name if school_name is None else school_name
            if portal_url is None:
                portal_url = f'{origin.rstrip("/")}{PARENT_ANNOUNCEMENTS_PATH}'
        context = {
            'school_name': school_name,
            **school_contact_context(),
            'greeting_name': greeting_name(recipient),
            'title': announcement.title,
            'body': announcement.body,
            'audience_label': announcement.audience_label,
            'portal_url': portal_url,
        }
        return self._render(
            f'{announcement.title} — {school_name}',
            'communications/email/announcement.txt',
            'communications/email/announcement.html',
            context,
        )

    def render_fee_reminder(self, invoice, recipient, *, school_name=None, portal_url=None):
        balance = reminder_balance(invoice)
        context = self._base_context(
            recipient=recipient,
            student=invoice.student,
            term=invoice.term,
            portal_path=f'{PARENT_PAY_PATH}{invoice.pk}',
            school_name=school_name,
            portal_url=portal_url,
        )
        context['balance_due'] = format_naira(balance)
        context['invoice_total'] = format_naira(invoice.total_amount)
        subject = (
            f'Fee reminder for {context["student_name"]} ({context["term_label"]})'
        )
        return self._render(
            subject,
            'communications/email/fee_reminder.txt',
            'communications/email/fee_reminder.html',
            context,
        )

    def render_invoice_generated(self, invoice, recipient, *, school_name=None, portal_url=None):
        context = self._base_context(
            recipient=recipient,
            student=invoice.student,
            term=invoice.term,
            portal_path=PARENT_FEES_PATH,
            school_name=school_name,
            portal_url=portal_url,
        )
        context['amount_due'] = format_naira(invoice.total_amount)
        context['is_optional'] = invoice.is_optional
        context['line_items'] = [
            {
                'name': line.name,
                'amount': format_naira(line.amount),
            }
            for line in invoice.line_items.all()
            if line.removed_at is None
        ]
        subject = (
            f'Invoice for {context["student_name"]} ({context["term_label"]})'
        )
        return self._render(
            subject,
            'communications/email/invoice_generated.txt',
            'communications/email/invoice_generated.html',
            context,
        )

    def render_payment_confirmed(
        self, payment, recipient, *, school_name=None, portal_url=None, attach_receipt=True,
    ):
        from finance.models import Payment
        from finance.services import invoice_outstanding

        invoice = payment.invoice
        context = self._base_context(
            recipient=recipient,
            student=invoice.student,
            term=invoice.term,
            portal_path=PARENT_FEES_PATH,
            school_name=school_name,
            portal_url=portal_url,
        )
        context['amount_paid'] = format_naira(payment.amount)
        context['invoice_total'] = format_naira(invoice.total_amount)
        context['receipt_number'] = payment.receipt_number or ''
        context['balance'] = format_naira(invoice_outstanding(invoice))
        context['is_credit'] = payment.gateway == Payment.Gateway.CREDIT
        attachments = []
        if attach_receipt and payment.receipt_number:
            attachment = _receipt_attachment(payment)
            if attachment is not None:
                attachments.append(attachment)
        context['receipt_attached'] = bool(attachments)
        subject = (
            f'Payment received for {context["student_name"]} '
            f'({context["term_label"]})'
        )
        if payment.receipt_number:
            subject = f'{subject} — receipt {payment.receipt_number}'
        rendered = self._render(
            subject,
            'communications/email/payment_confirmed.txt',
            'communications/email/payment_confirmed.html',
            context,
        )
        rendered.attachments = attachments
        return rendered

    def render_result_published(self, summary, recipient, *, school_name=None, portal_url=None):
        # Scores, position, and remarks stay in the portal. Email is not
        # a secure channel — the template context has no result numbers.
        context = self._base_context(
            recipient=recipient,
            student=summary.student,
            term=summary.term,
            portal_path=PARENT_RESULTS_PATH,
            school_name=school_name,
            portal_url=portal_url,
        )
        subject = (
            f'Results ready for {context["student_name"]} ({context["term_label"]})'
        )
        return self._render(
            subject,
            'communications/email/result_published.txt',
            'communications/email/result_published.html',
            context,
        )

    def deliver(self, log):
        """
        Render and send one email log.

        Called only by the registered channel sender. Raises
        ``PermanentNotificationError`` or ``TransientNotificationError``
        so the Celery task can fail or retry.
        """
        if log.channel != NotificationLog.Channel.EMAIL:
            raise PermanentNotificationError(
                f'Email sender received a {log.channel} notification.'
            )
        try:
            recipient_email = _validated_recipient_email(log.recipient)
            rendered = self._render_for_log(log)
            _send_rendered(rendered, recipient_email)
        except (PermanentNotificationError, TransientNotificationError):
            raise
        except Exception as exc:
            # A bug in rendering will not succeed on retry. Record it on
            # the log instead of leaving the row queued forever.
            raise PermanentNotificationError(
                f'Email could not be built ({type(exc).__name__}): {exc}'
            ) from exc

    def _queue(self, *, recipient, trigger_type, related_object_id):
        from communications.preferences import channel_allowed

        # The parent turned this channel off on their account page.
        if not channel_allowed(recipient, NotificationLog.Channel.EMAIL):
            return None
        log = NotificationLog.objects.create(
            recipient=recipient,
            channel=NotificationLog.Channel.EMAIL,
            trigger_type=trigger_type,
            related_object_id=related_object_id,
            status=NotificationLog.Status.QUEUED,
        )
        enqueue_notification(log)
        return log

    def _render_for_log(self, log):
        obj = _load_related(log)
        if log.trigger_type == _INVOICE:
            return self.render_invoice_generated(obj, log.recipient)
        if log.trigger_type == _PAYMENT:
            return self.render_payment_confirmed(obj, log.recipient)
        if log.trigger_type == _RESULT:
            return self.render_result_published(obj, log.recipient)
        if log.trigger_type == _REMINDER:
            return self.render_fee_reminder(obj, log.recipient)
        if log.trigger_type == _ANNOUNCEMENT:
            return self.render_announcement(obj, log.recipient)
        if log.trigger_type in (_TRANSCRIPT_ISSUED, _TRANSCRIPT_DECLINED):
            return self.render_transcript(obj, log.recipient)
        raise PermanentNotificationError(
            f'No email template for trigger {log.trigger_type!r}.'
        )

    def _base_context(
        self, *, recipient, student, term, portal_path, school_name, portal_url,
    ):
        if school_name is None or portal_url is None:
            resolved_name, origin = school_link_context()
            if school_name is None:
                school_name = resolved_name
            if portal_url is None:
                portal_url = f'{origin.rstrip("/")}{portal_path}'
        return {
            'school_name': school_name,
            **school_contact_context(),
            'greeting_name': greeting_name(recipient),
            'student_name': student_display_name(student),
            'term_label': str(term),
            'portal_url': portal_url,
        }

    def _render(self, subject, text_template, html_template, context):
        subject = ' '.join(str(subject).split())
        context = {**context, 'subject': subject}
        try:
            text_body = render_to_string(text_template, context).strip() + '\n'
            html_body = render_to_string(html_template, context)
        except TemplateDoesNotExist as exc:
            raise PermanentNotificationError(
                f'Email template is missing: {exc}'
            ) from exc
        return RenderedEmail(subject, text_body, html_body)


def _receipt_attachment(payment):
    """The receipt PDF, or None if it can't be built (the email still goes)."""
    try:
        from finance.receipts import receipt_filename, receipt_payment_queryset, receipt_pdf_bytes

        full = receipt_payment_queryset().get(pk=payment.pk)
        # The stored receipt, so the email matches the download exactly.
        return (receipt_filename(full), receipt_pdf_bytes(full), 'application/pdf')
    except Exception:
        logger.exception('Could not attach receipt for payment %s', payment.pk)
        return None


def deliver_email_notification(log):
    """Channel sender registered for ``email``. Signature: sender(log)."""
    EmailNotificationService().deliver(log)


def register_email_sender():
    """Register the email sender. Safe to call more than once."""
    register_channel_sender(NotificationLog.Channel.EMAIL, deliver_email_notification)


def format_naira(amount):
    value = Decimal(amount).quantize(Decimal('0.01'))
    return f'₦{value:,.2f}'


def school_slug():
    """Address (subdomain) of the connection's school, for WhatsApp buttons."""
    from platform_admin.models import Tenant
    from platform_admin.tenancy import tenant_slug_for

    schema_name = getattr(connection, 'schema_name', '') or ''
    with schema_context(get_public_schema_name()):
        tenant = Tenant.objects.filter(schema_name=schema_name).first()
        if tenant is None:
            raise PermanentNotificationError(
                f'No school found for schema {schema_name!r}.'
            )
        return tenant_slug_for(tenant)


def school_link_context():
    """
    School name and frontend origin for the connection's schema.

    The Celery task enters through ``schema_context(schema_name)``, which
    sets a FakeTenant. That object has no ``school_name`` and no
    ``domains``, so the real Tenant row is loaded from the public schema.
    """
    schema_name = getattr(connection, 'schema_name', '') or ''
    if not schema_name or schema_name == get_public_schema_name():
        raise PermanentNotificationError(
            'Cannot build a parent portal link outside a school schema.'
        )
    from platform_admin.models import Tenant
    from platform_admin.tenancy import frontend_origin_for_tenant

    with schema_context(get_public_schema_name()):
        tenant = Tenant.objects.filter(schema_name=schema_name).first()
        if tenant is None:
            raise PermanentNotificationError(
                f'No school found for schema {schema_name!r}.'
            )
        name = (tenant.school_name or '').strip() or 'your school'
        origin = frontend_origin_for_tenant(tenant).rstrip('/')
    return name, origin


def school_contact_context():
    """Motto and contact line for the email footer (from the school profile)."""
    from academics.models import SchoolProfile

    profile = SchoolProfile.objects.filter(pk=SchoolProfile.SINGLETON_KEY).first()
    if profile is None:
        return {'school_motto': '', 'school_contact_line': ''}
    parts = [profile.address.replace('\n', ', ').strip(), profile.phone, profile.email]
    return {
        'school_motto': profile.motto,
        'school_contact_line': ' · '.join(p for p in parts if p),
    }


def greeting_name(user):
    first = (getattr(user, 'first_name', '') or '').strip()
    if first:
        return first
    return (getattr(user, 'last_name', '') or '').strip()


def student_display_name(student):
    first = (getattr(student, 'first_name', '') or '').strip()
    last = (getattr(student, 'last_name', '') or '').strip()
    return f'{first} {last}'.strip() or 'your child'


def _require_saved(obj, label):
    if obj is None or not getattr(obj, 'pk', None):
        raise ValueError(
            f'{label} must be saved before a notification can be queued.'
        )


def _require_recipient(recipient):
    if recipient is None or not getattr(recipient, 'pk', None):
        raise ValueError('recipient must be a saved user.')


def _validated_recipient_email(recipient):
    email = (getattr(recipient, 'email', '') or '').strip()
    if not email:
        raise PermanentNotificationError('Recipient has no email address.')
    try:
        validate_email(email)
    except ValidationError as exc:
        raise PermanentNotificationError(
            'Recipient email address is invalid.'
        ) from exc
    return email


def reminder_balance(invoice):
    """
    Balance for a fee reminder, read when the message is built. A reminder
    for an invoice that was paid off after it was queued is not sent.
    """
    from finance.services import invoice_outstanding

    balance = invoice_outstanding(invoice)
    if balance <= 0:
        raise PermanentNotificationError(
            'Not sent: the invoice was paid in full before the reminder went out.'
        )
    return balance


def load_announcement(related_id):
    from communications.models import Announcement

    try:
        return Announcement.objects.select_related(
            'arm__class_level', 'class_level', 'term__session',
        ).get(pk=related_id)
    except Announcement.DoesNotExist as exc:
        raise PermanentNotificationError(
            'Announcement for this notification no longer exists.'
        ) from exc


def _load_related(log):
    related_id = log.related_object_id
    if log.trigger_type == _ANNOUNCEMENT:
        return load_announcement(related_id)
    if log.trigger_type in (_TRANSCRIPT_ISSUED, _TRANSCRIPT_DECLINED):
        from assessment.models import TranscriptRequest

        try:
            return TranscriptRequest.objects.select_related('student').get(pk=related_id)
        except TranscriptRequest.DoesNotExist as exc:
            raise PermanentNotificationError(
                'Transcript request for this notification no longer exists.'
            ) from exc
    if log.trigger_type in (_INVOICE, _REMINDER):
        from finance.models import Invoice

        try:
            return (
                Invoice.objects.select_related('student', 'term', 'term__session')
                .prefetch_related('line_items__fee_structure')
                .get(pk=related_id)
            )
        except Invoice.DoesNotExist as exc:
            raise PermanentNotificationError(
                'Invoice for this notification no longer exists.'
            ) from exc
    if log.trigger_type == _PAYMENT:
        from finance.models import Payment

        try:
            return Payment.objects.select_related(
                'invoice',
                'invoice__student',
                'invoice__term',
                'invoice__term__session',
            ).get(pk=related_id)
        except Payment.DoesNotExist as exc:
            raise PermanentNotificationError(
                'Payment for this notification no longer exists.'
            ) from exc
    if log.trigger_type == _RESULT:
        from assessment.models import TermResultSummary

        try:
            return TermResultSummary.objects.select_related(
                'student', 'term', 'term__session',
            ).get(pk=related_id)
        except TermResultSummary.DoesNotExist as exc:
            raise PermanentNotificationError(
                'Term result summary for this notification no longer exists.'
            ) from exc
    raise PermanentNotificationError(
        f'No email template for trigger {log.trigger_type!r}.'
    )


def _send_rendered(rendered, recipient_email):
    message = EmailMultiAlternatives(
        subject=rendered.subject,
        body=rendered.text_body,
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@ems.local'),
        to=[recipient_email],
    )
    message.attach_alternative(rendered.html_body, 'text/html')
    for filename, content, mimetype in getattr(rendered, 'attachments', []):
        message.attach(filename, content, mimetype)
    try:
        accepted = message.send(fail_silently=False)
    except BadHeaderError as exc:
        raise PermanentNotificationError(
            'Email subject or headers were rejected.'
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise PermanentNotificationError(
            f'Recipient address was refused: {exc}'
        ) from exc
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError) as exc:
        raise PermanentNotificationError(
            f'Mail server rejected the message: {exc}'
        ) from exc
    except (smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        _raise_for_smtp_code(exc)
    except smtplib.SMTPResponseException as exc:
        _raise_for_smtp_code(exc)
    except (
        smtplib.SMTPServerDisconnected,
        smtplib.SMTPConnectError,
        smtplib.SMTPHeloError,
        ConnectionError,
        TimeoutError,
        OSError,
    ) as exc:
        raise TransientNotificationError(
            f'Email could not be sent: {exc}'
        ) from exc
    except smtplib.SMTPException as exc:
        raise TransientNotificationError(
            f'Email could not be sent: {exc}'
        ) from exc
    if not accepted:
        raise TransientNotificationError(
            'Email backend did not accept the message.'
        )


def _raise_for_smtp_code(exc):
    code = int(getattr(exc, 'smtp_code', 0) or 0)
    if 400 <= code < 500:
        raise TransientNotificationError(f'Mail server error: {exc}') from exc
    raise PermanentNotificationError(f'Mail server error: {exc}') from exc
