"""
Finance domain services.

Runs inside a tenant schema (django-tenants). Keep gateway orchestration
here — views stay thin.

``verify_and_apply_payment`` is the ONE shared verify+apply function
for Paystack. The Prompt 4 return-flow endpoint and Prompt 5's webhook
both call it. Do not add a second Paystack implementation.

Manual cash/transfer (Prompt 6) is not a Paystack verify: it creates a
SUCCESS Payment and calls ``recompute_invoice_payment_status`` — the
single invoice-status writer. Do not route cash through
``verify_and_apply_payment``.

``PlatformTransactionLog`` (public schema) is written in ONE place:
inside ``verify_and_apply_payment`` after a Paystack payment is marked
SUCCESS. The webhook and the return-flow endpoint both go through here,
so they cannot diverge. Manual recordings never write that log.
"""

import logging
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, make_aware

from academics.models import ClassLevel, Enrollment
from config import analytics
from finance.models import (
    FeeStructure,
    FinanceAuditLog,
    Invoice,
    InvoiceLineItem,
    Payment,
    PaymentCheckout,
    SchoolPaymentAccount,
    queue_receipt_storage,
)
from finance.paystack import (
    create_subaccount,
    initialize_transaction,
    kobo_to_naira,
    naira_to_kobo,
    resolve_bank_account,
    verify_transaction,
)
from finance.banks import bank_name_for

logger = logging.getLogger(__name__)


class PaymentAccountExists(Exception):
    """This school already has a payment account for the gateway."""


# A Paystack checkout the parent left this long ago is treated as dead.
ABANDONED_AFTER = timedelta(hours=24)


class OnlinePaymentsUnavailable(Exception):
    """School has no active, verified SchoolPaymentAccount — no online checkout."""


class PaymentAmountMismatch(Exception):
    """Paystack's verified amount, currency, or subaccount does not match."""


class PaymentAccountNotPending(Exception):
    """Approve / reject called on a school with no pending settlement account."""


class PaymentAccountChangeError(Exception):
    """A change request that doesn't fit the account's current state."""


def audit(action, *, actor=None, invoice_id=None, payment_id=None, amount=None, **details):
    """Append a FinanceAuditLog row in the current tenant schema."""
    return FinanceAuditLog.objects.create(
        action=action,
        actor=actor,
        invoice_id=invoice_id,
        payment_id=payment_id,
        amount=amount,
        details={k: (str(v) if v is not None else None) for k, v in details.items()},
    )


def _school_staff_emails(roles):
    from memberships.models import SchoolMembership

    return sorted(
        {
            email
            for email in SchoolMembership.objects.filter(
                role__in=roles, is_active=True,
            ).values_list('user__email', flat=True)
            if email
        }
    )


def notify_school_staff(*, roles, subject, body):
    """
    Email active staff in ``roles`` after the current transaction commits.

    Best-effort: a mail failure is logged and never rolls back a money write.
    """
    from django.core.mail import send_mail

    recipients = _school_staff_emails(roles)
    if not recipients:
        return

    def _send():
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                recipient_list=recipients,
                fail_silently=False,
            )
        except Exception:
            logger.exception('Could not send finance notice: %s', subject)

    transaction.on_commit(_send, robust=True)


def get_active_payment_account(gateway=SchoolPaymentAccount.Gateway.PAYSTACK):
    """
    The school's verified, active settlement account, or None.

    Prompt 3's online payment initialization MUST call this and refuse to
    initialize when it returns None (manual payment recording only until
    onboarding is completed).
    """
    return SchoolPaymentAccount.objects.filter(
        gateway=gateway,
        is_verified=True,
        is_active=True,
    ).first()


def payment_account_pair(gateway=SchoolPaymentAccount.Gateway.PAYSTACK):
    """
    ``(active, pending)`` settlement accounts; either may be None.

    Both exist while a replacement waits for approval: ``active`` is the one
    taking payments.
    """
    rows = {row.is_active: row for row in SchoolPaymentAccount.objects.filter(gateway=gateway)}
    return rows.get(True), rows.get(False)


def can_submit_payment_account(active, pending):
    """First account, or a replacement the platform team has allowed."""
    if pending is not None:
        return False
    return active is None or active.change_released_at is not None


def _lock_payment_accounts():
    """
    ``payment_account_pair()`` with every other account change for this
    school locked out until the transaction ends. Locks the tenant row, as
    there may be no account row yet.
    """
    from platform_admin.models import Tenant

    tenant_pk = getattr(connection.tenant, 'pk', None)
    if tenant_pk is not None:
        Tenant.objects.select_for_update().filter(pk=tenant_pk).first()
    return payment_account_pair()


def _normalize_name(name):
    """Token-sorted, casefolded form so 'John Doe' == 'DOE JOHN'."""
    return sorted(name.casefold().split())


def onboard_school_payment_account(
    *,
    bank_code,
    account_number,
    created_by,
    expected_account_name=None,
):
    """
    Resolve bank details → create Paystack subaccount → store PENDING.

    Order matters and must not change:
      1. GET /bank/resolve confirms the account exists; its resolved
         account_name is the only name we ever store.
         If ``expected_account_name`` is provided, a normalized mismatch
         aborts BEFORE any subaccount is created.
      2. POST /subaccount registers the split subaccount with the platform
         commission percentage (platform-wide setting, never admin input).
      3. SchoolPaymentAccount is stored verified but INACTIVE. Online
         checkout stays off, and the webhook map is not written, until a
         platform admin approves it (audit C-2). Every school admin is
         emailed that bank details were submitted.

    Allowed when the school has no account, or when the platform team
    released its active account for new details; that account then keeps
    taking payments until this one is approved.

    The tenant row is locked for the whole call so two concurrent submits
    cannot both create a Paystack subaccount.

    Only the last four digits of ``account_number`` are stored (audit L-4).

    Raises PaymentAccountExists, ValidationError, or finance.paystack.PaystackError.
    """
    gateway = SchoolPaymentAccount.Gateway.PAYSTACK
    with transaction.atomic():
        active, pending = _lock_payment_accounts()
        if not can_submit_payment_account(active, pending):
            raise PaymentAccountExists(
                'A payment account already exists for this school. '
                'Use "Request a change" on the Payment account page to change bank details.'
            )

        resolved = resolve_bank_account(account_number, bank_code)
        resolved_name = (resolved.get('account_name') or '').strip()
        if not resolved_name:
            raise ValidationError(
                {'account_number': 'Bank did not return an account name; cannot verify.'}
            )

        if expected_account_name and _normalize_name(
            expected_account_name
        ) != _normalize_name(resolved_name):
            raise ValidationError(
                {
                    'account_name': (
                        f'Account name mismatch: bank has "{resolved_name}". '
                        'Confirm the bank code and account number are correct.'
                    )
                }
            )

        commission_pct = settings.PLATFORM_COMMISSION_PCT
        subaccount = create_subaccount(
            business_name=connection.tenant.school_name,
            bank_code=bank_code,
            account_number=account_number,
            percentage_charge=commission_pct,
        )
        subaccount_code = subaccount.get('subaccount_code')
        if not subaccount_code:
            raise ValidationError(
                {'detail': 'Gateway did not return a subaccount code; account not saved.'}
            )

        account = SchoolPaymentAccount.objects.create(
            gateway=gateway,
            subaccount_code=subaccount_code,
            # settlement_bank in the create-subaccount response is the bank's
            # display name (e.g. "Zenith Bank"); fall back to the code.
            bank_name=(
                subaccount.get('settlement_bank') or bank_name_for(bank_code) or bank_code
            ),
            bank_code=bank_code,
            account_number_last4=account_number[-4:],
            account_name=resolved_name,
            platform_commission_pct=commission_pct,
            is_verified=True,
            is_active=False,
            created_by=created_by,
        )
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_SUBMITTED,
            actor=created_by,
            subaccount_code=subaccount_code,
            bank_name=account.bank_name,
            account_name=resolved_name,
            account=account.masked_account_number,
        )

    from memberships.models import SchoolMembership

    notify_school_staff(
        roles=[SchoolMembership.Role.ADMIN],
        subject='Settlement bank account submitted',
        body=(
            f'{created_by.email} submitted a settlement bank account for '
            f'online fee payments:\n\n'
            f'  Bank: {account.bank_name}\n'
            f'  Account: {account.masked_account_number}\n'
            f'  Name on account: {resolved_name}\n\n'
            + (
                'Fees keep settling to the current account '
                f'({active.bank_name} {active.masked_account_number}) until the '
                'platform team approves the new one. '
                if active is not None
                else 'Online payments stay off until the platform team approves it. '
            )
            + 'If you did not expect this, contact platform support now.\n'
        ),
    )
    return account


