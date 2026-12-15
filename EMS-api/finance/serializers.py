from decimal import Decimal

from rest_framework import serializers

from academics.models import Arm, ClassLevel, Term
from finance.models import (
    FeeStructure,
    FinanceAuditLog,
    Invoice,
    InvoiceLineItem,
    Payment,
    SchoolPaymentAccount,
)
from finance.services import invoice_outstanding, successful_paid_total

_MONEY_FIELD = serializers.DecimalField(max_digits=12, decimal_places=2)


def _money_as_api_string(value):
    """Serialize Decimal naira the same way model DecimalFields do (string)."""
    if value is None:
        value = Decimal('0.00')
    return _MONEY_FIELD.to_representation(value)


class SchoolPaymentAccountSerializer(serializers.ModelSerializer):
    """
    Read serializer. ``account_number`` is the masked last four digits; the
    full number is never stored. ``approval_status`` is ``pending_approval``
    until a platform admin approves the account (audit C-2).
    """

    account_number = serializers.SerializerMethodField()
    approval_status = serializers.CharField(read_only=True)
    change_requested_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SchoolPaymentAccount
        fields = [
            'id',
            'gateway',
            'subaccount_code',
            'bank_name',
            'bank_code',
            'account_number',
            'account_name',
            'platform_commission_pct',
            'is_verified',
            'is_active',
            'approval_status',
            'approved_at',
            'change_requested_at',
            'change_request_note',
            'change_requested_by_name',
            'change_released_at',
            'created_at',
        ]
        read_only_fields = fields

    def get_account_number(self, obj):
        return obj.masked_account_number

    def get_change_requested_by_name(self, obj):
        user = obj.change_requested_by
        if user is None:
            return None
        return f'{user.first_name} {user.last_name}'.strip() or user.email


class PaymentAccountOnboardSerializer(serializers.Serializer):
    """
    Input for payment-account onboarding.

    Deliberately narrow: the admin supplies routing details only. The stored
    account_name always comes from Paystack's /bank/resolve response, and the
    commission percentage always comes from the platform-wide setting — a
    school admin can influence neither. ``account_name`` here is an optional
    extra guardrail: when provided it must match the resolved name.
    """

    bank_code = serializers.CharField(max_length=20)
    account_number = serializers.CharField(max_length=32, min_length=6)
    account_name = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text='Optional confirmation; must match the bank-resolved name.',
    )
    totp_code = serializers.CharField(
        min_length=6,
        max_length=8,
        trim_whitespace=True,
        help_text='Current code from the admin\'s authenticator app (step-up).',
    )

    def validate_account_number(self, value):
        if not value.isdigit():
            raise serializers.ValidationError('Account number must contain digits only.')
        return value

    def validate_bank_code(self, value):
        if not value.isdigit():
            raise serializers.ValidationError('Bank code must contain digits only.')
        return value


# ---------------------------------------------------------------------------
# Fee structures and invoicing (Prompt 2)
# ---------------------------------------------------------------------------


