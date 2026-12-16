from django.urls import path

from platform_admin.signup_views import (
    SignupAddressCheckView,
    SignupCreateView,
    SignupResendView,
    SignupRetryView,
    SignupStartView,
    SignupStatusView,
    SignupVerifyView,
)

urlpatterns = [
    path('start/', SignupStartView.as_view(), name='signup-start'),
    path('resend/', SignupResendView.as_view(), name='signup-resend'),
    path('verify/', SignupVerifyView.as_view(), name='signup-verify'),
    path('address-check/', SignupAddressCheckView.as_view(), name='signup-address-check'),
    path('create/', SignupCreateView.as_view(), name='signup-create'),
    path('status/', SignupStatusView.as_view(), name='signup-status'),
    path('retry/', SignupRetryView.as_view(), name='signup-retry'),
]