def approve_school_payment_account(*, approved_by):
    """
    Platform admin approves the current school's pending account.

    Runs inside the school's schema. Activates the account and writes the
    public SubaccountTenantMap so webhooks can route to this school. If it
    replaces an active account, that one is removed in the same transaction,
    so online payment never stops. The old subaccount's webhook routing is
    kept so payments already started on it still reach this school.
    """
    from memberships.models import SchoolMembership
    from platform_admin.models import SubaccountTenantMap

    with transaction.atomic():
        replaced, account = _lock_payment_accounts()
        if account is None:
            raise PaymentAccountNotPending('No settlement account is awaiting approval.')
        details = {'subaccount_code': account.subaccount_code}
        if replaced is not None:
            details['replaced_subaccount_code'] = replaced.subaccount_code
            details['replaced_account'] = (
                f'{replaced.bank_name} {replaced.masked_account_number}'.strip()
            )
            replaced.delete()
        account.is_active = True
        account.approved_by = approved_by
        account.approved_at = timezone.now()
        account.save(update_fields=['is_active', 'approved_by', 'approved_at'])
        SubaccountTenantMap.upsert(account.subaccount_code, connection.tenant)
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_APPROVED,
            actor=approved_by,
            **details,
        )
    notify_school_staff(
        roles=[SchoolMembership.Role.ADMIN, SchoolMembership.Role.BURSAR],
        subject=(
            'Online fee payments are now on'
            if replaced is None
            else 'Your settlement bank account has changed'
        ),
        body=(
            'The platform team approved your settlement account '
            f'({account.bank_name} {account.masked_account_number}, '
            f'{account.account_name}). '
            + (
                'Parents can now pay fees online.\n'
                if replaced is None
                else 'New online payments settle to it from now on. A payment a '
                'parent had already started may still settle to the old account.\n'
            )
        ),
    )
    return account


def reject_school_payment_account(*, rejected_by, reason=''):
    """
    Platform admin rejects a pending account. The row is removed so the
    school can submit corrected details; an account it was meant to replace
    stays active. The Paystack subaccount is left in place (Paystack has no
    delete) and is never routed to.
    """
    from memberships.models import SchoolMembership

    with transaction.atomic():
        active, account = _lock_payment_accounts()
        if account is None:
            raise PaymentAccountNotPending('No settlement account is awaiting approval.')
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_REJECTED,
            actor=rejected_by,
            subaccount_code=account.subaccount_code,
            account_name=account.account_name,
            reason=reason,
        )
        account.delete()
    notify_school_staff(
        roles=[SchoolMembership.Role.ADMIN],
        subject='Settlement bank account not approved',
        body=(
            'The platform team did not approve the submitted settlement '
            f'account. Reason: {reason or "not given"}.\n\n'
            + (
                'Fees keep settling to your current account. '
                if active is not None
                else ''
            )
            + 'Submit the correct bank details again from Payment account.\n'
        ),
    )


def notify_platform_admins(*, subject, body):
    """Email every active platform operator after commit. Best-effort."""
    from django.contrib.auth import get_user_model
    from django.core.mail import send_mail

    recipients = list(
        get_user_model().objects.filter(is_platform_admin=True, is_active=True)
        .exclude(email='')
        .values_list('email', flat=True)
    )
    if not recipients:
        logger.warning('No platform admin to tell: %s', subject)
        return

    def _send():
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                recipient_list=recipients,
                fail_silently=False,
            )
        except Exception:
            logger.exception('Could not send platform notice: %s', subject)

    transaction.on_commit(_send, robust=True)


def _school_name():
    tenant = getattr(connection, 'tenant', None)
    return getattr(tenant, 'school_name', None) or getattr(tenant, 'schema_name', 'A school')


def request_payment_account_change(*, requested_by, note):
    """
    School admin asks the platform team to change the approved account.

    Nothing about payments changes yet: the account keeps settling fees
    until a replacement is approved. The school can submit one once the
    platform team allows it (``release_payment_account_for_change``).
    """
    with transaction.atomic():
        account, _pending = _lock_payment_accounts()
        if account is None:
            raise PaymentAccountChangeError('There is no approved account to change.')
        if account.change_requested_at:
            raise PaymentAccountChangeError('A change is already requested for this account.')
        account.change_requested_at = timezone.now()
        account.change_requested_by = requested_by
        account.change_request_note = note
        account.save(update_fields=[
            'change_requested_at', 'change_requested_by', 'change_request_note',
        ])
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_CHANGE_REQUESTED,
            actor=requested_by,
            subaccount_code=account.subaccount_code,
            reason=note,
        )
    notify_platform_admins(
        subject=f'{_school_name()} wants to change its bank account',
        body=(
            f'{_school_name()} asked to change its settlement account '
            f'({account.bank_name} {account.masked_account_number}, {account.account_name}).\n\n'
            f'Requested by: {requested_by.email}\n'
            f'Reason: {note}\n\n'
            'Confirm the request with the school, then release the account from '
            'Bank accounts in the platform app so they can submit new details. '
            'The current account keeps taking payments until you approve the new one.\n'
        ),
    )
    return account


def withdraw_payment_account_change(*, withdrawn_by):
    """
    School admin keeps the current account. Also drops a replacement that
    was submitted but not approved, so it can't be approved afterwards.
    """
    with transaction.atomic():
        account, pending = _lock_payment_accounts()
        if account is None or account.change_requested_at is None:
            raise PaymentAccountChangeError('There is no change request to withdraw.')
        account.change_requested_at = None
        account.change_requested_by = None
        account.change_request_note = ''
        account.change_released_at = None
        account.save(update_fields=[
            'change_requested_at', 'change_requested_by', 'change_request_note',
            'change_released_at',
        ])
        details = {}
        if pending is not None:
            details['dropped_subaccount_code'] = pending.subaccount_code
            pending.delete()
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_CHANGE_WITHDRAWN,
            actor=withdrawn_by,
            subaccount_code=account.subaccount_code,
            **details,
        )
    notify_platform_admins(
        subject=f'{_school_name()} withdrew its bank account change',
        body=f'{_school_name()} no longer needs its settlement account changed. Nothing to do.\n',
    )
    return account


def release_payment_account_for_change(*, released_by):
    """
    Platform admin lets a school that asked to change its account submit
    new details. The current account keeps taking payments until the new one
    is approved (``approve_school_payment_account`` swaps them).
    """
    from memberships.models import SchoolMembership

    with transaction.atomic():
        account, _pending = _lock_payment_accounts()
        if account is None or account.change_requested_at is None:
            raise PaymentAccountChangeError('This school has not asked to change its account.')
        if account.change_released_at is not None:
            raise PaymentAccountChangeError('This school can already submit new details.')
        account.change_released_at = timezone.now()
        account.save(update_fields=['change_released_at'])
        audit(
            FinanceAuditLog.Action.PAYMENT_ACCOUNT_RELEASED,
            actor=released_by,
            subaccount_code=account.subaccount_code,
            account_name=account.account_name,
        )
    notify_school_staff(
        roles=[SchoolMembership.Role.ADMIN],
        subject='Add your new settlement bank account',
        body=(
            'The platform team confirmed your request to change bank accounts. '
            'Add the new bank details from Payment account. Parents can keep '
            'paying online: fees settle to the current account '
            f'({account.bank_name} {account.masked_account_number}) until the '
            'new one is approved.\n\n'
            'If you did not expect this, withdraw the change from Payment '
            'account and contact platform support now.\n'
        ),
    )


