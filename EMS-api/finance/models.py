import uuid

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


class SchoolPaymentAccount(models.Model):
    """
    The school's verified settlement account for online fee collection.

    At most one live row and one pending row per gateway per school (tenant
    schema): while a replacement waits for approval, the old account keeps
    taking payments. A row is only created after BOTH Paystack calls succeed server-side:

      1. GET /bank/resolve  — confirms the account exists and returns the
         bank-registered account_name (fraud/typo guardrail; the stored
         account_name is always Paystack's resolved value, never admin input).
      2. POST /subaccount   — registers the split-payment subaccount using
         the platform secret key; the returned subaccount_code is what
         Prompt 3's transaction initialization will route payments through.

    ``platform_commission_pct`` maps to Paystack's ``percentage_charge``:
    the share of each transaction that stays with the PLATFORM (main)
    account; the remainder settles directly to this school's bank account.

    Money-safety: only the last four digits of the account number are kept.
    The full number is sent to Paystack once, at onboarding, and never
    stored (audit L-4).

    Approval (audit C-2): a new row is ``is_verified`` (Paystack resolved
    it) but ``is_active=False`` until a platform admin compares the
    bank-registered ``account_name`` with the school and approves it.
    Online checkout stays off until then.
    """

    class Gateway(models.TextChoices):
        PAYSTACK = 'paystack', 'Paystack'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gateway = models.CharField(
        max_length=20,
        choices=Gateway.choices,
        default=Gateway.PAYSTACK,
    )
    subaccount_code = models.CharField(
        max_length=100,
        help_text='Paystack subaccount code (ACCT_...) returned by POST /subaccount.',
    )
    bank_name = models.CharField(max_length=100)
    bank_code = models.CharField(max_length=20)
    account_number_last4 = models.CharField(max_length=4, blank=True, default='')
    account_name = models.CharField(
        max_length=255,
        help_text='Bank-registered name resolved via GET /bank/resolve — not admin input.',
    )
    platform_commission_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        help_text=(
            "Percentage of each transaction retained by the platform "
            "(Paystack subaccount percentage_charge)."
        ),
    )
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_accounts_created',
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_accounts_approved',
        null=True,
        blank=True,
        help_text='Platform admin who approved this settlement account.',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # A school admin asked the platform team to change bank details. The
    # account keeps working until its replacement is approved.
    change_requested_at = models.DateTimeField(null=True, blank=True)
    change_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_account_change_requests',
        null=True,
        blank=True,
    )
    change_request_note = models.TextField(blank=True, default='')
    # The platform team confirmed the request: the school may submit new
    # details. Set on the old (still active) account.
    change_released_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            # One live account per gateway, plus at most one waiting for
            # approval. Changing bank details goes through a change request
            # the platform team releases; the school then submits new
            # details, which replace the live account on approval.
            models.UniqueConstraint(
                fields=['gateway'],
                condition=models.Q(is_active=True),
                name='uniq_active_payment_account',
            ),
            models.UniqueConstraint(
                fields=['gateway'],
                condition=models.Q(is_active=False),
                name='uniq_pending_payment_account',
            ),
        ]

    def __str__(self):
        return f'{self.get_gateway_display()} {self.subaccount_code} ({self.bank_name})'

    @property
    def masked_account_number(self):
        return f'****{self.account_number_last4}' if self.account_number_last4 else ''

    @property
    def approval_status(self):
        if self.is_active:
            return 'approved'
        return 'pending_approval'


