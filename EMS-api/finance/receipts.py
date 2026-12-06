"""
Payment receipts (PDF via WeasyPrint).

A receipt exists for every payment that has succeeded: cash and bank
transfers recorded by the bursar, and Paystack payments once verified.
Its number (``Payment.receipt_number``, RCT-<year>-<n>) is allocated when
the payment succeeds and never reused. A reversed payment still renders,
stamped REVERSED with the reason, so the paper trail stays complete.

The invoice figures on the receipt are "as at this payment": payments
made after it, and reversals made after it, don't change an old receipt.
"""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum
from django.template.loader import render_to_string
from django.utils import timezone

from academics.models import Enrollment
from finance.models import Payment

logger = logging.getLogger(__name__)

_ONES = (
    'zero one two three four five six seven eight nine ten eleven twelve '
    'thirteen fourteen fifteen sixteen seventeen eighteen nineteen'
).split()
_TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
_SCALES = ((10**12, 'trillion'), (10**9, 'billion'), (10**6, 'million'), (1000, 'thousand'))


def _under_thousand(n: int) -> str:
    parts = []
    hundreds, rest = divmod(n, 100)
    if hundreds:
        parts.append(f'{_ONES[hundreds]} hundred')
    if rest:
        if hundreds:
            parts.append('and')
        if rest < 20:
            parts.append(_ONES[rest])
        else:
            tens, ones = divmod(rest, 10)
            parts.append(_TENS[tens] + (f'-{_ONES[ones]}' if ones else ''))
    return ' '.join(parts)


def number_in_words(n: int) -> str:
    """British-style words: 160250 → 'one hundred and sixty thousand, two hundred and fifty'."""
    if n == 0:
        return 'zero'
    parts = []
    for value, name in _SCALES:
        count, n = divmod(n, value)
        if count:
            parts.append(f'{number_in_words(count)} {name}')
    if n:
        words = _under_thousand(n)
        if parts and n < 100:
            # "one thousand and five", not "one thousand, five".
            return ', '.join(parts) + ' and ' + words
        parts.append(words)
    return ', '.join(parts)


def naira_in_words(amount: Decimal) -> str:
    amount = Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    naira = int(amount)
    kobo = int((amount - naira) * 100)
    if naira and kobo:
        text = f'{number_in_words(naira)} naira, {number_in_words(kobo)} kobo'
    elif kobo:
        text = f'{number_in_words(kobo)} kobo'
    else:
        text = f'{number_in_words(naira)} naira'
    return (text + ' only').capitalize()


def _money(value) -> str:
    return f'₦{Decimal(value or 0):,.2f}'


def _person(user) -> str:
    if user is None:
        return ''
    name = ' '.join(p for p in (user.first_name, user.last_name) if p).strip()
    return name or user.email


def _method_label(payment: Payment) -> str:
    if payment.gateway == Payment.Gateway.PAYSTACK:
        return 'Online (Paystack)'
    return dict(Payment.Method.choices).get(payment.method, 'Manual')