def _invoice_for_fees(*, student_id, term, fees):
    """Create one unpaid invoice whose line items snapshot ``fees``."""
    total = sum((fee.amount for fee in fees), Decimal('0.00'))
    invoice = Invoice.objects.create(
        student_id=student_id,
        term=term,
        total_amount=total,
        status=Invoice.Status.UNPAID,
        # Optional fees are always billed alone (see the generator's groups).
        is_optional=all(fee.is_optional for fee in fees),
    )
    InvoiceLineItem.objects.bulk_create(
        InvoiceLineItem(invoice=invoice, fee_structure=fee, amount=fee.amount)
        for fee in fees
    )
    return invoice


@transaction.atomic
def generate_invoices_for_class_term(*, class_level, term, arm=None):
    """
    Bill every actively-enrolled student in ``class_level`` + ``term``
    (only those in ``arm`` when one is given; fees are per class, so an arm
    just narrows who is billed).

    Class-level fees for that class and term become one itemized invoice.
    Each school-wide fee (``class_level`` is null, same term) becomes its
    own invoice, so a parent can pay tuition and a bus or uniform charge
    separately or in one Paystack checkout.

    Idempotent by fee, not by "any invoice exists": a fee already present
    on a line item for that student and term is not billed again. Re-running
    after a late enrollment bills only the new student; re-running after a
    new fee bills only that fee. Enrollment rows are locked so two generates
    cannot double-bill the same fee.

    Invoices are created with status='unpaid'. Each line item snapshots the
    fee amount at generation time.

    This function is one transaction. The invoice-generated receiver
    enqueues on commit, so the parent message is queued only after the
    line items in this same transaction are durable. Keep the invoice
    insert and its line items inside this atomic block.

    Returns {'created': [Invoice, ...], 'skipped_student_ids': [...],
    'fee_structures': [FeeStructure, ...]}.

    Raises ValidationError when no class fee and no school-wide fee exists
    for the term (an empty invoice would be meaningless).
    """
    class_fees = list(
        FeeStructure.objects.filter(class_level=class_level, term=term).order_by('name')
    )
    school_fees = list(
        FeeStructure.objects.filter(class_level__isnull=True, term=term).order_by('name')
    )
    if not class_fees and not school_fees:
        raise ValidationError(
            {
                'detail': (
                    'No fee structures exist for this class level and term. '
                    'Create fee items before generating invoices.'
                )
            }
        )

    # One invoice for the class's required fees, then one invoice per
    # school-wide fee and per optional fee, so each can be paid on its own
    # and an optional one can be left unpaid.
    required = [fee for fee in class_fees if not fee.is_optional]
    groups = []
    if required:
        groups.append(required)
    for fee in [fee for fee in class_fees if fee.is_optional] + school_fees:
        groups.append([fee])

    locked_ids = (
        Enrollment.objects.select_for_update()
        .filter(
            class_level=class_level,
            term=term,
            status=Enrollment.Status.ACTIVE,
            **({'arm': arm} if arm is not None else {}),
        )
        .order_by('student_id')
        .values_list('student_id', flat=True)
    )
    student_ids = []
    seen_students = set()
    for student_id in locked_ids:
        if student_id in seen_students:
            continue
        seen_students.add(student_id)
        student_ids.append(student_id)

    billed = {}
    billed_rows = InvoiceLineItem.objects.filter(
        invoice__term=term,
        invoice__student_id__in=student_ids,
    ).values_list('invoice__student_id', 'fee_structure_id')
    for student_id, fee_id in billed_rows:
        billed.setdefault(student_id, set()).add(fee_id)

    created = []
    skipped = []
    for student_id in student_ids:
        already = billed.get(student_id, set())
        made = False
        for group in groups:
            fresh = [fee for fee in group if fee.id not in already]
            if not fresh:
                continue
            created.append(
                _invoice_for_fees(student_id=student_id, term=term, fees=fresh)
            )
            made = True
        if not made:
            skipped.append(student_id)

    # Approved discounts for these students land on the invoices just made.
    from finance.adjustments import apply_pending_adjustments

    apply_pending_adjustments(term=term, student_ids={inv.student_id for inv in created})

    return {
        'created': created,
        'skipped_student_ids': sorted(skipped, key=str),
        'fee_structures': class_fees + school_fees,
    }


@transaction.atomic
def generate_invoices_for_all_classes(*, term):
    """
    Bill every actively enrolled student in every class for ``term``.

    Uses ``generate_invoices_for_class_term`` per class, in class-name
    order, so class fees stay one invoice and each school-wide fee stays
    its own invoice. A school-wide fee already billed for a student is
    not billed again when the next class is generated. A class with no
    class fees and no school-wide fee is skipped. The whole run is one
    transaction.

    Raises ValidationError when no enrolled class has anything to bill.
    """
    school_fees_exist = FeeStructure.objects.filter(
        class_level__isnull=True,
        term=term,
    ).exists()
    class_levels = list(
        ClassLevel.objects.filter(
            enrollments__term=term,
            enrollments__status=Enrollment.Status.ACTIVE,
        )
        .distinct()
        .order_by('name')
    )

    created = []
    skipped = []
    fee_structures = []
    billed_a_class = False
    for class_level in class_levels:
        has_class_fees = FeeStructure.objects.filter(
            class_level=class_level,
            term=term,
        ).exists()
        if not has_class_fees and not school_fees_exist:
            continue
        billed_a_class = True
        result = generate_invoices_for_class_term(
            class_level=class_level,
            term=term,
        )
        created.extend(result['created'])
        skipped.extend(result['skipped_student_ids'])
        fee_structures.extend(result['fee_structures'])

    if not billed_a_class:
        raise ValidationError(
            {
                'detail': (
                    'No fee structures exist for this term. '
                    'Create fee items before generating invoices.'
                )
            }
        )

    created_student_ids = {invoice.student_id for invoice in created}
    skipped_ids = sorted(
        (
            student_id
            for student_id in set(skipped)
            if student_id not in created_student_ids
        ),
        key=str,
    )
    return {
        'created': created,
        'skipped_student_ids': skipped_ids,
        'fee_structures': fee_structures,
    }


# ---------------------------------------------------------------------------
# Payments (Prompt 3 initialize; Prompts 4/5/6 apply)
# ---------------------------------------------------------------------------
#
# Invoice status is a function of cumulative SUCCESS payments only:
#   paid_total == 0                         → unpaid
#   0 < paid_total < invoice.total_amount   → partially_paid
#   paid_total >= invoice.total_amount      → paid
#
# Initialize NEVER calls recompute_invoice_payment_status — a pending
# checkout is not money received.


def successful_paid_total(invoice):
    """
    Sum of SUCCESS payments on this invoice (Decimal naira), less any
    overpayment carried to another invoice or refunded (item 10d).

    Always queries — never trusts a queryset annotation — so initialize
    and ``recompute_invoice_payment_status`` cannot use a stale total.
    Pending/failed payments are ignored.
    """
    from finance.models import OverpaymentResolution

    total = invoice.payments.filter(status=Payment.Status.SUCCESS).aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    moved = OverpaymentResolution.objects.filter(source_invoice=invoice).aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    return total - moved


def invoice_outstanding(invoice):
    """Remaining naira due. Floors at 0.00 if somehow overpaid; 0 when cancelled."""
    if invoice.status == Invoice.Status.CANCELLED:
        return Decimal('0.00')
    remaining = invoice.total_amount - successful_paid_total(invoice)
    return remaining if remaining > 0 else Decimal('0.00')


