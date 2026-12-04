"""
Overpayment credit and refunds (item 10d).

An invoice is overpaid when its paid total (successful payments less what
was already resolved) is above its total. The excess can be:

* carried to another open invoice of the same student, as a ``credit``
  payment on that invoice, or
* recorded as refunded (cash, transfer, or a refund made in the Paystack
  dashboard).

Either way an ``OverpaymentResolution`` row takes the amount off the source
invoice, so the excess stops showing and the money is never counted twice.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from finance.models import (
    FinanceAuditLog,
    Invoice,
    OverpaymentResolution,
    Payment,
)
from finance.services import (
    audit,
    invoice_outstanding,
    paid_amount_annotation,
    recompute_invoice_payment_status,
    successful_paid_total,
)

CENT = Decimal('0.01')


def unresolved_overpayment(invoice):
    """Naira still above the invoice total after earlier credits/refunds."""
    if invoice.status == Invoice.Status.CANCELLED:
        return Decimal('0.00')
    excess = successful_paid_total(invoice) - invoice.total_amount
    return excess.quantize(CENT) if excess > 0 else Decimal('0.00')


def _money(value, field='amount'):
    try:
        amount = Decimal(str(value)).quantize(CENT)
    except Exception as exc:
        raise ValidationError({field: 'Enter an amount.'}) from exc
    if amount <= 0:
        raise ValidationError({field: 'Amount must be greater than zero.'})
    return amount


def credit_targets(invoice):
    """Other invoices of the same student with a balance, newest term first."""
    rows = (
        Invoice.objects.filter(student_id=invoice.student_id)
        .exclude(pk=invoice.pk)
        .exclude(status__in=[Invoice.Status.CANCELLED, Invoice.Status.PAID])
        .select_related('term__session')
        .order_by('-term__start_date')
    )
    targets = []
    for row in rows:
        outstanding = invoice_outstanding(row)
        if outstanding > 0:
            targets.append((row, outstanding))
    return targets


def _new_credit_reference():
    import uuid

    return f'credit-{uuid.uuid4().hex}'


@transaction.atomic
def apply_overpayment_credit(*, source, target, amount, actor, note=''):
    """Move ``amount`` of ``source``'s overpayment onto ``target``."""
    locked = {
        inv.pk: inv
        for inv in Invoice.objects.select_for_update().filter(pk__in=[source.pk, target.pk])
    }
    src, dst = locked.get(source.pk), locked.get(target.pk)
    if src is None or dst is None or src.pk == dst.pk:
        raise ValidationError({'target_invoice': 'Choose another invoice.'})
    if dst.student_id != src.student_id:
        raise ValidationError({'target_invoice': 'Credit can only go to the same student.'})
    if dst.status == Invoice.Status.CANCELLED:
        raise ValidationError({'target_invoice': 'That invoice was cancelled.'})
    amount = _money(amount)
    available = unresolved_overpayment(src)
    if available <= 0:
        raise ValidationError({'detail': 'This invoice has no overpayment left to move.'})
    if amount > available:
        raise ValidationError({'amount': f'Only {available} is overpaid on this invoice.'})
    owed = invoice_outstanding(dst)
    if amount > owed:
        raise ValidationError({'amount': f'The other invoice only owes {owed}.'})

    credit = Payment.objects.create(
        invoice=dst,
        amount=amount,
        reference=_new_credit_reference(),
        status=Payment.Status.SUCCESS,
        gateway=Payment.Gateway.CREDIT,
        recorded_by=actor,
        notes=(note or f'Overpayment carried from {src.term}').strip()[:500],
        paid_at=timezone.now(),
    )
    resolution = OverpaymentResolution.objects.create(
        source_invoice=src,
        kind=OverpaymentResolution.Kind.CREDIT,
        amount=amount,
        credit_payment=credit,
        reason=(note or '').strip()[:300],
        created_by=actor,
    )
    recompute_invoice_payment_status(src)
    recompute_invoice_payment_status(dst)
    audit(
        FinanceAuditLog.Action.OVERPAYMENT_CREDITED,
        actor=actor,
        invoice_id=src.pk,
        payment_id=credit.pk,
        amount=amount,
        target_invoice=str(dst.pk),
        target_term=str(dst.term),
        receipt_number=credit.receipt_number,
    )
    return resolution


@transaction.atomic
def record_overpayment_refund(*, source, amount, method, reference, reason, actor):
    """Record that ``amount`` of the overpayment was paid back to the family."""
    src = Invoice.objects.select_for_update().get(pk=source.pk)
    if method not in OverpaymentResolution.RefundMethod.values:
        raise ValidationError({'method': 'Choose cash, bank transfer or Paystack refund.'})
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError({'reason': 'Say who was refunded and why.'})
    amount = _money(amount)
    available = unresolved_overpayment(src)
    if available <= 0:
        raise ValidationError({'detail': 'This invoice has no overpayment left to refund.'})
    if amount > available:
        raise ValidationError({'amount': f'Only {available} is overpaid on this invoice.'})
    resolution = OverpaymentResolution.objects.create(
        source_invoice=src,
        kind=OverpaymentResolution.Kind.REFUND,
        amount=amount,
        refund_method=method,
        refund_reference=(reference or '').strip()[:100],
        reason=reason[:300],
        created_by=actor,
    )
    recompute_invoice_payment_status(src)
    audit(
        FinanceAuditLog.Action.OVERPAYMENT_REFUNDED,
        actor=actor,
        invoice_id=src.pk,
        amount=amount,
        method=method,
        reference=resolution.refund_reference,
        reason=reason,
    )
    return resolution


def resolved_total(invoice):
    return (
        OverpaymentResolution.objects.filter(source_invoice=invoice).aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )


def unresolved_overpaid_invoices():
    """Every invoice (any term) still paid above its total, largest first."""
    from academics.models import Enrollment

    rows = (
        Invoice.objects.exclude(status=Invoice.Status.CANCELLED)
        .annotate(amount_paid_total=paid_amount_annotation())
        .select_related('student', 'term__session')
    )
    out = []
    for inv in rows:
        excess = (inv.amount_paid_total or Decimal('0')) - inv.total_amount
        if excess <= 0:
            continue
        out.append((inv, excess.quantize(CENT)))
    placements = {
        (e['student_id'], e['term_id']): e['class_level__name']
        for e in Enrollment.objects.filter(
            student_id__in=[inv.student_id for inv, _ in out],
        ).values('student_id', 'term_id', 'class_level__name')
    }
    out.sort(key=lambda pair: pair[1], reverse=True)
    return [
        {
            'invoice_id': str(inv.pk),
            'student_id': str(inv.student_id),
            'student_name': f'{inv.student.last_name}, {inv.student.first_name}',
            'admission_number': inv.student.admission_number,
            'class_level_name': placements.get((inv.student_id, inv.term_id)),
            'term_id': str(inv.term_id),
            'term_name': str(inv.term),
            'total_amount': inv.total_amount,
            'amount_paid': inv.amount_paid_total,
            'overpaid_amount': excess,
        }
        for inv, excess in out
    ]
