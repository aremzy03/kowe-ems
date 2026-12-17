"""
Discounts / scholarships / waivers, invoice cancellation and line edits.

Money rules
-----------
* An invoice's ``total_amount`` is always the sum of its active (not
  removed) line items. ``recompute_invoice_total`` is the only writer after
  generation; it then re-runs the payment-status helper.
* No edit may take the total below what has already been paid: that would
  silently create an overpayment. The caller gets a plain error instead.
* A cancelled invoice is frozen: no payments, no edits, out of every total.
* Every change writes a FinanceAuditLog row.

Who does what
-------------
* Discounts: a bursar proposes (admins are emailed), an admin approves or
  rejects. An admin's own entry is approved at once.
* Cancelling an invoice and adding / removing lines: admin only.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from finance.models import (
    FeeAdjustment,
    FeeStructure,
    FinanceAuditLog,
    Invoice,
    InvoiceLineItem,
    Payment,
)

CENT = Decimal('0.01')


def _money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _naira(value) -> str:
    return f'₦{Decimal(value):,.2f}'


def _audit(action, *, actor, invoice=None, amount=None, **details):
    from finance.services import audit

    return audit(
        action, actor=actor, invoice_id=getattr(invoice, 'pk', None), amount=amount, **details,
    )


def active_lines(invoice):
    return invoice.line_items.filter(removed_at__isnull=True)


def _paid(invoice) -> Decimal:
    from finance.services import successful_paid_total

    return successful_paid_total(invoice)


def _new_total(invoice, *, without=None, extra=Decimal('0.00')) -> Decimal:
    qs = active_lines(invoice)
    if without is not None:
        qs = qs.exclude(pk=without.pk)
    total = qs.aggregate(t=Sum('amount'))['t'] or Decimal('0.00')
    return _money(total + extra)


def _guard_total(invoice, new_total):
    if new_total < 0:
        raise ValidationError({'detail': 'The invoice total cannot go below ₦0.00.'})
    paid = _paid(invoice)
    if new_total < paid:
        raise ValidationError({
            'detail': (
                f'{_naira(paid)} has already been paid on this invoice, so its total '
                f'cannot drop to {_naira(new_total)}. Reverse a payment or record a '
                'refund first.'
            ),
        })


def recompute_invoice_total(invoice):
    """Total = active lines; then refresh the paid / unpaid status."""
    from finance.services import recompute_invoice_payment_status

    total = _new_total(invoice)
    if invoice.total_amount != total:
        invoice.total_amount = total
        invoice.save(update_fields=['total_amount'])
    return recompute_invoice_payment_status(invoice)


def _editable(invoice, *, allow_paid=True):
    if invoice.status == Invoice.Status.CANCELLED:
        raise ValidationError({'detail': 'This invoice is cancelled and cannot be changed.'})
    if not allow_paid and invoice.status == Invoice.Status.PAID:
        raise ValidationError({'detail': 'This invoice is paid in full and cannot be changed.'})


# --- discounts -----------------------------------------------------------------


def target_invoice(adjustment):
    """The live invoice this adjustment belongs on, or None if not billed yet."""
    invoices = Invoice.objects.filter(
        student_id=adjustment.student_id, term_id=adjustment.term_id,
    ).exclude(status=Invoice.Status.CANCELLED)
    lines = InvoiceLineItem.objects.filter(
        kind=InvoiceLineItem.Kind.FEE, removed_at__isnull=True, invoice__in=invoices,
    )
    if adjustment.fee_structure_id:
        line = lines.filter(fee_structure_id=adjustment.fee_structure_id).first()
    else:
        line = lines.filter(fee_structure__class_level__isnull=False).first()
    return line.invoice if line else None


def _adjustment_amount(adjustment, invoice) -> Decimal:
    """Positive naira to take off, capped so the invoice never goes negative."""
    fee_lines = active_lines(invoice).filter(kind=InvoiceLineItem.Kind.FEE)
    if adjustment.fee_structure_id:
        fee_lines = fee_lines.filter(fee_structure_id=adjustment.fee_structure_id)
    base = fee_lines.aggregate(t=Sum('amount'))['t'] or Decimal('0.00')
    if adjustment.method == FeeAdjustment.Method.PERCENT:
        amount = _money(base * adjustment.value / Decimal('100'))
    else:
        amount = _money(min(adjustment.value, base))
    return min(amount, max(_new_total(invoice), Decimal('0.00')))


def _applied_line(adjustment):
    return adjustment.line_items.filter(removed_at__isnull=True).first()


def apply_adjustment(adjustment, *, actor=None):
    """
    Put an approved adjustment on its invoice. Returns the line, or None when
    the student hasn't been billed yet (Generate applies it later).
    """
    if adjustment.status != FeeAdjustment.Status.APPROVED or _applied_line(adjustment):
        return _applied_line(adjustment)
    invoice = target_invoice(adjustment)
    if invoice is None:
        return None
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    _editable(invoice)
    amount = _adjustment_amount(adjustment, invoice)
    if amount <= 0:
        return None
    _guard_total(invoice, _new_total(invoice, extra=-amount))
    line = InvoiceLineItem.objects.create(
        invoice=invoice,
        kind=InvoiceLineItem.Kind.ADJUSTMENT,
        adjustment=adjustment,
        description=adjustment.describe(),
        amount=-amount,
        added_by=actor or adjustment.decided_by,
        added_reason=adjustment.reason,
    )
    recompute_invoice_total(invoice)
    return line


def apply_pending_adjustments(*, term, student_ids):
    """Called by Generate inside its transaction for the students it billed."""
    pending = FeeAdjustment.objects.filter(
        term=term, student_id__in=list(student_ids), status=FeeAdjustment.Status.APPROVED,
    ).select_related('fee_structure').order_by('created_at')
    for adjustment in pending:
        apply_adjustment(adjustment)


def _validate_new(*, student, term, method, value, fee_structure):
    if value is None or value <= 0:
        raise ValidationError({'value': 'Enter an amount above zero.'})
    if method == FeeAdjustment.Method.PERCENT and value > 100:
        raise ValidationError({'value': 'A percentage can be at most 100.'})
    if fee_structure is not None:
        if fee_structure.term_id != term.pk:
            raise ValidationError({'fee_structure': 'That fee is for a different term.'})
    from academics.models import Enrollment

    if not Enrollment.objects.filter(student=student, term=term).exists():
        raise ValidationError({'student': 'This student is not in a class this term.'})


@transaction.atomic
def create_adjustment(*, actor, is_admin, student, term, kind, method, value, fee_structure, reason):
    _validate_new(student=student, term=term, method=method, value=value, fee_structure=fee_structure)
    adjustment = FeeAdjustment.objects.create(
        student=student, term=term, kind=kind, method=method, value=_money(value),
        fee_structure=fee_structure, reason=reason, proposed_by=actor,
    )
    _audit(
        FinanceAuditLog.Action.ADJUSTMENT_PROPOSED, actor=actor,
        adjustment=adjustment.describe(), student=str(student), reason=reason,
    )
    if is_admin:
        approve_adjustment(adjustment, actor=actor)
    else:
        from finance.services import notify_school_staff
        from memberships.models import SchoolMembership

        notify_school_staff(
            roles=[SchoolMembership.Role.ADMIN],
            subject=f'Discount waiting for approval: {student}',
            body=(
                f'{actor.get_full_name() or actor.email} proposed a {adjustment.describe()} '
                f'for {student} ({term}).\nReason: {reason}\n\n'
                'Approve or reject it under Fees → Discounts.\n'
            ),
        )
    return adjustment


@transaction.atomic
def approve_adjustment(adjustment, *, actor):
    adjustment = FeeAdjustment.objects.select_for_update().get(pk=adjustment.pk)
    if adjustment.status != FeeAdjustment.Status.PROPOSED:
        raise ValidationError({'detail': 'Only a discount waiting for approval can be approved.'})
    adjustment.status = FeeAdjustment.Status.APPROVED
    adjustment.decided_by = actor
    adjustment.decided_at = timezone.now()
    adjustment.save(update_fields=['status', 'decided_by', 'decided_at'])
    line = apply_adjustment(adjustment, actor=actor)
    _audit(
        FinanceAuditLog.Action.ADJUSTMENT_APPROVED, actor=actor,
        invoice=line.invoice if line else None,
        amount=-line.amount if line else None,
        adjustment=adjustment.describe(), student=str(adjustment.student),
        proposed_by=adjustment.proposed_by.email,
    )
    return adjustment


@transaction.atomic
def reject_adjustment(adjustment, *, actor, note):
    adjustment = FeeAdjustment.objects.select_for_update().get(pk=adjustment.pk)
    if adjustment.status != FeeAdjustment.Status.PROPOSED:
        raise ValidationError({'detail': 'Only a discount waiting for approval can be rejected.'})
    adjustment.status = FeeAdjustment.Status.REJECTED
    adjustment.decided_by = actor
    adjustment.decided_at = timezone.now()
    adjustment.decision_note = note
    adjustment.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])
    _audit(
        FinanceAuditLog.Action.ADJUSTMENT_REJECTED, actor=actor,
        adjustment=adjustment.describe(), student=str(adjustment.student), reason=note,
    )
    return adjustment


@transaction.atomic
def remove_adjustment(adjustment, *, actor, reason):
    """Withdraw a proposal or take an approved discount off its invoice."""
    adjustment = FeeAdjustment.objects.select_for_update().get(pk=adjustment.pk)
    if adjustment.status not in (FeeAdjustment.Status.PROPOSED, FeeAdjustment.Status.APPROVED):
        raise ValidationError({'detail': 'This discount is already closed.'})
    line = _applied_line(adjustment)
    if line is not None and line.invoice.status != Invoice.Status.CANCELLED:
        _remove_line(line, actor=actor, reason=reason)
    adjustment.status = FeeAdjustment.Status.CANCELLED
    adjustment.decision_note = reason
    adjustment.save(update_fields=['status', 'decision_note'])
    _audit(
        FinanceAuditLog.Action.ADJUSTMENT_REMOVED, actor=actor,
        invoice=line.invoice if line else None,
        adjustment=adjustment.describe(), student=str(adjustment.student), reason=reason,
    )
    return adjustment


# --- invoice cancellation and line edits ---------------------------------------


@transaction.atomic
def cancel_invoice(invoice, *, actor, reason):
    from finance.services import _supersede_pending_online_payments

    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    _editable(invoice)
    if invoice.payments.filter(status=Payment.Status.SUCCESS).exists():
        raise ValidationError({
            'detail': 'This invoice has payments. Reverse them first, then cancel it.',
        })
    _supersede_pending_online_payments([invoice.pk])
    invoice.status = Invoice.Status.CANCELLED
    invoice.cancelled_at = timezone.now()
    invoice.cancelled_by = actor
    invoice.cancel_reason = reason
    invoice.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'cancel_reason'])
    _audit(
        FinanceAuditLog.Action.INVOICE_CANCELLED, actor=actor, invoice=invoice,
        amount=invoice.total_amount, student=str(invoice.student), reason=reason,
    )
    return invoice


def _remove_line(line, *, actor, reason):
    invoice = Invoice.objects.select_for_update().get(pk=line.invoice_id)
    _editable(invoice)
    _guard_total(invoice, _new_total(invoice, without=line))
    line.removed_at = timezone.now()
    line.removed_by = actor
    line.removed_reason = reason
    line.save(update_fields=['removed_at', 'removed_by', 'removed_reason'])
    recompute_invoice_total(invoice)
    return invoice


@transaction.atomic
def remove_invoice_line(line, *, actor, reason):
    line = InvoiceLineItem.objects.select_for_update().select_related('invoice').get(pk=line.pk)
    if line.removed_at:
        raise ValidationError({'detail': 'This line was already removed.'})
    if line.kind == InvoiceLineItem.Kind.ADJUSTMENT:
        raise ValidationError({'detail': 'Remove the discount itself under Fees → Discounts.'})
    if line.kind == InvoiceLineItem.Kind.FEE and FeeAdjustment.objects.filter(
        fee_structure_id=line.fee_structure_id,
        student_id=line.invoice.student_id,
        line_items__invoice=line.invoice,
        line_items__removed_at__isnull=True,
    ).exists():
        raise ValidationError({'detail': 'This fee has a discount. Remove the discount first.'})
    if line.invoice.status == Invoice.Status.PAID:
        raise ValidationError({'detail': 'This invoice is paid in full and cannot be changed.'})
    invoice = _remove_line(line, actor=actor, reason=reason)
    _audit(
        FinanceAuditLog.Action.LINE_REMOVED, actor=actor, invoice=invoice, amount=line.amount,
        line=line.name, student=str(invoice.student), reason=reason,
    )
    return invoice


@transaction.atomic
def add_invoice_line(invoice, *, actor, description, amount, reason):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    _editable(invoice, allow_paid=False)
    amount = _money(amount)
    if amount <= 0:
        raise ValidationError({'amount': 'Enter an amount above zero.'})
    if not description.strip():
        raise ValidationError({'description': 'Say what the charge is for.'})
    InvoiceLineItem.objects.create(
        invoice=invoice, kind=InvoiceLineItem.Kind.CHARGE, description=description.strip(),
        amount=amount, added_by=actor, added_reason=reason,
    )
    recompute_invoice_total(invoice)
    _audit(
        FinanceAuditLog.Action.LINE_ADDED, actor=actor, invoice=invoice, amount=amount,
        line=description.strip(), student=str(invoice.student), reason=reason,
    )
    return invoice


# --- fees not yet billed -------------------------------------------------------


def unbilled_fees(term, *, class_level_id=None, arm_id=None, with_students=False):
    """
    For each fee in ``term``: active students it applies to who have no line
    for it (the same rule Generate uses, so the count is what Generate would
    bill). ``[{fee_structure_id, name, class_level_name, amount, students}]``.

    ``class_level_id`` / ``arm_id`` narrow it to the students one Generate run
    for that class (or arm) would bill, so it doubles as Generate's preview.
    With ``with_students`` it returns ``(rows, distinct_student_count)``.
    """
    from academics.models import Enrollment

    enrollments = Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
    if class_level_id:
        enrollments = enrollments.filter(class_level_id=class_level_id)
    if arm_id:
        enrollments = enrollments.filter(arm_id=arm_id)
    enrolled = list(enrollments.values_list('student_id', 'class_level_id').distinct())
    everyone = set()
    billed = set(
        InvoiceLineItem.objects.filter(invoice__term=term, fee_structure__isnull=False)
        .values_list('invoice__student_id', 'fee_structure_id')
    )
    out = []
    for fee in FeeStructure.objects.filter(term=term).select_related('class_level').order_by('name'):
        students = {
            sid for sid, level in enrolled
            if (fee.class_level_id is None or level == fee.class_level_id)
            and (sid, fee.pk) not in billed
        }
        if students:
            everyone |= students
            out.append({
                'fee_structure_id': str(fee.pk),
                'name': fee.name,
                'class_level_id': str(fee.class_level_id) if fee.class_level_id else None,
                'class_level_name': fee.class_level.name if fee.class_level_id else None,
                'amount': fee.amount,
                'students': len(students),
            })
    return (out, len(everyone)) if with_students else out