def counted_amounts(*, total, paid, is_optional):
    """
    (billed, owed) for totals that chase money: balances, arrears,
    defaulters, collection rates.

    A required invoice counts in full. An optional one counts only as far
    as it was paid, so leaving it unpaid owes nothing and does not lower the
    collection rate. What a parent *can* pay is ``invoice_outstanding``.
    """
    paid = paid or Decimal('0.00')
    if not is_optional:
        return total, max(total - paid, Decimal('0.00'))
    return min(paid, total), Decimal('0.00')


def resolved_overpayment_subquery():
    """Per-invoice sum of overpayment credited or refunded (for annotations)."""
    from finance.models import OverpaymentResolution

    return Coalesce(
        Subquery(
            OverpaymentResolution.objects.filter(source_invoice=OuterRef('pk'))
            .order_by()
            .values('source_invoice')
            .annotate(total=Sum('amount'))
            .values('total')[:1],
            output_field=DecimalField(max_digits=12, decimal_places=2),
        ),
        Value(Decimal('0.00')),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )


def paid_amount_annotation():
    """
    Annotate Invoice querysets with ``amount_paid_total`` so list serializers
    don't N+1. Pending payments do not count; resolved overpayment is
    subtracted, matching ``successful_paid_total``.
    """
    return Coalesce(
        Sum(
            'payments__amount',
            filter=Q(payments__status=Payment.Status.SUCCESS),
        ),
        Value(Decimal('0.00')),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    ) - resolved_overpayment_subquery()


def recompute_invoice_payment_status(invoice):
    """
    Single invoice-status writer for Prompts 4, 5, and 6.

    Do not duplicate this branching in the verify endpoint, the webhook,
    or manual recording. Initialize (Prompt 3) must not call this.

    Returns the invoice (possibly with an updated status).
    """
    if invoice.status == Invoice.Status.CANCELLED:
        return invoice  # frozen
    paid = successful_paid_total(invoice)
    if paid <= 0:
        new_status = Invoice.Status.UNPAID
    elif paid >= invoice.total_amount:
        new_status = Invoice.Status.PAID
    else:
        new_status = Invoice.Status.PARTIALLY_PAID
    if invoice.status != new_status:
        invoice.status = new_status
        invoice.save(update_fields=['status'])
    return invoice


def _commission_split(gross, pct):
    """
    Platform share of a Paystack payment (Decimal naira).

    ``percentage_charge`` is applied by Paystack in kobo; this is the
    matching naira split we persist on PlatformTransactionLog for the
    dashboard. ROUND_HALF_UP so ₦0.005 does not banker's-round away.
    """
    gross = gross if isinstance(gross, Decimal) else Decimal(str(gross))
    pct = pct if isinstance(pct, Decimal) else Decimal(str(pct))
    commission = (gross * pct / Decimal('100')).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    net = (gross - commission).quantize(Decimal('0.01'))
    return commission, net


def _current_school_tenant_id():
    """
    PK of the school Tenant for the current connection.

    ``schema_context(schema_name)`` (the webhook) sets a FakeTenant that
    has ``schema_name`` but no ``pk``. Look the row up in the public
    schema when that happens.
    """
    from django_tenants.utils import get_public_schema_name, schema_context
    from platform_admin.models import Tenant

    tenant = getattr(connection, 'tenant', None)
    if tenant is None:
        return None
    schema_name = getattr(tenant, 'schema_name', None)
    if not schema_name or schema_name == get_public_schema_name():
        return None
    tenant_id = getattr(tenant, 'pk', None)
    if tenant_id is not None:
        return tenant_id
    with schema_context(get_public_schema_name()):
        return (
            Tenant.objects.filter(schema_name=schema_name)
            .values_list('id', flat=True)
            .first()
        )


def _gateway_split(gross, gateway_data):
    """
    ``(commission, net)`` from Paystack's reported ``fees_split``, or None.

    ``fees_split.subaccount`` is the kobo settled to the school. Commission
    is recorded as gross minus that, so the ledger matches what Paystack
    actually paid out (audit L-5). Missing or malformed data → None, and
    the caller falls back to the stored percentage.
    """
    if not isinstance(gateway_data, dict):
        return None
    split = gateway_data.get('fees_split')
    if not isinstance(split, dict):
        return None
    try:
        net = kobo_to_naira(int(split.get('subaccount')))
    except (TypeError, ValueError):
        return None
    if net < 0 or net > gross:
        return None
    return (gross - net).quantize(Decimal('0.01')), net


def _record_platform_transaction_log(payment, gateway_data=None):
    """
    Write PlatformTransactionLog for a Paystack SUCCESS payment.

    Public schema, unique on payment_reference — safe to call on the
    idempotent already-SUCCESS path (first write wins). Must not be
    called from ``record_manual_payment``.
    """
    from platform_admin.models import PlatformTransactionLog

    tenant_id = _current_school_tenant_id()
    if tenant_id is None:
        logger.error(
            'Cannot write PlatformTransactionLog without a school tenant '
            '(reference=%s schema=%s)',
            payment.reference,
            getattr(getattr(connection, 'tenant', None), 'schema_name', None),
        )
        return None

    account = get_active_payment_account()
    reported = _gateway_split(payment.amount, gateway_data)
    if reported is not None:
        commission, net = reported
        is_estimated = False
        if account is not None and account.platform_commission_pct == 0:
            # Kowe keeps nothing: what the school didn't receive is
            # Paystack's own fee, not commission.
            commission = Decimal('0.00')
    else:
        pct = (
            account.platform_commission_pct
            if account is not None
            else settings.PLATFORM_COMMISSION_PCT
        )
        commission, net = _commission_split(payment.amount, pct)
        is_estimated = True
    return PlatformTransactionLog.record_paystack_success(
        tenant_id=tenant_id,
        payment_reference=payment.reference,
        gross_amount=payment.amount,
        commission_amount=commission,
        net_to_school=net,
        timestamp=payment.paid_at or timezone.now(),
        is_estimated=is_estimated,
    )


# Paystack transaction statuses. Only these two are final failures; the
# rest (abandoned, ongoing, pending, processing, queued) can still turn
# into success, so the local row stays pending (audit M-4).
_GATEWAY_FINAL_FAILURES = frozenset({'failed', 'reversed'})


def _check_gateway_result(data, *, expected_kobo, expected_subaccount):
    """
    Classify a /transaction/verify result.

    Returns ``(outcome, reason)`` where outcome is ``'success'``,
    ``'pending'``, ``'failed'``, or ``'mismatch'``. A mismatch is a
    success at Paystack that does not match this payment's amount,
    currency, or subaccount, and must never be credited.
    """
    from finance.paystack import subaccount_code_from

    gateway_status = (data.get('status') or '').lower()
    if gateway_status != 'success':
        if gateway_status in _GATEWAY_FINAL_FAILURES:
            return 'failed', gateway_status
        return 'pending', gateway_status or 'unknown'

    try:
        gateway_kobo = int(data.get('amount'))
    except (TypeError, ValueError):
        gateway_kobo = None
    if gateway_kobo != expected_kobo:
        return 'mismatch', f'amount expected_kobo={expected_kobo} gateway_kobo={gateway_kobo}'

    currency = (data.get('currency') or '').upper()
    if currency != 'NGN':
        return 'mismatch', f'currency {currency or "missing"}'

    if expected_subaccount:
        gateway_subaccount = subaccount_code_from(data)
        if gateway_subaccount != expected_subaccount:
            return 'mismatch', (
                f'subaccount expected={expected_subaccount} '
                f'gateway={gateway_subaccount or "missing"}'
            )
    return 'success', ''