class FeeStructureSerializer(serializers.ModelSerializer):
    """Admin CRUD for fee items. Amount is Decimal (string in JSON) — never float."""

    class_level = serializers.PrimaryKeyRelatedField(
        queryset=ClassLevel.objects.all(),
        required=False,
        allow_null=True,
        help_text='Omit or null to bill every class in the term.',
    )
    class_level_name = serializers.CharField(
        source='class_level.name',
        read_only=True,
        allow_null=True,
    )
    # School order of the class (Nursery 1 before SS3), for sorting lists.
    class_level_order = serializers.IntegerField(
        source='class_level.order',
        read_only=True,
        allow_null=True,
    )
    term_name = serializers.CharField(source='term.name', read_only=True)
    session_name = serializers.CharField(source='term.session.name', read_only=True)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )

    class Meta:
        model = FeeStructure
        fields = (
            'id',
            'class_level',
            'class_level_name',
            'class_level_order',
            'term',
            'term_name',
            'session_name',
            'name',
            'amount',
            'is_optional',
            'is_billed',
        )
        read_only_fields = ('id', 'class_level_name', 'class_level_order', 'term_name', 'session_name', 'is_billed')

    is_billed = serializers.SerializerMethodField()

    def get_is_billed(self, obj):
        """On at least one invoice: it can no longer be deleted or made optional/required."""
        if hasattr(obj, 'billed_count'):
            return obj.billed_count > 0
        return obj.invoice_line_items.exists()

    def validate(self, attrs):
        instance = getattr(self, 'instance', None)
        if 'class_level' in attrs:
            class_level = attrs['class_level']
        else:
            class_level = instance.class_level if instance is not None else None
        term = attrs.get('term', instance.term if instance is not None else None)
        name = attrs.get('name', instance.name if instance is not None else None)
        if (
            instance is not None
            and 'is_optional' in attrs
            and attrs['is_optional'] != instance.is_optional
            and instance.invoice_line_items.exists()
        ):
            # Billed invoices keep the kind they were billed as; switching now
            # would make new bills differ from the ones parents already have.
            raise serializers.ValidationError({
                'is_optional': (
                    'This fee is already on invoices, so it cannot be switched between '
                    'optional and required. Add a new fee instead.'
                ),
            })
        if class_level is None and term is not None and name:
            existing = FeeStructure.objects.filter(
                class_level__isnull=True,
                term=term,
                name=name,
            )
            if instance is not None:
                existing = existing.exclude(pk=instance.pk)
            if existing.exists():
                raise serializers.ValidationError(
                    {
                        'name': (
                            'A school-wide fee with this name already exists for this term.'
                        )
                    }
                )
        return attrs


class InvoiceLineItemSerializer(serializers.ModelSerializer):
    """
    One itemized line: a fee (snapshotted amount), a discount (negative) or
    an extra charge. ``name`` is the fee name or the line's description.
    """

    name = serializers.CharField(read_only=True)
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)

    class Meta:
        model = InvoiceLineItem
        fields = ('id', 'kind', 'kind_label', 'fee_structure', 'adjustment', 'name', 'amount')
        read_only_fields = fields


class StaffInvoiceLineItemSerializer(InvoiceLineItemSerializer):
    """Staff view adds who changed the line and why."""

    added_by_name = serializers.SerializerMethodField()
    removed_by_name = serializers.SerializerMethodField()

    class Meta(InvoiceLineItemSerializer.Meta):
        fields = InvoiceLineItemSerializer.Meta.fields + (
            'added_by_name', 'added_reason', 'removed_at', 'removed_by_name', 'removed_reason',
        )
        read_only_fields = fields

    @staticmethod
    def _name(user):
        if user is None:
            return None
        return f'{user.first_name} {user.last_name}'.strip() or user.email

    def get_added_by_name(self, obj):
        return self._name(obj.added_by)

    def get_removed_by_name(self, obj):
        return self._name(obj.removed_by)