def build_receipt_context(payment: Payment) -> dict:
    from academics.school_profile import branding_context

    invoice = payment.invoice
    student = invoice.student
    term = invoice.term
    paid_at = payment.paid_at or payment.created_at

    enrollment = (
        Enrollment.objects.filter(student=student, term=term)
        .select_related('class_level', 'arm')
        .order_by('-status')
        .first()
    )
    class_name = (
        f'{enrollment.class_level.name} {enrollment.arm.name}'.strip() if enrollment else ''
    )

    # Paid towards this invoice up to and including this payment, counting
    # payments that were good at that moment (reversed later still counts).
    earlier = invoice.payments.filter(
        Q(status=Payment.Status.SUCCESS)
        | Q(status=Payment.Status.REVERSED, reversed_at__gt=paid_at),
        paid_at__lte=paid_at,
    ).exclude(pk=payment.pk)
    paid_before = earlier.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    paid_to_date = paid_before + payment.amount
    balance = max(invoice.total_amount - paid_to_date, Decimal('0'))

    items = [
        {'name': li.name, 'amount': _money(li.amount)}
        for li in invoice.line_items.filter(removed_at__isnull=True)
        .select_related('fee_structure').order_by('kind', 'fee_structure__name', 'created_at')
    ]
    reversed_ = payment.status == Payment.Status.REVERSED
    return {
        **branding_context(),
        'receipt_number': payment.receipt_number,
        'date': timezone.localtime(paid_at).strftime('%d %B %Y'),
        'time': timezone.localtime(paid_at).strftime('%H:%M'),
        'student_name': f'{student.first_name} {student.last_name}'.strip(),
        'admission_number': student.admission_number,
        'class_name': class_name,
        'term_label': f'{term.session.name} · {term.get_name_display()} term',
        'amount': _money(payment.amount),
        'amount_words': naira_in_words(payment.amount),
        'method': _method_label(payment),
        'reference': payment.reference,
        # The bursar's teller / slip number is saved as the payment note.
        'slip_number': payment.notes.strip()[:100] if payment.gateway == Payment.Gateway.MANUAL else '',
        'received_by': _person(payment.recorded_by) if payment.gateway == Payment.Gateway.MANUAL else 'Paystack',
        'paid_by': _person(payment.initiated_by) if payment.gateway == Payment.Gateway.PAYSTACK else '',
        'items': items,
        'invoice_total': _money(invoice.total_amount),
        'paid_to_date': _money(paid_to_date),
        'balance': _money(balance),
        'fully_paid': balance == 0,
        'overpayment': _money(payment.overpayment_amount) if payment.overpayment_amount else '',
        'reversed': reversed_,
        'reversed_on': (
            timezone.localtime(payment.reversed_at).strftime('%d %B %Y')
            if reversed_ and payment.reversed_at else ''
        ),
        'reversal_reason': payment.reversal_reason if reversed_ else '',
        # Never "now": the same payment must render the same receipt.
        'issued_at': timezone.localtime(
            payment.receipt_issued_at or payment.paid_at or payment.created_at
        ).strftime('%d %B %Y, %H:%M'),
    }


# Bump when receipt.html or its context changes what a printed receipt
# shows. Stored receipts made with an older version are re-rendered on next
# download (documents.services.current_document).
RECEIPT_TEMPLATE_VERSION = '1'


def receipt_payment_queryset():
    return Payment.objects.select_related(
        'invoice__student',
        'invoice__term__session',
        'recorded_by',
        'initiated_by',
    ).filter(receipt_number__isnull=False)


def render_receipt_pdf(payment: Payment) -> bytes:
    from weasyprint import HTML

    html = render_to_string('finance/receipt.html', build_receipt_context(payment))
    return HTML(string=html, base_url=None).write_pdf()


def receipt_pdf_bytes(payment: Payment, *, created_by=None) -> bytes:
    """The receipt as issued: the stored copy, or a live render that is then stored.

    ``payment`` must come from ``receipt_payment_queryset`` and the caller
    must already have checked permissions. A stored copy made before the
    payment was reversed is treated as missing, so the REVERSED stamp
    shows even if the reversal's store task hasn't run yet. Storage errors
    are logged and never stop the PDF from being returned.
    """
    from documents import storage
    from documents.models import StoredDocument
    from documents.services import current_document, store_receipt_pdf

    doc = current_document(StoredDocument.Kind.RECEIPT, payment.pk, RECEIPT_TEMPLATE_VERSION)
    stale = (
        doc is not None
        and payment.status == Payment.Status.REVERSED
        and payment.reversed_at is not None
        and doc.created_at < payment.reversed_at
    )
    if doc is not None and not stale:
        try:
            return storage.read_bytes(doc.storage_key)
        except Exception:
            logger.exception('Could not read stored receipt %s; rendering live', doc.pk)
    pdf = render_receipt_pdf(payment)
    try:
        store_receipt_pdf(payment, pdf, created_by=created_by)
    except Exception:
        logger.exception('Could not store receipt for payment %s', payment.pk)
    return pdf


def receipt_filename(payment: Payment) -> str:
    import re

    return re.sub(r'[^A-Za-z0-9._-]', '', f'receipt-{payment.receipt_number}.pdf') or 'receipt.pdf'