class FeeStructure(models.Model):
    """
    A single billable fee item for a term.

    ``class_level`` set: only that class (e.g. JSS1 / 1st term / Tuition).
    ``class_level`` null: every class in the term (textbook, uniform, bus).

    ``is_optional``: billed to everyone, but the parent may choose not to
    pay it (uniform, bus fare). It goes on its own invoice, marked
    optional, and an unpaid optional invoice is never counted as owed:
    not in balances, arrears, defaulters, reminders or transcript checks.

    Invoice generation bills class fees as one itemized invoice and each
    school-wide fee as its own invoice, so a parent can pay them separately
    or together. Amounts are Decimal end-to-end — never float.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    class_level = models.ForeignKey(
        'academics.ClassLevel',
        on_delete=models.PROTECT,
        related_name='fee_structures',
        null=True,
        blank=True,
        help_text='Empty means the fee applies to every class in the term.',
    )
    term = models.ForeignKey(
        'academics.Term',
        on_delete=models.PROTECT,
        related_name='fee_structures',
    )
    name = models.CharField(
        max_length=100,
        help_text='What the charge is for, e.g. "Tuition", "PTA Levy", "Sports Fee".',
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    is_optional = models.BooleanField(default=False)

    class Meta:
        ordering = ['term', 'class_level', 'name']
        constraints = [
            # No two fee items with the same name for the same class+term —
            # a duplicate would silently double-bill every invoice generated.
            # PostgreSQL treats NULL class_level as distinct, so school-wide
            # fees need their own constraint below.
            models.UniqueConstraint(
                fields=['class_level', 'term', 'name'],
                name='uniq_feestructure_class_term_name',
            ),
            models.UniqueConstraint(
                fields=['term', 'name'],
                condition=models.Q(class_level__isnull=True),
                name='uniq_feestructure_schoolwide_term_name',
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='feestructure_amount_positive',
            ),
        ]

    def __str__(self):
        return f'{self.name} — {self.class_level} ({self.term}): {self.amount}'


class Invoice(models.Model):
    """
    A student's bill. Class fees for a term share one itemized invoice.
    Each school-wide fee (no class level) is its own invoice for that term,
    so it can be paid on its own or in the same Paystack checkout.

    Status lifecycle, driven by cumulative *successful* Payments only:
      unpaid → partially_paid → paid
    (Prompt 3 initialize never marks money received; Prompts 4/5 verify
    online payments, Prompt 6 records cash/transfer. All three must call
    the same ``recompute_invoice_payment_status`` helper.)

    Partial/installment payments ARE in MVP scope — Nigerian K-12 term
    fees are routinely settled in part-payments. Online initialize accepts
    any amount up to the outstanding balance; invoice status follows the
    cumulative success total, not "one checkout = paid".
    Invoices are always created 'unpaid'.
    """

    class Status(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PARTIALLY_PAID = 'partially_paid', 'Partially paid'
        PAID = 'paid', 'Paid'
        # Billed in error. Kept for the trail; left out of every total and
        # can't be paid. Only an invoice with no successful payment.
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        'academics.Student',
        on_delete=models.PROTECT,
        related_name='invoices',
    )
    term = models.ForeignKey(
        'academics.Term',
        on_delete=models.PROTECT,
        related_name='invoices',
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    # One optional fee (see FeeStructure.is_optional). Counted as owed only
    # as far as it has been paid; see services.counted_amounts.
    is_optional = models.BooleanField(default=False, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNPAID,
        db_index=True,
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='invoices_cancelled',
        null=True,
        blank=True,
    )
    cancel_reason = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name='invoice_total_amount_non_negative',
            ),
        ]

    def __str__(self):
        return f'Invoice {self.student} ({self.term}) — {self.total_amount} [{self.status}]'


class InvoiceLineItem(models.Model):
    """
    Itemized breakdown of an Invoice.

    ``fee``: one row per FeeStructure item. ``amount`` is a snapshot of the
    fee at generation time: editing a FeeStructure later must not silently
    change already-issued invoices.
    ``adjustment``: a discount, scholarship or waiver (negative amount),
    linked to its FeeAdjustment.
    ``charge``: a one-off line an admin added to this invoice.

    A removed line stays for the trail (``removed_at`` set) and no longer
    counts in the invoice total. Generate treats it as billed, so a fee an
    admin took off is not billed again.
    """

    class Kind(models.TextChoices):
        FEE = 'fee', 'Fee'
        ADJUSTMENT = 'adjustment', 'Discount'
        CHARGE = 'charge', 'Extra charge'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name='line_items',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.FEE)
    fee_structure = models.ForeignKey(
        FeeStructure,
        on_delete=models.PROTECT,
        related_name='invoice_line_items',
        null=True,
        blank=True,
    )
    adjustment = models.ForeignKey(
        'FeeAdjustment',
        on_delete=models.PROTECT,
        related_name='line_items',
        null=True,
        blank=True,
    )
    description = models.CharField(max_length=150, blank=True, default='')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='invoice_lines_added',
        null=True,
        blank=True,
    )
    added_reason = models.CharField(max_length=300, blank=True, default='')
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='invoice_lines_removed',
        null=True,
        blank=True,
    )
    removed_reason = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        ordering = ['invoice', 'kind', 'fee_structure__name', 'created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['invoice', 'fee_structure'],
                condition=models.Q(fee_structure__isnull=False),
                name='uniq_lineitem_invoice_feestructure',
            ),
            models.CheckConstraint(
                condition=(
                    (models.Q(kind='fee') & models.Q(fee_structure__isnull=False) & models.Q(amount__gte=0))
                    | (models.Q(kind='adjustment') & models.Q(adjustment__isnull=False) & models.Q(amount__lte=0))
                    | (models.Q(kind='charge') & models.Q(amount__gt=0))
                ),
                name='lineitem_kind_fields_consistent',
            ),
        ]

    @property
    def name(self):
        if self.kind == self.Kind.FEE and self.fee_structure_id:
            return self.fee_structure.name
        return self.description

    def __str__(self):
        return f'{self.name}: {self.amount} (invoice {self.invoice_id})'


class PaymentCheckout(models.Model):
    """
    One Paystack transaction that settles two or more invoices.

    The Paystack reference lives here. Each invoice still gets its own
    Payment row (the amount that credits that invoice), linked through
    ``checkout``. Single-invoice checkouts do not use this model: their
    Paystack reference stays on Payment, which is what verify and the
    webhook already look up.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESS = 'success', 'Success'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    subaccount_code = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text='Subaccount the checkout was initialized against; verify must match it.',
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_checkouts_initiated',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='paymentcheckout_amount_positive',
            ),
        ]

    def __str__(self):
        return f'{self.reference} {self.amount} [{self.status}]'



