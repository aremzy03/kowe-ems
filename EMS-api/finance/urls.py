from django.urls import include, path
from rest_framework.routers import DefaultRouter

from finance.adjustment_views import (
    FeeAdjustmentApproveView,
    FeeAdjustmentListView,
    FeeAdjustmentRejectView,
    FeeAdjustmentRemoveView,
    FinanceStudentSearchView,
    InvoiceCancelView,
    InvoiceLineAddView,
    InvoiceLineRemoveView,
    UnbilledFeesView,
)
from finance.overpayment_views import (
    InvoiceOverpaymentView,
    OverpaidInvoiceListView,
    OverpaymentCreditView,
    OverpaymentRefundView,
)
from finance.reports import ArrearsView, CollectionsReportView, StudentFeeHistoryView
from finance.request_views import (
    PaymentReversalRequestView,
    ReversalRequestApproveView,
    ReversalRequestDeclineView,
    ReversalRequestListView,
    SendReceiptView,
)
from finance.defaulters import DefaulterRemindView, DefaultersView
from finance.exports import FeesOwedExportView, InvoiceExportView, PaymentExportView

from finance.views import (
    CheckGatewayPaymentView,
    CollectionDashboardView,
    FeeStructureViewSet,
    FinanceAuditLogListView,
    InitializePaymentView,
    InvoiceGenerateView,
    MyInvoicesView,
    MyPaymentCheckView,
    MyPaymentReceiptView,
    RecordManualPaymentView,
    ReversePaymentView,
    PaymentAccountChangeRequestView,
    PaymentAccountLookupView,
    SchoolPaymentAccountView,
    SettlementBankListView,
    StaffInvoiceDetailView,
    StaffInvoiceListView,
    StaffPaymentDetailView,
    StaffPaymentListView,
    StaffPaymentReceiptView,
    VerifyPaymentView,
)

router = DefaultRouter()
router.register('fee-structures', FeeStructureViewSet, basename='fee-structure')

