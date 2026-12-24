from django.urls import path

from accounts.views import (
    AnalyticsConsentView,
    CookieTokenLogoutView,
    CookieTokenObtainPairView,
    CookieTokenRefreshView,
    CookieTokenVerifyView,
    CsrfTokenView,
    CurrentUserView,
    DeleteAccountView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    SignupHandoffView,
    TwoFactorEnrollConfirmView,
    TwoFactorEnrollView,
    TwoFactorReenrollConfirmView,
    TwoFactorReenrollView,
    TwoFactorStatusView,
    TwoFactorVerifyView,
)

urlpatterns = [
    path('csrf/', CsrfTokenView.as_view(), name='auth-csrf'),
    path('me/', CurrentUserView.as_view(), name='auth-me'),
    path(
        'analytics-consent/',
        AnalyticsConsentView.as_view(),
        name='auth-analytics-consent',
    ),
    path('delete-account/', DeleteAccountView.as_view(), name='auth-delete-account'),
    path('login/', CookieTokenObtainPairView.as_view(), name='auth-login'),
    path('refresh/', CookieTokenRefreshView.as_view(), name='auth-refresh'),
    path('logout/', CookieTokenLogoutView.as_view(), name='auth-logout'),
    path('verify/', CookieTokenVerifyView.as_view(), name='auth-verify'),
    path('handoff/', SignupHandoffView.as_view(), name='auth-handoff'),
    path(
        'password/reset/',
        PasswordResetRequestView.as_view(),
        name='auth-password-reset',
    ),
    path(
        'password/reset/confirm/',
        PasswordResetConfirmView.as_view(),
        name='auth-password-reset-confirm',
    ),
    path(
        'password/change/',
        PasswordChangeView.as_view(),
        name='auth-password-change',
    ),
    path('2fa/status/', TwoFactorStatusView.as_view(), name='auth-2fa-status'),
    path('2fa/reenroll/', TwoFactorReenrollView.as_view(), name='auth-2fa-reenroll'),
    path(
        '2fa/reenroll/confirm/',
        TwoFactorReenrollConfirmView.as_view(),
        name='auth-2fa-reenroll-confirm',
    ),
    path('2fa/verify/', TwoFactorVerifyView.as_view(), name='auth-2fa-verify'),
    path('2fa/enroll/', TwoFactorEnrollView.as_view(), name='auth-2fa-enroll'),
    path(
        '2fa/enroll/confirm/',
        TwoFactorEnrollConfirmView.as_view(),
        name='auth-2fa-enroll-confirm',
    ),
]