def _flag_overpayment(payment, invoice):
    """
    Record any amount that took ``invoice`` above its total (audit H-5).

    Happens when two checkouts for one invoice are both paid, or cash is
    recorded while an online checkout is open. The money did move, so the
    payment is still credited; this makes the excess visible and alerts
    the school instead of letting it vanish behind the "paid" status.
    """
    from memberships.models import SchoolMembership

    paid = successful_paid_total(invoice)
    excess = paid - invoice.total_amount
    if excess <= 0:
        return Decimal('0.00')
    excess = min(excess, payment.amount).quantize(Decimal('0.01'))
    payment.overpayment_amount = excess
    payment.save(update_fields=['overpayment_amount'])
    audit(
        FinanceAuditLog.Action.OVERPAYMENT_DETECTED,
        invoice_id=invoice.pk,
        payment_id=payment.pk,
        amount=excess,
        reference=payment.reference,
        gateway=payment.gateway,
    )
    logger.warning(
        'Overpayment of %s on invoice %s by payment %s',
        excess, invoice.pk, payment.reference,
    )
    notify_school_staff(
        roles=[SchoolMembership.Role.ADMIN, SchoolMembership.Role.BURSAR],
        subject='Overpayment received on a fee invoice',
        body=(
            f'Payment {payment.reference} took invoice {invoice.pk} '
            f'({invoice.student}) {excess} above its total of '
            f'{invoice.total_amount}.\n\n'
            'Refund the parent or carry the credit forward, and note it in '
            'the payment ledger.\n'
        ),
    )
    return excess


def _paid_at_from_gateway(data):
    """Parse Paystack paid_at / paidAt; fall back to now if missing/unparseable."""
    raw = data.get('paid_at') or data.get('paidAt')
    if not raw or not isinstance(raw, str):
        return timezone.now()
    dt = parse_datetime(raw.replace('Z', '+00:00'))
    if dt is None:
        return timezone.now()
    if is_naive(dt):
        dt = make_aware(dt)
    return dt


def _supersede_pending_online_payments(invoice_ids):
    """
    Mark in-flight Paystack rows for these invoices as failed.

    A combined checkout that still has a sibling invoice pending is failed
    too, so an abandoned bundle cannot stay half-open. SUCCESS rows are
    left alone. Called inside the caller's transaction.
    """
    pending = Payment.objects.filter(
        invoice_id__in=list(invoice_ids),
        gateway=Payment.Gateway.PAYSTACK,
        status=Payment.Status.PENDING,
    )
    checkout_ids = list(
        pending.exclude(checkout_id__isnull=True).values_list('checkout_id', flat=True)
    )
    pending.update(status=Payment.Status.FAILED)
    if not checkout_ids:
        return
    PaymentCheckout.objects.filter(
        pk__in=checkout_ids,
        status=PaymentCheckout.Status.PENDING,
    ).update(status=PaymentCheckout.Status.FAILED)
    Payment.objects.filter(
        checkout_id__in=checkout_ids,
        gateway=Payment.Gateway.PAYSTACK,
        status=Payment.Status.PENDING,
    ).update(status=Payment.Status.FAILED)


def _verify_and_apply_checkout(reference):
    """
    Apply one Paystack transaction that covers several invoices.

    The Paystack reference is ``PaymentCheckout.reference``. Each child
    Payment credits its own invoice. The platform commission log is written
    once, for the checkout total, not once per invoice.
    """
    checkout = PaymentCheckout.objects.get(reference=reference)
    if checkout.status == PaymentCheckout.Status.SUCCESS:
        _record_platform_transaction_log(checkout)
        return checkout

    data = verify_transaction(checkout.reference)
    outcome, reason = _check_gateway_result(
        data,
        expected_kobo=naira_to_kobo(checkout.amount),
        expected_subaccount=checkout.subaccount_code,
    )
    if outcome == 'pending':
        return checkout

    with transaction.atomic():
        locked = PaymentCheckout.objects.select_for_update().get(pk=checkout.pk)
        if locked.status == PaymentCheckout.Status.SUCCESS:
            _record_platform_transaction_log(locked)
            return locked

        payments = list(
            Payment.objects.select_for_update()
            .filter(checkout=locked)
            .select_related('invoice')
            .order_by('pk')
        )
        if outcome != 'success':
            if outcome == 'mismatch':
                logger.warning(
                    'Paystack verify mismatch for reference=%s: %s',
                    locked.reference, reason,
                )
            locked.status = PaymentCheckout.Status.FAILED
            locked.save(update_fields=['status'])
            for payment in payments:
                if payment.status != Payment.Status.SUCCESS:
                    payment.status = Payment.Status.FAILED
                    payment.save(update_fields=['status'])
        else:
            paid_at = _paid_at_from_gateway(data)
            for payment in payments:
                if payment.status != Payment.Status.SUCCESS:
                    payment.status = Payment.Status.SUCCESS
                    payment.paid_at = paid_at
                    payment.save(update_fields=['status', 'paid_at'])
            by_invoice = {payment.invoice_id: payment for payment in payments}
            for invoice in (
                Invoice.objects.select_for_update()
                .filter(pk__in=list(by_invoice))
                .order_by('pk')
            ):
                recompute_invoice_payment_status(invoice)
                _flag_overpayment(by_invoice[invoice.pk], invoice)
            locked.status = PaymentCheckout.Status.SUCCESS
            locked.paid_at = paid_at
            locked.save(update_fields=['status', 'paid_at'])
            _record_platform_transaction_log(locked, data)

    if outcome == 'mismatch':
        raise PaymentAmountMismatch(
            'Verified payment does not match the payment on record.'
        )
    return locked


def verify_and_apply_payment(reference):
    """
    Single verify-and-apply entry point for Paystack payments.

    Signature (stable — Prompt 5's webhook must call this, not a copy)::

        verify_and_apply_payment(reference: str) -> Payment | PaymentCheckout

    A reference stored on Payment settles that one invoice. A reference
    stored on PaymentCheckout settles every invoice in that combined
    checkout. Callers (return-flow and webhook) pass the Paystack
    reference through unchanged.

    Callers:
      * Prompt 4 return-flow: ``POST /api/finance/payments/verify/``
        looks up the Payment, checks the parent is linked to the student,
        then calls this.
      * Prompt 5 webhook: after HMAC on raw ``request.body``, public-schema
        SubaccountTenantMap lookup, and ``schema_context(tenant.schema_name)``,
        call ``verify_and_apply_payment(reference)``. Do not duplicate verify /
        amount-match / SUCCESS apply / invoice recompute in the webhook.

    Behaviour:
      1. Load Payment by unique ``reference`` (the tenant/invoice mapping).
      2. If ``status`` is already SUCCESS, return immediately — applying
         the same reference twice must not double-count.
      3. GET /transaction/verify/:reference (server-side; never trust the
         frontend redirect).
      4. Compare Paystack ``data.amount`` (integer kobo) to
         ``naira_to_kobo(Payment.amount)``.
      5. On success + match: mark SUCCESS, set ``paid_at``, then
         ``recompute_invoice_payment_status(invoice)``, then write
         ``PlatformTransactionLog`` (public schema). The log is the
         platform commission ledger — webhook and return-flow share this
         write because they share this function.
      6. On non-success gateway status: mark FAILED; invoice is unchanged
         because only SUCCESS totals count.

    Raises Payment.DoesNotExist when the reference matches neither a
    Payment nor a PaymentCheckout, plus PaystackError, PaymentAmountMismatch,
    and ValidationError (non-paystack gateway — cash/transfer must not
    call this).
    """
    if PaymentCheckout.objects.filter(reference=reference).exists():
        return _verify_and_apply_checkout(reference)

    payment = Payment.objects.select_related('invoice').get(reference=reference)

    if payment.gateway != Payment.Gateway.PAYSTACK:
        raise ValidationError(
            {'detail': 'This payment cannot be verified with the online gateway.'}
        )

    if payment.status == Payment.Status.SUCCESS:
        _record_platform_transaction_log(payment)
        return payment
    if payment.status == Payment.Status.REVERSED:
        raise ValidationError({'detail': 'This payment was reversed.'})

    data = verify_transaction(payment.reference)
    outcome, reason = _check_gateway_result(
        data,
        expected_kobo=naira_to_kobo(payment.amount),
        expected_subaccount=payment.subaccount_code,
    )
    if outcome == 'pending':
        # Not final at Paystack yet; leave the row pending (audit M-4).
        return payment

    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status == Payment.Status.SUCCESS:
            _record_platform_transaction_log(locked)
            return locked

        if outcome == 'failed':
            locked.status = Payment.Status.FAILED
            locked.save(update_fields=['status'])
            return locked

        if outcome == 'mismatch':
            logger.warning(
                'Paystack verify mismatch for reference=%s: %s',
                locked.reference, reason,
            )
            locked.status = Payment.Status.FAILED
            locked.save(update_fields=['status'])
        else:
            # A row superseded by a newer checkout (status=failed) is still
            # credited when Paystack says it was paid: the money moved.
            # _flag_overpayment records any excess (audit H-5).
            invoice = Invoice.objects.select_for_update().get(pk=locked.invoice_id)
            locked.status = Payment.Status.SUCCESS
            locked.paid_at = _paid_at_from_gateway(data)
            locked.save(update_fields=['status', 'paid_at'])
            recompute_invoice_payment_status(invoice)
            _flag_overpayment(locked, invoice)
            _record_platform_transaction_log(locked, data)

    # Raise after the atomic block commits so FAILED is persisted — raising
    # inside atomic would roll the status update back to pending.
    if outcome == 'mismatch':
        raise PaymentAmountMismatch(
            'Verified payment does not match the payment on record.'
        )
    return locked