class FeeAdjustment(models.Model):
    """
    A discount, scholarship or waiver for one student in one term.

    A bursar proposes, an admin approves (an admin's own entry is approved
    at once). Once approved it becomes a negative line on the student's
    invoice: the invoice holding ``fee_structure`` when one is given,
    otherwise the class-fees invoice. If the invoice doesn't exist yet,
    Generate adds the line when it bills the student.
    """

    class Kind(models.TextChoices):
        DISCOUNT = 'discount', 'Discount'
        SCHOLARSHIP = 'scholarship', 'Scholarship'
        WAIVER = 'waiver', 'Waiver'

    class Method(models.TextChoices):
        PERCENT = 'percent', 'Percentage'
        FIXED = 'fixed', 'Fixed amount'

    class Status(models.TextChoices):
        PROPOSED = 'proposed', 'Waiting for approval'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Removed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        'academics.Student', on_delete=models.PROTECT, related_name='fee_adjustments',
    )
    term = models.ForeignKey(
        'academics.Term', on_delete=models.PROTECT, related_name='fee_adjustments',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    method = models.CharField(max_length=10, choices=Method.choices)
    value = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text='Percent (0–100) or naira, by method.',
    )
    fee_structure = models.ForeignKey(
        FeeStructure, on_delete=models.PROTECT, related_name='adjustments',
        null=True, blank=True,
        help_text='Only this fee; empty means the whole class-fees invoice.',
    )
    reason = models.CharField(max_length=300)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PROPOSED, db_index=True,
    )
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='fee_adjustments_proposed',
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='fee_adjustments_decided',
        null=True, blank=True,
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(value__gt=0)
                & (models.Q(method='fixed') | models.Q(value__lte=100)),
                name='feeadjustment_value_in_range',
            ),
        ]

    def describe(self):
        amount = f'{self.value.normalize():f}%' if self.method == self.Method.PERCENT else f'₦{self.value:,.2f}'
        target = f' on {self.fee_structure.name}' if self.fee_structure_id else ''
        return f'{self.get_kind_display()} {amount}{target}'

    def __str__(self):
        return f'{self.describe()} for {self.student} ({self.term})'


