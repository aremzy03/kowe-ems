from django.urls import path

from platform_admin.views import (
    PlatformPaymentAccountApproveView,
    PlatformPaymentAccountListView,
    PlatformPaymentAccountRejectView,
    PlatformRevenueOverviewView,
    PlatformTenantListView,
    PlatformWebhookLogListView,
)

urlpatterns = [
    path(
        'payment-accounts/',
        PlatformPaymentAccountListView.as_view(),
        name='platform-payment-account-list',
    ),
    path(
        'payment-accounts/<str:schema_name>/approve/',
        PlatformPaymentAccountApproveView.as_view(),
        name='platform-payment-account-approve',
    ),
    path(
        'payment-accounts/<str:schema_name>/reject/',
        PlatformPaymentAccountRejectView.as_view(),
        name='platform-payment-account-reject',
    ),
    path(
        'revenue/',
        PlatformRevenueOverviewView.as_view(),
        name='platform-revenue-overview',
    ),
    path(
        'tenants/',
        PlatformTenantListView.as_view(),
        name='platform-tenant-list',
    ),
    path(
        'webhooks/',
        PlatformWebhookLogListView.as_view(),
        name='platform-webhook-log-list',
    ),
]