def check_online_payment_with_gateway(*, payment, actor):
    """
    Staff "Check with Paystack" for one online payment.

    Runs the same ``verify_and_apply_payment`` as the parent redirect and
    the webhook, so a paid checkout is credited exactly once. If Paystack
    still says ``abandoned`` and the checkout is older than
    ``ABANDONED_AFTER``, the attempt is marked failed so it stops showing
    as pending; a late success is still credited by the webhook, which
    credits failed rows when Paystack says the money moved.

    Returns ``{'outcome', 'gateway_status', 'message'}``. Raises
    ValidationError for manual or reversed payments and PaystackError when
    Paystack cannot be reached.
    """
    from finance.paystack import verify_transaction

    if payment.gateway != Payment.Gateway.PAYSTACK:
        raise ValidationError({'detail': 'Only online (Paystack) payments can be checked.'})
    if payment.status == Payment.Status.REVERSED:
        raise ValidationError({'detail': 'This payment was reversed.'})

    before = payment.status
    checkout = payment.checkout
    reference = checkout.reference if checkout is not None else payment.reference
    gateway_status = ''
    outcome = None

    if before == Payment.Status.SUCCESS:
        outcome, message = 'already_paid', 'Already paid; nothing to change.'
    else:
        try:
            verify_and_apply_payment(reference)
        except PaymentAmountMismatch:
            outcome = 'mismatch'
        payment.refresh_from_db()
        if outcome == 'mismatch':
            message = (
                "Paystack's amount or account does not match this payment, so it "
                'was marked failed and not credited. Report it to Kowe support.'
            )
        elif payment.status == Payment.Status.SUCCESS:
            outcome, message = 'paid', 'Paystack confirms the payment. The invoice has been credited.'
        elif payment.status == Payment.Status.FAILED and before != Payment.Status.FAILED:
            outcome, message = 'failed', 'Paystack says this payment failed. Nothing was credited.'
        else:
            gateway_status = (verify_transaction(reference).get('status') or '').lower()
            started = checkout.created_at if checkout is not None else payment.created_at
            stale = timezone.now() - started > ABANDONED_AFTER
            if (
                gateway_status == 'abandoned'
                and stale
                and payment.status == Payment.Status.PENDING
            ):
                with transaction.atomic():
                    rows = Payment.objects.select_for_update().filter(
                        **({'checkout': checkout} if checkout is not None else {'pk': payment.pk}),
                        status=Payment.Status.PENDING,
                    )
                    for row in rows:
                        row.status = Payment.Status.FAILED
                        row.save(update_fields=['status'])
                    if checkout is not None:
                        PaymentCheckout.objects.filter(
                            pk=checkout.pk, status=PaymentCheckout.Status.PENDING,
                        ).update(status=PaymentCheckout.Status.FAILED)
                payment.refresh_from_db()
                outcome = 'abandoned'
                message = (
                    'The parent left the Paystack checkout without paying, so it is now '
                    'marked failed. If the money arrives later it is still credited.'
                )
            elif payment.status == Payment.Status.FAILED:
                outcome = 'failed'
                message = 'Paystack has no successful payment for this attempt. Nothing changed.'
            else:
                outcome = 'pending'
                message = (
                    f'Paystack has not finished this payment yet (status: {gateway_status or "unknown"}). '
                    'Check again later.'
                )

    audit(
        FinanceAuditLog.Action.GATEWAY_CHECKED,
        actor=actor,
        invoice_id=payment.invoice_id,
        payment_id=payment.pk,
        amount=payment.amount,
        reference=reference,
        before=before,
        after=payment.status,
        outcome=outcome,
        gateway_status=gateway_status or None,
    )
    return {'outcome': outcome, 'gateway_status': gateway_status, 'message': message}


def _new_payment_reference():
    """
    Random Paystack-safe reference (alphanumeric + underscore).

    We do NOT encode tenant/invoice into the string: Paystack's charset is
    ``[A-Za-z0-9-._=]`` only, packing UUIDs/schema names is brittle, a
    random token does not leak invoice IDs, and the Payment row is the
    mapping Prompt 5/8 will look up by unique ``reference``.
    """
    return f'pay_{uuid.uuid4().hex}'


def _new_manual_payment_reference():
    """
    Unique reference for bursar-recorded cash/transfer.

    Prefixed ``manual-`` so it cannot collide with Paystack ``pay_`` tokens
    while still sitting on the same unique ``Payment.reference`` column.
    """
    return f'manual-{uuid.uuid4().hex}'


@transaction.atomic
def record_manual_payment(
    *, invoice, amount, method, recorded_by, notes='', idempotency_key=None,
):
    """
    Bursar/admin asserts cash or bank transfer was received.

    Creates a SUCCESS Payment with ``gateway='manual'`` (no Paystack call)
    and then calls ``recompute_invoice_payment_status`` — the same invoice
    status writer Prompts 4 and 5 use after a verified online payment.

    Do **not** send cash through the Paystack verify-and-apply path: that
    function is gateway verify + kobo amount-match. Cash is not a Paystack
    transaction and does not write ``PlatformTransactionLog``.

    ``amount`` is required Decimal naira. Installments are in MVP: any
    0.01 ≤ amount ≤ outstanding is accepted. Already-paid invoices and
    amounts above outstanding are rejected.

    ``idempotency_key`` (audit M-7): a retry with the same key returns the
    first recording instead of creating a second receipt; that returned
    payment has ``replayed = True``.

    Raises ValidationError for amount / method / already-paid cases.
    """
    if method not in Payment.Method.values:
        raise ValidationError({'method': 'Choose cash or bank_transfer.'})

    locked = Invoice.objects.select_for_update().get(pk=invoice.pk)

    if idempotency_key:
        previous = Payment.objects.filter(idempotency_key=idempotency_key).first()
        if previous is not None:
            if previous.invoice_id != locked.pk or previous.gateway != Payment.Gateway.MANUAL:
                raise ValidationError(
                    {'idempotency_key': 'This key was already used for another payment.'}
                )
            previous.replayed = True
            return previous

    if locked.status == Invoice.Status.CANCELLED:
        raise ValidationError({'detail': 'This invoice was cancelled and cannot be paid.'})
    outstanding = invoice_outstanding(locked)
    if outstanding <= 0:
        raise ValidationError({'detail': 'This invoice is already paid in full.'})

    charge = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    charge = charge.quantize(Decimal('0.01'))
    if charge <= 0:
        raise ValidationError({'amount': 'Amount must be greater than zero.'})
    if charge > outstanding:
        raise ValidationError(
            {
                'amount': (
                    f'Amount exceeds the outstanding balance of {outstanding}.'
                )
            }
        )

    payment = Payment.objects.create(
        invoice=locked,
        amount=charge,
        reference=_new_manual_payment_reference(),
        status=Payment.Status.SUCCESS,
        gateway=Payment.Gateway.MANUAL,
        method=method,
        initiated_by=None,
        recorded_by=recorded_by,
        notes=notes or '',
        idempotency_key=idempotency_key or None,
        paid_at=timezone.now(),
    )
    recompute_invoice_payment_status(locked)
    audit(
        FinanceAuditLog.Action.MANUAL_PAYMENT_RECORDED,
        actor=recorded_by,
        invoice_id=locked.pk,
        payment_id=payment.pk,
        amount=charge,
        method=method,
        reference=payment.reference,
    )
    payment.replayed = False
    return payment