urlpatterns = [
    path('exports/invoices/', InvoiceExportView.as_view(), name='finance-export-invoices'),
    path('exports/payments/', PaymentExportView.as_view(), name='finance-export-payments'),
    path('exports/owed/', FeesOwedExportView.as_view(), name='finance-export-owed'),
    path('defaulters/', DefaultersView.as_view(), name='finance-defaulters'),
    # Before the router: "unbilled" would otherwise read as a fee-structure id.
    path('fee-structures/unbilled/', UnbilledFeesView.as_view(), name='finance-unbilled-fees'),
    path('adjustments/', FeeAdjustmentListView.as_view(), name='finance-adjustments'),
    path('students/', FinanceStudentSearchView.as_view(), name='finance-student-search'),
    path('adjustments/<uuid:pk>/approve/', FeeAdjustmentApproveView.as_view(), name='finance-adjustment-approve'),
    path('adjustments/<uuid:pk>/reject/', FeeAdjustmentRejectView.as_view(), name='finance-adjustment-reject'),
    path('adjustments/<uuid:pk>/remove/', FeeAdjustmentRemoveView.as_view(), name='finance-adjustment-remove'),
    path('reports/collections/', CollectionsReportView.as_view(), name='finance-report-collections'),
    path('dashboard/arrears/', ArrearsView.as_view(), name='finance-arrears'),
    path('students/<uuid:pk>/fees/', StudentFeeHistoryView.as_view(), name='finance-student-fees'),
    path('payments/<uuid:pk>/send-receipt/', SendReceiptView.as_view(), name='finance-payment-send-receipt'),
    path(
        'payments/<uuid:pk>/reversal-request/',
        PaymentReversalRequestView.as_view(),
        name='finance-payment-reversal-request',
    ),
    path('reversal-requests/', ReversalRequestListView.as_view(), name='finance-reversal-requests'),
    path(
        'reversal-requests/<uuid:pk>/approve/',
        ReversalRequestApproveView.as_view(),
        name='finance-reversal-request-approve',
    ),
    path(
        'reversal-requests/<uuid:pk>/decline/',
        ReversalRequestDeclineView.as_view(),
        name='finance-reversal-request-decline',
    ),
    path('overpayments/', OverpaidInvoiceListView.as_view(), name='finance-overpayments'),
    path('invoices/<uuid:pk>/overpayment/', InvoiceOverpaymentView.as_view(), name='finance-invoice-overpayment'),
    path(
        'invoices/<uuid:pk>/overpayment/credit/',
        OverpaymentCreditView.as_view(),
        name='finance-overpayment-credit',
    ),
    path(
        'invoices/<uuid:pk>/overpayment/refund/',
        OverpaymentRefundView.as_view(),
        name='finance-overpayment-refund',
    ),
    path('invoices/<uuid:pk>/cancel/', InvoiceCancelView.as_view(), name='finance-invoice-cancel'),
    path('invoices/<uuid:pk>/lines/', InvoiceLineAddView.as_view(), name='finance-invoice-line-add'),
    path(
        'invoices/<uuid:pk>/lines/<uuid:line_id>/remove/',
        InvoiceLineRemoveView.as_view(),
        name='finance-invoice-line-remove',
    ),
    path(
        'defaulters/remind/',
        DefaulterRemindView.as_view(),
        name='finance-defaulters-remind',
    ),
    path(
        'payment-account/',
        SchoolPaymentAccountView.as_view(),
        name='finance-payment-account',
    ),
    path(
        'payment-account/lookup/',
        PaymentAccountLookupView.as_view(),
        name='finance-payment-account-lookup',
    ),
    path('banks/', SettlementBankListView.as_view(), name='finance-banks'),
    path(
        'payment-account/change-request/',
        PaymentAccountChangeRequestView.as_view(),
        name='finance-payment-account-change-request',
    ),
    path(
        'invoices/generate/',
        InvoiceGenerateView.as_view(),
        name='finance-invoice-generate',
    ),
    path(
        'invoices/<uuid:pk>/',
        StaffInvoiceDetailView.as_view(),
        name='finance-invoice-detail',
    ),
    path(
        'invoices/',
        StaffInvoiceListView.as_view(),
        name='finance-invoice-list',
    ),
    path(
        'my-invoices/',
        MyInvoicesView.as_view(),
        name='finance-my-invoices',
    ),
    path(
        'payments/initialize/',
        InitializePaymentView.as_view(),
        name='finance-payment-initialize',
    ),
    path(
        'payments/verify/',
        VerifyPaymentView.as_view(),
        name='finance-payment-verify',
    ),
    path(
        'payments/manual/',
        RecordManualPaymentView.as_view(),
        name='finance-payment-manual',
    ),
    path(
        'payments/<uuid:pk>/check-gateway/',
        CheckGatewayPaymentView.as_view(),
        name='finance-payment-check-gateway',
    ),
    path(
        'payments/<uuid:pk>/receipt/',
        StaffPaymentReceiptView.as_view(),
        name='finance-payment-receipt',
    ),
    path(
        'my-payments/<uuid:pk>/check/',
        MyPaymentCheckView.as_view(),
        name='finance-my-payment-check',
    ),
    path(
        'my-payments/<uuid:pk>/receipt/',
        MyPaymentReceiptView.as_view(),
        name='finance-my-payment-receipt',
    ),
    path(
        'payments/<uuid:pk>/reverse/',
        ReversePaymentView.as_view(),
        name='finance-payment-reverse',
    ),
    path(
        'audit-logs/',
        FinanceAuditLogListView.as_view(),
        name='finance-audit-log-list',
    ),
    path(
        'payments/<uuid:pk>/',
        StaffPaymentDetailView.as_view(),
        name='finance-payment-detail',
    ),
    path(
        'payments/',
        StaffPaymentListView.as_view(),
        name='finance-payment-list',
    ),
    path(
        'dashboard/collections/',
        CollectionDashboardView.as_view(),
        name='finance-collection-dashboard',
    ),
    path('', include(router.urls)),
]
