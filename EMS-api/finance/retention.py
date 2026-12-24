"""
Delete payment records six years after the last thing that happened on them.

An invoice goes with its lines, payments, refunds, reversal requests and
stored receipts. Invoices joined by a carried-over credit go together or not
at all, so a kept invoice never loses the payment that settled it.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q

from documents.models import StoredDocument
from documents.services import delete_documents
from finance.models import (
    FeeAdjustment,
    FinanceAuditLog,
    Invoice,
    InvoiceLineItem,
    OverpaymentResolution,
    Payment,
    PaymentCheckout,
    ReversalRequest,
)

KEEP_FOR = timedelta(days=6 * 365 + 2)


def old_invoice_ids(cutoff) -> set:
    recent_payment = Payment.objects.filter(
        Q(created_at__gte=cutoff) | Q(paid_at__gte=cutoff) | Q(reversed_at__gte=cutoff)
    )
    recent_resolution = OverpaymentResolution.objects.filter(created_at__gte=cutoff)
    recent_line = InvoiceLineItem.objects.filter(
        Q(created_at__gte=cutoff) | Q(removed_at__gte=cutoff)
    )
    ids = set(
        Invoice.objects.filter(created_at__lt=cutoff)
        .exclude(cancelled_at__gte=cutoff)
        .exclude(pk__in=recent_payment.values('invoice_id'))
        .exclude(pk__in=recent_resolution.values('source_invoice_id'))
        .exclude(pk__in=recent_line.values('invoice_id'))
        .values_list('pk', flat=True)
    )
    credits = list(
        OverpaymentResolution.objects.filter(credit_payment__isnull=False)
        .values_list('source_invoice_id', 'credit_payment__invoice_id')
    )
    while True:
        split = {
            end for pair in credits for end in pair
            if (pair[0] in ids) != (pair[1] in ids) and end in ids
        }
        if not split:
            return ids
        ids -= split


def purge_old_finance(*, now, dry_run=False) -> dict:
    """Runs in the active school schema."""
    from academics.models import Student

    cutoff = now - KEEP_FOR
    ids = old_invoice_ids(cutoff)
    logs = FinanceAuditLog.objects.filter(created_at__lt=cutoff)
    counts = {'invoices': len(ids), 'finance_log': logs.count()}
    if dry_run:
        return counts
    with transaction.atomic():
        payments = Payment.objects.filter(invoice_id__in=ids)
        payment_ids = list(payments.values_list('pk', flat=True))
        delete_documents(StoredDocument.objects.filter(
            kind=StoredDocument.Kind.RECEIPT, object_id__in=payment_ids,
        ))
        ReversalRequest.objects.filter(payment_id__in=payment_ids).delete()
        OverpaymentResolution.objects.filter(source_invoice_id__in=ids).delete()
        payments.delete()
        PaymentCheckout.objects.filter(created_at__lt=cutoff, payments__isnull=True).delete()
        Invoice.objects.filter(pk__in=ids).delete()
        FeeAdjustment.objects.filter(
            created_at__lt=cutoff, line_items__isnull=True,
        ).exclude(decided_at__gte=cutoff).delete()
        logs.delete()
        # Students the school deleted earlier, once nothing names them.
        counts['removed_students'] = Student.all_students.filter(
            removed_at__isnull=False, invoices__isnull=True, fee_adjustments__isnull=True,
        ).delete()[1].get('academics.Student', 0)
    return counts