@transaction.atomic
def reverse_manual_payment(*, payment, reversed_by, reason):
    """
    Void a manual receipt recorded in error (audit M-7).

    Only successful manual payments can be reversed. Paystack payments are
    refunded through Paystack, not here. The row is kept with status
    ``reversed`` so the ledger shows what happened; the invoice status is
    recomputed from the remaining successful payments.
    """
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError({'reason': 'Give a reason for the reversal.'})
    locked = Payment.objects.select_for_update().get(pk=payment.pk)
    if locked.gateway == Payment.Gateway.CREDIT:
        raise ValidationError({'detail': 'A carried-over credit cannot be reversed.'})
    if locked.gateway != Payment.Gateway.MANUAL:
        raise ValidationError(
            {'detail': 'Online payments are refunded through Paystack, not reversed here.'}
        )
    if locked.status != Payment.Status.SUCCESS:
        raise ValidationError({'detail': 'Only a successful payment can be reversed.'})
    invoice = Invoice.objects.select_for_update().get(pk=locked.invoice_id)
    if (
        invoice.overpayment_resolutions.exists()
        and successful_paid_total(invoice) - locked.amount < invoice.total_amount
    ):
        raise ValidationError({
            'detail': (
                'Part of this invoice\'s overpayment was already carried over or refunded, '
                'so this receipt can no longer be reversed. Contact support to correct it.'
            ),
        })
    locked.status = Payment.Status.REVERSED
    locked.reversed_by = reversed_by
    locked.reversed_at = timezone.now()
    locked.reversal_reason = reason
    locked.save(update_fields=['status', 'reversed_by', 'reversed_at', 'reversal_reason'])
    # A new receipt version stamped REVERSED; the original stays on record.
    queue_receipt_storage(locked.pk)
    recompute_invoice_payment_status(invoice)
    audit(
        FinanceAuditLog.Action.PAYMENT_REVERSED,
        actor=reversed_by,
        invoice_id=invoice.pk,
        payment_id=locked.pk,
        amount=locked.amount,
        reference=locked.reference,
        reason=reason,
    )
    analytics.capture_actor_on_commit(
        'payment_reversed',
        actor=reversed_by,
        properties={'amount_ngn': float(locked.amount)},
    )
    return locked


# Parent fees result page on the school's own subdomain (tenant app route
# app/(parent)/parent/fees/result). Paystack appends ?trxref=&reference=.
PAYMENT_RESULT_PATH = '/parent/fees/result'


def payment_return_url() -> str | None:
    """
    Where Paystack sends the parent after paying or cancelling.

    Built only from the current school and TENANT_FRONTEND_ORIGIN_TEMPLATE,
    never from request headers, so it can't be turned into an open redirect.
    None outside a school schema (Paystack then falls back to its own page).
    """
    from platform_admin.tenancy import frontend_origin_for_tenant, is_public_schema_name

    tenant = getattr(connection, 'tenant', None)
    if tenant is None or is_public_schema_name(connection.schema_name):
        return None
    return f'{frontend_origin_for_tenant(tenant)}{PAYMENT_RESULT_PATH}'


def initialize_invoice_payment(*, invoice, parent, amount=None):
    """
    Start a Paystack checkout for ``invoice`` on behalf of ``parent``.

    ``amount`` is optional Decimal naira; omitted/None means "pay the
    outstanding balance in full". Partial amounts are allowed (MVP
    installment decision) as long as 0.01 <= amount <= outstanding.

    Creates a pending Payment, then calls Paystack. Does NOT change
    Invoice.status and does NOT set Payment.status to success.

    If a pending Paystack checkout already exists for this invoice it is
    superseded (marked failed) so a parent who closed the tab can retry
    without locking the balance. Only SUCCESS payments reduce outstanding.

    Raises OnlinePaymentsUnavailable when the school has no active
    verified SchoolPaymentAccount. Raises ValidationError for amount /
    already-paid / zero-outstanding cases. Raises PaystackError on
    gateway failure (the pending row is then marked failed).
    """
    account = get_active_payment_account()
    if account is None:
        raise OnlinePaymentsUnavailable(
            'Online fee payment is not available until this school '
            'verifies a settlement account. Pay at the bursar in the meantime.'
        )
    if not parent.email:
        raise ValidationError({'detail': 'A parent email is required to start checkout.'})

    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if locked.status == Invoice.Status.CANCELLED:
            raise ValidationError({'detail': 'This invoice was cancelled and cannot be paid.'})
        outstanding = invoice_outstanding(locked)
        if outstanding <= 0:
            raise ValidationError({'detail': 'This invoice is already paid in full.'})

        if amount is None:
            charge = outstanding
        else:
            charge = amount if isinstance(amount, Decimal) else Decimal(str(amount))
            charge = charge.quantize(Decimal('0.01'))

        if charge <= 0:
            raise ValidationError({'amount': 'Amount must be greater than zero.'})
        if charge > outstanding:
            raise ValidationError(
                {
                    'amount': (
                        f'Amount exceeds the outstanding balance of {outstanding}.'
                    )
                }
            )

        # One in-flight Paystack checkout per invoice. Abandoned tabs must
        # not block a retry; SUCCESS rows are untouched. A combined checkout
        # that includes this invoice is failed with its other pending rows.
        _supersede_pending_online_payments([locked.pk])

        payment = Payment.objects.create(
            invoice=locked,
            amount=charge,
            reference=_new_payment_reference(),
            status=Payment.Status.PENDING,
            gateway=Payment.Gateway.PAYSTACK,
            initiated_by=parent,
            subaccount_code=account.subaccount_code,
            paid_at=None,
        )

    try:
        data = initialize_transaction(
            email=parent.email,
            amount_naira=payment.amount,
            reference=payment.reference,
            subaccount=account.subaccount_code,
            metadata={
                'invoice_id': str(locked.id),
                'student_id': str(locked.student_id),
            },
            callback_url=payment_return_url(),
        )
    except Exception:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=['status'])
        raise

    authorization_url = data.get('authorization_url')
    if not authorization_url:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=['status'])
        raise ValidationError(
            {'detail': 'Gateway did not return a checkout URL; payment not started.'}
        )

    # Invoice.status stays as it was (unpaid / partially_paid). Paid_at
    # stays null. Prompt 4/5 (verify/webhook) mark Paystack success;
    # Prompt 6 records cash/transfer as SUCCESS without going through here.
    return payment, data