class Payment(models.Model):
    """
    One attempted (or completed) payment against an Invoice.

    Online (gateway=paystack): created ``pending`` by Prompt 3's initialize
    endpoint. ``success`` / ``failed`` and ``paid_at`` are set only after
    server-side Paystack verification (Prompt 4) or webhook (Prompt 5) —
    never because the frontend redirected back from checkout.

    ``reference`` is a random Paystack-safe token stored on this row. The
    (tenant, invoice) mapping lives here rather than being packed into the
    reference string: Paystack only allows alphanumeric plus ``-._=``, a
    random token cannot leak invoice IDs, and Prompt 8's double-webhook
    idempotency is this unique constraint (second apply of the same
    reference is a no-op, not a double-credit).

    Manual cash/transfer (Prompt 6): created already ``success`` with
    ``gateway='manual'``. The bursar is asserting the money was received —
    there is no Paystack verify. Invoice status still goes through the
    single writer ``recompute_invoice_payment_status``.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESS = 'success', 'Success'
        FAILED = 'failed', 'Failed'
        # A manual receipt voided by an admin. Never counts toward paid.
        REVERSED = 'reversed', 'Reversed'

    class Gateway(models.TextChoices):
        PAYSTACK = 'paystack', 'Paystack'
        MANUAL = 'manual', 'Manual'
        # Overpayment carried over from another invoice of the same student
        # (item 10d). Not new money: collections reports leave it out.
        CREDIT = 'credit', 'Credit'

    class Method(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK_TRANSFER = 'bank_transfer', 'Bank transfer'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name='payments',
    )
    checkout = models.ForeignKey(
        PaymentCheckout,
        on_delete=models.PROTECT,
        related_name='payments',
        null=True,
        blank=True,
        help_text='Set when this row is one invoice inside a combined Paystack checkout.',
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    gateway = models.CharField(
        max_length=20,
        choices=Gateway.choices,
        default=Gateway.PAYSTACK,
    )
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        null=True,
        blank=True,
        help_text='How a manual payment was received. Null for Paystack checkouts.',
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payments_initiated',
        null=True,
        blank=True,
        help_text='The parent who started this online checkout. Null for manual recordings.',
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payments_recorded',
        null=True,
        blank=True,
        help_text='Bursar/admin who recorded a cash or bank-transfer payment.',
    )
    notes = models.TextField(blank=True, default='')
    subaccount_code = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text='Subaccount a Paystack payment was initialized against.',
    )
    idempotency_key = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        unique=True,
        help_text='Client key for manual recordings; a retry returns the same row.',
    )
    overpayment_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Part of this payment that took the invoice above its total.',
    )
    reversed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payments_reversed',
        null=True,
        blank=True,
    )
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversal_reason = models.TextField(blank=True, default='')
    receipt_number = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        help_text='Sequential per school and year (RCT-2026-00001), set when the payment succeeds.',
    )
    receipt_issued_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When the receipt number was assigned. Printed on the receipt, so every render matches.',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='payment_amount_positive',
            ),
            # Paystack rows are parent-initiated checkouts. Manual rows are
            # bursar-asserted receipts (method required, no parent initiator).
            models.CheckConstraint(
                condition=(
                    (
                        models.Q(gateway='paystack')
                        & models.Q(initiated_by__isnull=False)
                        & models.Q(recorded_by__isnull=True)
                        & models.Q(method__isnull=True)
                    )
                    | (
                        models.Q(gateway='manual')
                        & models.Q(initiated_by__isnull=True)
                        & models.Q(recorded_by__isnull=False)
                        & models.Q(method__in=['cash', 'bank_transfer'])
                    )
                    | (
                        models.Q(gateway='credit')
                        & models.Q(initiated_by__isnull=True)
                        & models.Q(recorded_by__isnull=False)
                        & models.Q(method__isnull=True)
                    )
                ),
                name='payment_gateway_fields_consistent',
            ),
        ]

    def __str__(self):
        return f'{self.reference} {self.amount} [{self.status}]'

    def save(self, *args, **kwargs):
        # Every path to success (manual receipt, Paystack verify, webhook)
        # saves the row, so numbering here covers them all. A number is
        # never reused: a reversed payment keeps its number.
        issuing = self.status == self.Status.SUCCESS and not self.receipt_number
        if issuing:
            self.receipt_number = next_receipt_number(self.paid_at or timezone.now())
            self.receipt_issued_at = timezone.now()
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = {*update_fields, 'receipt_number', 'receipt_issued_at'}
        super().save(*args, **kwargs)
        if issuing:
            queue_receipt_storage(self.pk)


def queue_receipt_storage(payment_id):
    """Store the receipt PDF (a new version) after commit, on the pdf queue.

    Called when a receipt is issued and when it is reversed. robust: a
    broker error never fails the payment; downloads fall back to a live
    render and store it.
    """
    from django.db import connection

    schema_name = connection.schema_name

    def _enqueue():
        from documents.tasks import store_receipt

        store_receipt.delay(str(payment_id), schema_name)

    transaction.on_commit(_enqueue, robust=True)


class OverpaymentResolution(models.Model):
    """
    Money taken off an overpaid invoice (item 10d): carried to another
    invoice of the same student as a ``credit`` payment, or refunded.

    The source invoice's paid total is its successful payments minus these
    rows, so a resolved overpayment stops showing as overpaid and the money
    is never counted twice.
    """

    class Kind(models.TextChoices):
        CREDIT = 'credit', 'Carried to another invoice'
        REFUND = 'refund', 'Refunded'

    class RefundMethod(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK_TRANSFER = 'bank_transfer', 'Bank transfer'
        PAYSTACK = 'paystack', 'Paystack refund'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name='overpayment_resolutions',
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    credit_payment = models.OneToOneField(
        Payment, on_delete=models.PROTECT, null=True, blank=True,
        related_name='credit_source',
        help_text='The credit payment created on the target invoice.',
    )
    refund_method = models.CharField(max_length=20, choices=RefundMethod.choices, blank=True, default='')
    refund_reference = models.CharField(max_length=100, blank=True, default='')
    reason = models.CharField(max_length=300, blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='resolution_amount_positive'),
            models.CheckConstraint(
                condition=(
                    (models.Q(kind='credit') & models.Q(credit_payment__isnull=False))
                    | (models.Q(kind='refund') & models.Q(credit_payment__isnull=True) & ~models.Q(refund_method=''))
                ),
                name='resolution_kind_fields_consistent',
            ),
        ]

    def __str__(self):
        return f'{self.kind} {self.amount} from {self.source_invoice_id}'


class ReversalRequest(models.Model):
    """A bursar's request that an admin reverse a manual receipt (item 10i)."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting'
        APPROVED = 'approved', 'Reversed'
        DECLINED = 'declined', 'Declined'
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name='reversal_requests')
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+',
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['payment'], condition=models.Q(status='pending'),
                name='one_pending_reversal_request_per_payment',
            ),
        ]

    def __str__(self):
        return f'Reversal of {self.payment_id} [{self.status}]'


