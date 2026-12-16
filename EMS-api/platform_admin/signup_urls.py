from django.urls import path

from platform_admin.signup_views import SignupResendView, SignupStartView, SignupVerifyView

urlpatterns = [
    path('start/', SignupStartView.as_view(), name='signup-start'),
    path('resend/', SignupResendView.as_view(), name='signup-resend'),
    path('verify/', SignupVerifyView.as_view(), name='signup-verify'),
]
