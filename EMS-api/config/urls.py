"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from academics.activity import ActivityFeedView
from config import health
from finance.webhooks import paystack_webhook

if getattr(settings, 'ADMIN_REQUIRE_OTP', False):
    # Superusers need a confirmed TOTP device, not just a password (M-11).
    from django_otp.admin import OTPAdminSite

    admin.site.__class__ = OTPAdminSite

urlpatterns = [
    # Health first: no tenant, auth or throttling (see config/health.py).
    path('api/health/', health.health, name='health'),
    path('api/health/ready/', health.ready, name='health-ready'),
    path(settings.DJANGO_ADMIN_PATH, admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/memberships/', include('memberships.urls')),
    path('api/academics/', include('academics.urls')),
    path('api/assessment/', include('assessment.urls')),
    path('api/attendance/', include('attendance.urls')),
    path('api/finance/', include('finance.urls')),
    path('api/communications/', include('communications.urls')),
    path('api/platform/', include('platform_admin.urls')),
    path('api/signup/', include('platform_admin.signup_urls')),
    path('api/schools/', include('platform_admin.lookup_urls')),
    path('api/audit/activity/', ActivityFeedView.as_view(), name='activity-feed'),
    path(
        'api/webhooks/paystack/',
        paystack_webhook,
        name='paystack-webhook',
    ),
]