class ReceiptSequence(models.Model):
    """Last receipt number issued per calendar year (tenant schema)."""

    year = models.PositiveIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'{self.year}: {self.last_number}'


def next_receipt_number(when) -> str:
    """
    Allocate the next receipt number for ``when``'s year.

    The sequence row is locked, so concurrent payments get distinct
    numbers; if the payment's transaction rolls back, so does the increment.
    """
    year = timezone.localtime(when).year if timezone.is_aware(when) else when.year
    with transaction.atomic():
        ReceiptSequence.objects.get_or_create(year=year)
        sequence = ReceiptSequence.objects.select_for_update().get(year=year)
        sequence.last_number += 1
        sequence.save(update_fields=['last_number'])
    return f'RCT-{year}-{sequence.last_number:05d}'


class FinanceAuditLog(models.Model):
    """
    Append-only record of money-affecting actions in this school (audit M-7).

    Written by finance services, never edited. Grades and attendance have
    their own audit tables; this is the equivalent for fees and payments.
    """

    class Action(models.TextChoices):
        MANUAL_PAYMENT_RECORDED = 'manual_payment_recorded', 'Manual payment recorded'
        PAYMENT_REVERSED = 'payment_reversed', 'Payment reversed'
        OVERPAYMENT_DETECTED = 'overpayment_detected', 'Overpayment detected'
        PAYMENT_ACCOUNT_SUBMITTED = 'payment_account_submitted', 'Payment account submitted'
        PAYMENT_ACCOUNT_APPROVED = 'payment_account_approved', 'Payment account approved'
        PAYMENT_ACCOUNT_REJECTED = 'payment_account_rejected', 'Payment account rejected'
        PAYMENT_ACCOUNT_CHANGE_REQUESTED = (
            'payment_account_change_requested', 'Payment account change requested'
        )
        PAYMENT_ACCOUNT_CHANGE_WITHDRAWN = (
            'payment_account_change_withdrawn', 'Payment account change withdrawn'
        )
        PAYMENT_ACCOUNT_RELEASED = 'payment_account_released', 'Payment account released for new details'
        FEE_STRUCTURE_CREATED = 'fee_structure_created', 'Fee structure created'
        FEE_STRUCTURE_UPDATED = 'fee_structure_updated', 'Fee structure updated'
        FEE_STRUCTURE_DELETED = 'fee_structure_deleted', 'Fee structure deleted'
        GATEWAY_CHECKED = 'gateway_checked', 'Checked with Paystack'
        REMINDERS_SENT = 'reminders_sent', 'Fee reminders sent'
        DATA_EXPORTED = 'data_exported', 'List downloaded'
        ADJUSTMENT_PROPOSED = 'adjustment_proposed', 'Discount proposed'
        ADJUSTMENT_APPROVED = 'adjustment_approved', 'Discount approved'
        ADJUSTMENT_REJECTED = 'adjustment_rejected', 'Discount rejected'
        ADJUSTMENT_REMOVED = 'adjustment_removed', 'Discount removed'
        INVOICE_CANCELLED = 'invoice_cancelled', 'Invoice cancelled'
        LINE_REMOVED = 'line_removed', 'Invoice line removed'
        LINE_ADDED = 'line_added', 'Invoice line added'
        OVERPAYMENT_CREDITED = 'overpayment_credited', 'Overpayment carried to another invoice'
        OVERPAYMENT_REFUNDED = 'overpayment_refunded', 'Overpayment refunded'
        REVERSAL_REQUESTED = 'reversal_requested', 'Reversal requested'
        REVERSAL_REQUEST_DECLINED = 'reversal_request_declined', 'Reversal request declined'
        RECEIPT_SENT = 'receipt_sent', 'Receipt sent to parent'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=40, choices=Action.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='finance_audit_entries',
        null=True,
        blank=True,
        help_text='Null for system actions (webhook / verify).',
    )
    invoice_id = models.UUIDField(null=True, blank=True, db_index=True)
    payment_id = models.UUIDField(null=True, blank=True, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} {self.amount or ""} {self.created_at:%Y-%m-%d}'