class InvoiceSerializer(serializers.ModelSerializer):
    """
    Read-only invoice representation with itemized line items and current
    payment status. Used for both the generation response (admin/bursar)
    and the parent-facing invoice list.
    """

    student_name = serializers.SerializerMethodField()
    admission_number = serializers.CharField(
        source='student.admission_number', read_only=True
    )
    term_name = serializers.CharField(source='term.name', read_only=True)
    session_name = serializers.CharField(source='term.session.name', read_only=True)
    line_items = serializers.SerializerMethodField()
    amount_paid = serializers.SerializerMethodField()
    outstanding_amount = serializers.SerializerMethodField()
    overpaid_amount = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = (
            'id',
            'student',
            'student_name',
            'admission_number',
            'term',
            'term_name',
            'session_name',
            'total_amount',
            'amount_paid',
            'outstanding_amount',
            'overpaid_amount',
            'status',
            'is_optional',
            'line_items',
            'created_at',
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        return f'{obj.student.last_name}, {obj.student.first_name}'

    def _paid(self, obj):
        if hasattr(obj, 'amount_paid_total'):
            return obj.amount_paid_total
        return successful_paid_total(obj)

    def get_overpaid_amount(self, obj):
        excess = self._paid(obj) - obj.total_amount
        return _money_as_api_string(excess if excess > 0 else Decimal('0.00'))

    def get_amount_paid(self, obj):
        # Prefer the list-view annotation to avoid N+1; fall back to a query.
        if hasattr(obj, 'amount_paid_total'):
            value = obj.amount_paid_total
        else:
            value = successful_paid_total(obj)
        return _money_as_api_string(value)

    def get_line_items(self, obj):
        # Prefetched rows filtered in Python; removed lines aren't on the bill.
        lines = [li for li in obj.line_items.all() if li.removed_at is None]
        lines.sort(key=lambda li: (li.kind != 'fee', li.kind, li.name))
        return InvoiceLineItemSerializer(lines, many=True).data

    def get_outstanding_amount(self, obj):
        if obj.status == Invoice.Status.CANCELLED:
            return _money_as_api_string(Decimal('0.00'))
        if hasattr(obj, 'amount_paid_total'):
            remaining = obj.total_amount - obj.amount_paid_total
            if remaining < 0:
                remaining = Decimal('0.00')
        else:
            remaining = invoice_outstanding(obj)
        return _money_as_api_string(remaining)


class InvoiceGenerateSerializer(serializers.Serializer):
    """Input for bulk invoice generation.

    ``class_level`` bills that class. Omit it, or send null, to bill every
    class with active enrollments in the term.
    """

    class_level = serializers.PrimaryKeyRelatedField(
        queryset=ClassLevel.objects.all(),
        required=False,
        allow_null=True,
    )
    term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.all())
    # Optional: bill only one arm of ``class_level``.
    arm = serializers.PrimaryKeyRelatedField(
        queryset=Arm.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        arm = attrs.get('arm')
        if arm is not None:
            class_level = attrs.get('class_level')
            if class_level is None:
                raise serializers.ValidationError(
                    {'arm': 'Choose a class before choosing an arm.'}
                )
            if arm.class_level_id != class_level.pk:
                raise serializers.ValidationError(
                    {'arm': f'This arm is not part of {class_level.name}.'}
                )
        return attrs


MAX_COMBINED_INVOICES = 20


class InitializePaymentSerializer(serializers.Serializer):
    """
    Parent starts Paystack checkout.

    One invoice: ``invoice`` plus optional ``amount`` (naira). Omitted
    amount pays the outstanding balance. A provided amount must be a
    positive Decimal no greater than that outstanding balance.

    Several invoices: ``invoices`` (at least two). Each is paid in full
    for its current outstanding balance, in one Paystack charge. ``amount``
    is not accepted on a combined checkout.
    """

    invoice = serializers.PrimaryKeyRelatedField(
        queryset=Invoice.objects.all(),
        required=False,
        allow_null=True,
    )
    invoices = serializers.PrimaryKeyRelatedField(
        queryset=Invoice.objects.all(),
        many=True,
        required=False,
    )
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        invoice = attrs.get('invoice')
        invoices = attrs.get('invoices') or []
        amount = attrs.get('amount')
        if invoice is not None and invoices:
            raise serializers.ValidationError(
                'Send either invoice or invoices, not both.'
            )
        if invoice is None and not invoices:
            raise serializers.ValidationError('Choose an invoice to pay.')
        if invoices:
            if amount is not None:
                raise serializers.ValidationError(
                    {
                        'amount': (
                            'A combined payment pays each invoice in full. '
                            'Omit amount.'
                        )
                    }
                )
            ids = [item.id for item in invoices]
            if len(ids) != len(set(ids)):
                raise serializers.ValidationError(
                    {'invoices': 'Each invoice can only be included once.'}
                )
            if len(invoices) < 2:
                raise serializers.ValidationError(
                    {
                        'invoices': (
                            'Select at least two invoices, or send a single invoice.'
                        )
                    }
                )
            if len(invoices) > MAX_COMBINED_INVOICES:
                raise serializers.ValidationError(
                    {
                        'invoices': (
                            f'Pay at most {MAX_COMBINED_INVOICES} invoices in one checkout.'
                        )
                    }
                )
        return attrs


class VerifyPaymentSerializer(serializers.Serializer):
    """Frontend return-flow: the Paystack reference from the checkout redirect."""

    reference = serializers.CharField(max_length=100)


class RecordManualPaymentSerializer(serializers.Serializer):
    """
    Bursar/admin records cash or bank transfer against an invoice.

    Amount is required Decimal naira (installments in MVP). Method is how
    the money arrived. Notes are optional audit text.
    """

    invoice = serializers.PrimaryKeyRelatedField(queryset=Invoice.objects.all())
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
        max_length=2000,
    )
    idempotency_key = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=64,
        help_text='Client-generated key; resending it returns the first recording.',
    )


class ReversePaymentSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=2000)


class InvoiceNestedPaymentSerializer(serializers.ModelSerializer):
    """
    Thin payment row nested on invoice retrieve / parent my-invoices.

    Status here is the payment's own status (pending / success / failed).
    Invoice ``amount_paid`` / ``status`` still count SUCCESS rows only —
    a pending Paystack checkout must not look like money received.
    """

    initiated_by_email = serializers.SerializerMethodField()
    recorded_by_email = serializers.SerializerMethodField()
    pending_reversal = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            'pending_reversal',
            'id',
            'amount',
            'reference',
            'status',
            'gateway',
            'method',
            'initiated_by',
            'initiated_by_email',
            'recorded_by',
            'recorded_by_email',
            'notes',
            'overpayment_amount',
            'reversed_at',
            'reversal_reason',
            'receipt_number',
            'paid_at',
            'created_at',
        )
        read_only_fields = fields

    def get_initiated_by_email(self, obj):
        user = obj.initiated_by
        return user.email if user is not None else None

    def get_recorded_by_email(self, obj):
        user = obj.recorded_by
        return user.email if user is not None else None

    def get_pending_reversal(self, obj):
        """A bursar's waiting reversal request (item 10i), or None."""
        for row in obj.reversal_requests.all():
            if row.status == 'pending':
                user = row.requested_by
                return {
                    'id': str(row.pk),
                    'reason': row.reason,
                    'requested_by_name': (user.get_full_name() or user.email) if user else None,
                    'requested_by_id': str(row.requested_by_id),
                    'created_at': row.created_at,
                }
        return None


