from django.contrib import admin

from finance.models import (
    FeeAdjustment,
    FeeStructure,
    FinanceAuditLog,
    Invoice,
    InvoiceLineItem,
    OverpaymentResolution,
    Payment,
    PaymentCheckout,
    ReceiptSequence,
    ReversalRequest,
    SchoolPaymentAccount,
)


@admin.register(SchoolPaymentAccount)
class SchoolPaymentAccountAdmin(admin.ModelAdmin):
    list_display = (
        'gateway',
        'subaccount_code',
        'bank_name',
        'masked_account_number',
        'account_name',
        'platform_commission_pct',
        'is_verified',
        'is_active',
        'created_at',
    )
    list_filter = ('gateway', 'is_verified', 'is_active')
    search_fields = ('subaccount_code', 'bank_name', 'account_name')
    raw_id_fields = ('created_by', 'approved_by')
    # Activation goes through the platform approve endpoint so the webhook
    # map and audit log are written (audit C-2).
    readonly_fields = (
        'subaccount_code', 'account_name', 'account_number_last4',
        'is_verified', 'is_active', 'approved_by', 'approved_at', 'created_at',
    )

    @admin.display(description='Account number')
    def masked_account_number(self, obj):
        return obj.masked_account_number


@admin.register(FeeStructure)
class FeeStructureAdmin(admin.ModelAdmin):
    list_display = ('name', 'class_level', 'term', 'amount')
    list_filter = ('class_level', 'term')
    search_fields = ('name', 'class_level__name')


class InvoiceLineItemInline(admin.TabularInline):
    model = InvoiceLineItem
    extra = 0
    readonly_fields = ('fee_structure', 'amount')
    can_delete = False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('student', 'term', 'total_amount', 'status', 'created_at')
    list_filter = ('status', 'term')
    search_fields = (
        'student__admission_number',
        'student__first_name',
        'student__last_name',
    )
    # Status is derived from payments by recompute_invoice_payment_status;
    # editing it here would desync the ledger (audit M-7).
    readonly_fields = ('student', 'term', 'total_amount', 'status', 'created_at')
    inlines = [InvoiceLineItemInline]


@admin.register(InvoiceLineItem)
class InvoiceLineItemAdmin(admin.ModelAdmin):
    list_display = ('invoice', 'fee_structure', 'amount')
    list_filter = ('fee_structure__term', 'fee_structure__class_level')
    search_fields = (
        'fee_structure__name',
        'invoice__student__admission_number',
        'invoice__student__last_name',
        'invoice__student__first_name',
    )
    raw_id_fields = ('invoice', 'fee_structure')


@admin.register(PaymentCheckout)
class PaymentCheckoutAdmin(admin.ModelAdmin):
    list_display = ('reference', 'amount', 'status', 'paid_at', 'created_at')
    list_filter = ('status',)
    search_fields = ('reference',)
    raw_id_fields = ('initiated_by',)
    readonly_fields = (
        'reference', 'amount', 'status', 'subaccount_code', 'paid_at', 'created_at',
    )


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'reference',
        'receipt_number',
        'invoice',
        'amount',
        'status',
        'gateway',
        'method',
        'paid_at',
        'created_at',
    )
    list_filter = ('status', 'gateway', 'method')
    # Fully read-only: status changes go through verify / manual record /
    # reverse so the invoice status and audit log stay correct (audit M-7).
    readonly_fields = (
        'invoice',
        'checkout',
        'amount',
        'reference',
        'status',
        'gateway',
        'method',
        'initiated_by',
        'recorded_by',
        'notes',
        'subaccount_code',
        'idempotency_key',
        'overpayment_amount',
        'reversed_by',
        'reversed_at',
        'reversal_reason',
        'receipt_number',
        'paid_at',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    search_fields = (
        'reference',
        'receipt_number',
        'invoice__student__admission_number',
        'invoice__student__last_name',
    )


@admin.register(FinanceAuditLog)
class FinanceAuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'actor', 'amount', 'invoice_id', 'payment_id')
    list_filter = ('action',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReceiptSequence)
class ReceiptSequenceAdmin(admin.ModelAdmin):
    """Read-only: editing the counter could issue duplicate receipt numbers."""

    list_display = ('year', 'last_number')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FeeAdjustment)
class FeeAdjustmentAdmin(admin.ModelAdmin):
    """Read-only: discounts change money, so they go through the app's approval flow."""

    list_display = ('created_at', 'student', 'term', 'kind', 'method', 'value', 'status')
    list_filter = ('status', 'kind', 'term')
    search_fields = ('student__first_name', 'student__last_name', 'student__admission_number')
    raw_id_fields = ('student', 'term', 'fee_structure', 'proposed_by', 'decided_by')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(OverpaymentResolution)
class OverpaymentResolutionAdmin(admin.ModelAdmin):
    """Read-only: credits and refunds move money, so they go through the app."""

    list_display = ('created_at', 'source_invoice', 'kind', 'amount', 'refund_method', 'created_by')
    list_filter = ('kind', 'refund_method')
    raw_id_fields = ('source_invoice', 'credit_payment', 'created_by')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ReversalRequest)
class ReversalRequestAdmin(admin.ModelAdmin):
    """Read-only: admins answer requests in the app, where the reversal is logged."""

    list_display = ('created_at', 'payment', 'status', 'requested_by', 'decided_by')
    list_filter = ('status',)
    raw_id_fields = ('payment', 'requested_by', 'decided_by')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