def initialize_invoices_payment(*, invoices, parent):
    """
    Start one Paystack checkout that pays the outstanding balance of each
    invoice in ``invoices``.

    Every invoice is charged in full (its current outstanding). Partial
    amounts stay on the single-invoice path. Each invoice gets a pending
    Payment linked to one PaymentCheckout; Paystack is called with the
    checkout reference and the sum. Invoice status does not change until
    verify or the webhook applies that reference.

    Raises OnlinePaymentsUnavailable, ValidationError, PaystackError.
    """
    account = get_active_payment_account()
    if account is None:
        raise OnlinePaymentsUnavailable(
            'Online fee payment is not available until this school '
            'verifies a settlement account. Pay at the bursar in the meantime.'
        )
    if not parent.email:
        raise ValidationError({'detail': 'A parent email is required to start checkout.'})

    ordered = []
    seen = set()
    for invoice in invoices:
        if invoice.pk in seen:
            continue
        seen.add(invoice.pk)
        ordered.append(invoice)
    if len(ordered) < 2:
        raise ValidationError(
            {'invoices': 'Select at least two invoices, or pay a single invoice.'}
        )

    with transaction.atomic():
        locked_rows = {
            row.pk: row
            for row in Invoice.objects.select_for_update().filter(
                pk__in=[invoice.pk for invoice in ordered]
            )
        }
        charges = []
        for invoice in ordered:
            locked = locked_rows[invoice.pk]
            if locked.status == Invoice.Status.CANCELLED:
                raise ValidationError(
                    {'detail': 'One of these invoices was cancelled and cannot be paid.'}
                )
            outstanding = invoice_outstanding(locked)
            if outstanding <= 0:
                raise ValidationError(
                    {'detail': 'One of these invoices is already paid in full.'}
                )
            charges.append((locked, outstanding))

        _supersede_pending_online_payments([locked.pk for locked, _amount in charges])

        total = sum((amount for _locked, amount in charges), Decimal('0.00'))
        checkout = PaymentCheckout.objects.create(
            reference=_new_payment_reference(),
            amount=total,
            status=PaymentCheckout.Status.PENDING,
            initiated_by=parent,
            subaccount_code=account.subaccount_code,
        )
        payments = [
            Payment.objects.create(
                invoice=locked,
                checkout=checkout,
                amount=amount,
                reference=_new_payment_reference(),
                status=Payment.Status.PENDING,
                gateway=Payment.Gateway.PAYSTACK,
                initiated_by=parent,
                subaccount_code=account.subaccount_code,
                paid_at=None,
            )
            for locked, amount in charges
        ]

    try:
        data = initialize_transaction(
            email=parent.email,
            amount_naira=checkout.amount,
            reference=checkout.reference,
            subaccount=account.subaccount_code,
            metadata={
                'checkout_id': str(checkout.id),
                'invoice_ids': ','.join(str(payment.invoice_id) for payment in payments),
            },
            callback_url=payment_return_url(),
        )
    except Exception:
        checkout.status = PaymentCheckout.Status.FAILED
        checkout.save(update_fields=['status'])
        Payment.objects.filter(checkout=checkout).update(status=Payment.Status.FAILED)
        raise

    authorization_url = data.get('authorization_url')
    if not authorization_url:
        checkout.status = PaymentCheckout.Status.FAILED
        checkout.save(update_fields=['status'])
        Payment.objects.filter(checkout=checkout).update(status=Payment.Status.FAILED)
        raise ValidationError(
            {'detail': 'Gateway did not return a checkout URL; payment not started.'}
        )
    return checkout, payments, data


# ---------------------------------------------------------------------------
# School collection dashboard (Prompt 7)
# ---------------------------------------------------------------------------


def _collection_rate(collected, invoiced):
    if invoiced is None or invoiced <= 0:
        return Decimal('0.00')
    return (collected * Decimal('100') / invoiced).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )


def _bucket_totals():
    return {
        'invoiced_total': Decimal('0.00'),
        'collected_total': Decimal('0.00'),
        'outstanding_total': Decimal('0.00'),
        'overpaid_total': Decimal('0.00'),
        'invoice_count': 0,
        'paid_count': 0,
        'partially_paid_count': 0,
        'unpaid_count': 0,
    }


def _add_invoice_to_bucket(bucket, *, total_amount, collected, status):
    outstanding = total_amount - collected
    if outstanding < 0:
        bucket['overpaid_total'] += -outstanding
        outstanding = Decimal('0.00')
    bucket['invoiced_total'] += total_amount
    bucket['collected_total'] += collected
    bucket['outstanding_total'] += outstanding
    bucket['invoice_count'] += 1
    if status == Invoice.Status.PAID:
        bucket['paid_count'] += 1
    elif status == Invoice.Status.PARTIALLY_PAID:
        bucket['partially_paid_count'] += 1
    else:
        bucket['unpaid_count'] += 1


def _finalize_bucket(bucket):
    invoiced = bucket['invoiced_total']
    collected = bucket['collected_total']
    return {
        **bucket,
        'invoiced_total': invoiced.quantize(Decimal('0.01')),
        'collected_total': collected.quantize(Decimal('0.01')),
        'outstanding_total': bucket['outstanding_total'].quantize(Decimal('0.01')),
        'overpaid_total': bucket['overpaid_total'].quantize(Decimal('0.01')),
        'collection_rate': _collection_rate(collected, invoiced),
    }


def current_active_term():
    from academics.models import Term

    return Term.objects.filter(is_active=True).select_related('session').first()


def collection_dashboard_for_term(term):
    """
    Outstanding balance, collection rate (collected vs invoiced), by class.

    Current-term school dashboard for admin/bursar. Manual and Paystack
    SUCCESS payments both count — this is collections, not platform
    commission. Grouping uses the student's Enrollment.class_level for
    the same term as the invoice.
    """
    from academics.models import Enrollment

    invoices = list(
        Invoice.objects.filter(term=term)
        .exclude(status=Invoice.Status.CANCELLED)
        .annotate(amount_paid_total=paid_amount_annotation())
        .values(
            'id', 'student_id', 'total_amount', 'amount_paid_total', 'status', 'is_optional',
            'student__first_name', 'student__last_name', 'student__admission_number',
        )
    )
    enrollments = {
        row['student_id']: row
        for row in Enrollment.objects.filter(term=term).values(
            'student_id', 'class_level_id', 'class_level__name'
        )
    }

    overall = _bucket_totals()
    by_class = {}
    class_order = []
    overpaid = []

    for inv in invoices:
        collected = inv['amount_paid_total'] or Decimal('0.00')
        if inv['is_optional'] and not collected:
            continue  # an optional fee nobody has paid is not billed or owed
        # An optional fee counts as billed only as far as it was paid.
        total, _owed = counted_amounts(
            total=inv['total_amount'], paid=collected, is_optional=inv['is_optional'],
        )
        if collected > total:
            placed = enrollments.get(inv['student_id'])
            overpaid.append({
                'invoice_id': str(inv['id']),
                'student_name': f"{inv['student__last_name']}, {inv['student__first_name']}",
                'admission_number': inv['student__admission_number'],
                'class_level_name': placed['class_level__name'] if placed else None,
                'total_amount': total,
                'amount_paid': collected,
                'overpaid_amount': (collected - total).quantize(Decimal('0.01')),
            })
        _add_invoice_to_bucket(
            overall, total_amount=total, collected=collected, status=inv['status']
        )
        enrollment = enrollments.get(inv['student_id'])
        if enrollment is None:
            key = None
            name = 'Unassigned'
        else:
            key = enrollment['class_level_id']
            name = enrollment['class_level__name']
        if key not in by_class:
            by_class[key] = {**_bucket_totals(), 'class_level_id': key, 'class_level_name': name}
            class_order.append(key)
        _add_invoice_to_bucket(
            by_class[key],
            total_amount=total,
            collected=collected,
            status=inv['status'],
        )

    # Stable class order by name (Unassigned last).
    named = sorted(
        (k for k in class_order if k is not None),
        key=lambda k: by_class[k]['class_level_name'],
    )
    ordered_keys = named + ([None] if None in by_class else [])

    overpaid.sort(key=lambda row: row['overpaid_amount'], reverse=True)
    return {
        'term': term,
        'overall': _finalize_bucket(overall),
        # Invoices paid above their total, largest first (money to refund or carry).
        'overpaid_invoices': overpaid,
        'by_class': [
            {
                'class_level_id': (
                    str(by_class[k]['class_level_id'])
                    if by_class[k]['class_level_id'] is not None
                    else None
                ),
                'class_level_name': by_class[k]['class_level_name'],
                **{
                    key: value
                    for key, value in _finalize_bucket(by_class[k]).items()
                    if key not in ('class_level_id', 'class_level_name')
                },
            }
            for k in ordered_keys
        ],
    }