class PaymentSerializer(InvoiceNestedPaymentSerializer):
    """Staff ledger row: payment plus the student / term on its invoice."""

    student = serializers.UUIDField(source='invoice.student_id', read_only=True)
    student_name = serializers.SerializerMethodField()
    admission_number = serializers.CharField(
        source='invoice.student.admission_number', read_only=True
    )
    term = serializers.UUIDField(source='invoice.term_id', read_only=True)
    term_name = serializers.CharField(source='invoice.term.name', read_only=True)
    session_name = serializers.CharField(
        source='invoice.term.session.name', read_only=True
    )

    class Meta(InvoiceNestedPaymentSerializer.Meta):
        fields = InvoiceNestedPaymentSerializer.Meta.fields + (
            'invoice',
            'student',
            'student_name',
            'admission_number',
            'term',
            'term_name',
            'session_name',
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        student = obj.invoice.student
        return f'{student.last_name}, {student.first_name}'


class InvoiceDetailSerializer(InvoiceSerializer):
    """
    Invoice retrieve (staff): itemized charges, every related payment, the
    removed lines and cancellation details for the trail.
    """

    payments = InvoiceNestedPaymentSerializer(many=True, read_only=True)
    removed_lines = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()
    overpayment_resolutions = serializers.SerializerMethodField()

    class Meta(InvoiceSerializer.Meta):
        fields = InvoiceSerializer.Meta.fields + (
            'payments', 'removed_lines', 'cancelled_at', 'cancelled_by_name', 'cancel_reason',
            'overpayment_resolutions',
        )
        read_only_fields = fields

    def get_line_items(self, obj):
        lines = [li for li in obj.line_items.all() if li.removed_at is None]
        lines.sort(key=lambda li: (li.kind != 'fee', li.kind, li.name))
        return StaffInvoiceLineItemSerializer(lines, many=True).data

    def get_removed_lines(self, obj):
        lines = [li for li in obj.line_items.all() if li.removed_at is not None]
        return StaffInvoiceLineItemSerializer(lines, many=True).data

    def get_overpayment_resolutions(self, obj):
        rows = obj.overpayment_resolutions.select_related(
            'created_by', 'credit_payment__invoice__term__session',
        )
        return OverpaymentResolutionSerializer(rows, many=True).data

    def get_cancelled_by_name(self, obj):
        return StaffInvoiceLineItemSerializer._name(obj.cancelled_by)


def _person(user):
    if user is None:
        return None
    return user.get_full_name() or user.email


class OverpaymentResolutionSerializer(serializers.ModelSerializer):
    """Overpayment carried to another invoice or refunded (item 10d)."""

    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    refund_method_label = serializers.CharField(source='get_refund_method_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    target_invoice = serializers.SerializerMethodField()
    target_term_name = serializers.SerializerMethodField()
    receipt_number = serializers.SerializerMethodField()

    class Meta:
        from finance.models import OverpaymentResolution

        model = OverpaymentResolution
        fields = (
            'id', 'kind', 'kind_label', 'amount', 'refund_method', 'refund_method_label',
            'refund_reference', 'reason', 'created_by_name', 'created_at',
            'target_invoice', 'target_term_name', 'receipt_number',
        )
        read_only_fields = fields

    def get_created_by_name(self, obj):
        return _person(obj.created_by)

    def get_target_invoice(self, obj):
        return str(obj.credit_payment.invoice_id) if obj.credit_payment_id else None

    def get_target_term_name(self, obj):
        return str(obj.credit_payment.invoice.term) if obj.credit_payment_id else None

    def get_receipt_number(self, obj):
        return obj.credit_payment.receipt_number if obj.credit_payment_id else None



class ParentPaymentSerializer(serializers.ModelSerializer):
    """
    Payment row as a parent sees it (audit M-6).

    No staff user IDs or emails, no internal bursar notes, no other
    guardian's email.
    """

    class Meta:
        model = Payment
        fields = (
            'id',
            'amount',
            'reference',
            'status',
            'gateway',
            'method',
            'receipt_number',
            'paid_at',
            'created_at',
        )
        read_only_fields = fields


class ParentInvoiceSerializer(InvoiceSerializer):
    payments = ParentPaymentSerializer(many=True, read_only=True)

    class Meta(InvoiceSerializer.Meta):
        fields = InvoiceSerializer.Meta.fields + ('payments',)
        read_only_fields = fields


class FinanceAuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.SerializerMethodField()
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = FinanceAuditLog
        fields = (
            'id',
            'action',
            'actor',
            'actor_email',
            'actor_name',
            'invoice_id',
            'payment_id',
            'amount',
            'details',
            'created_at',
        )
        read_only_fields = fields

    def get_actor_email(self, obj):
        return obj.actor.email if obj.actor_id else None

    def get_actor_name(self, obj):
        if not obj.actor_id:
            return None
        name = f'{obj.actor.first_name} {obj.actor.last_name}'.strip()
        return name or obj.actor.email
