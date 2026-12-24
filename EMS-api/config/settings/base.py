"""
Shared Django settings for the EMS API.

All secrets and environment-specific values come from environment variables
(via django-environ). Local overrides live in ``local.py``; production
overrides live in ``production.py``.
"""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import environ
from celery.schedules import crontab
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
)

# Read .env from project root when present (local development).
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')
ALLOWED_HOSTS = env('ALLOWED_HOSTS')

# django-tenants: schema-per-tenant. ``django_tenants`` must be first in SHARED_APPS.
SHARED_APPS = [
    'django_tenants',
    'platform_admin',
    'accounts',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party (full config in later prompts)
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    # TOTP devices bind to shared User (public schema), not per-tenant.
    'django_otp',
    'django_otp.plugins.otp_totp',
    'corsheaders',
]

# Per-school schema apps. contenttypes stays here (django-tenants standard:
# it is in both SHARED_APPS and TENANT_APPS) and is de-duplicated in INSTALLED_APPS.
TENANT_APPS = [
    'django.contrib.contenttypes',
    'memberships',
    'academics',
    'assessment',
    'attendance',
    'finance',
    'communications',
    # Stored PDFs (report cards, receipts, transcripts) in object storage.
    'documents',
]

INSTALLED_APPS = SHARED_APPS + [app for app in TENANT_APPS if app not in SHARED_APPS]

# SecurityMiddleware sets HTTPS redirect / HSTS / nosniff on every response
# and touches no database. WhiteNoise then answers /static/ requests before
# tenant resolution (static files have no school and no tenant header).
# HeaderTenantMiddleware runs before anything that queries the DB.
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'platform_admin.middleware.HeaderTenantMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    # After tenant resolution, so events and exceptions carry the school.
    # Off (no capture) when POSTHOG_PROJECT_TOKEN is empty.
    'posthog.integrations.django.PosthogContextMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Marks request.user.is_verified() for the OTP-protected Django admin.
    'django_otp.middleware.OTPMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

TENANT_MODEL = 'platform_admin.Tenant'
TENANT_DOMAIN_MODEL = 'platform_admin.Domain'

# Single-host API: school, platform, and webhook routes share ROOT_URLCONF.
# Schema is selected by HeaderTenantMiddleware (JWT claim / X-Tenant-Slug),
# not by Host. PUBLIC_SCHEMA_URLCONF stays aligned so django-tenants internals
# that still consult it do not 404 platform paths.
PUBLIC_SCHEMA_URLCONF = 'config.urls'
SHOW_PUBLIC_IF_NO_TENANT_FOUND = True

DATABASE_ROUTERS = ['django_tenants.routers.TenantSyncRouter']

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django_tenants.postgresql_backend',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST': env('DB_HOST', default='localhost'),
        'PORT': env('DB_PORT', default='5432'),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Lagos'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Default storages; production.py switches static files to WhiteNoise's
# compressed, hashed storage (needs collectstatic, which start.sh runs).
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Where stored documents (report cards, receipts, transcripts, branding)
# live: 'filesystem' (MEDIA_ROOT; local dev and tests) or 'r2' (Cloudflare
# R2, configured in production.py). All reads and writes go through
# documents.storage, never default_storage directly.
STORAGE_BACKEND = env('STORAGE_BACKEND', default='filesystem')

# UUID PKs will be used on custom models; Django contrib still uses BigAutoField.
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Shared identity model (public schema). Roles live on SchoolMembership later.
AUTH_USER_MODEL = 'accounts.User'

# --- Auth / JWT ---
# Access tokens: 15 minutes, returned in JSON, held in frontend memory.
# Refresh tokens: 7 days, httpOnly cookie named ``refresh_token`` (not in JSON).
# Cookie path is /api/auth/ so it is only sent to login/refresh/logout.
#
# AUTH_COOKIE_SECURE: production MUST be True (HTTPS). Local HTTP cannot use
# Secure cookies, so local.py sets this False (override with AUTH_COOKIE_SECURE).
AUTH_REFRESH_COOKIE_NAME = 'refresh_token'
AUTH_REFRESH_COOKIE_PATH = '/api/auth/'
# Strict is correct when the SPA and API are same-site subdomains of one
# parent (schoola.yourapp.com → api.yourapp.com). Cross-site local setups
# (testacademy.localhost → localhost) will not send this cookie; override.
AUTH_REFRESH_COOKIE_SAMESITE = env('AUTH_REFRESH_COOKIE_SAMESITE', default='Strict')
AUTH_COOKIE_SECURE = env.bool('AUTH_COOKIE_SECURE', default=True)
# Host-only when empty (preferred: cookie lives on the API host). Set to
# ``.yourapp.com`` only if you must share the refresh cookie across hosts.
AUTH_COOKIE_DOMAIN = env('AUTH_COOKIE_DOMAIN', default='') or None
# Readable CSRF cookie must be on the parent domain so the SPA on a school
# subdomain can send ``X-CSRFToken`` to the API host. Empty = host-only.
CSRF_COOKIE_DOMAIN = env('CSRF_COOKIE_DOMAIN', default='') or None

# --- CORS ---
# Origins come from CORS_ALLOWED_ORIGINS (comma-separated, no trailing slash).
# Production must keep CORS_ALLOW_ALL_ORIGINS=False and set an explicit list.
# local.py may set CORS_ALLOW_ALL_ORIGINS=True for convenience (credentials
# stay on; django-cors-headers then echoes the request Origin, not "*").
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = env.list('CORS_ALLOWED_ORIGINS', default=[])
# Wildcard frontend subdomains, e.g. ^https://[\\w-]+\\.yourapp\\.com$
CORS_ALLOWED_ORIGIN_REGEXES = env.list('CORS_ALLOWED_ORIGIN_REGEXES', default=[])
# Browser preflight must allow the tenant header.
# posthog-js adds the three x-posthog-* headers to API calls (tracing headers),
# so API errors link to the user and their session replay.
CORS_ALLOW_HEADERS = (
    *default_headers,
    'x-tenant-slug',
    # kowe.app/start polls signup status with it (self-serve signup).
    'x-signup-token',
    'x-posthog-distinct-id',
    'x-posthog-session-id',
    'x-posthog-window-id',
)

# Cross-origin POSTs to cookie endpoints (refresh/logout) need a trusted
# frontend origin. Django 5 accepts ``https://*.yourapp.com`` wildcards.
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])

# Per-IP limit shared by login, 2FA verify, signup, invite accept and password
# reset. A school's staff share one IP and a 2FA sign-in takes two requests, so
# this only stops floods; guessing is limited per account (accounts.throttles).
AUTH_THROTTLE_RATE = env('AUTH_THROTTLE_RATE', default='60/min')
# Reset and signup emails to one address, per endpoint, from any IP.
AUTH_EMAIL_THROTTLE_RATE = env('AUTH_EMAIL_THROTTLE_RATE', default='5/hour')
# Password and authenticator checks by one signed-in user.
AUTH_USER_THROTTLE_RATE = env('AUTH_USER_THROTTLE_RATE', default='5/min')
# Token refresh has its own bucket so page loads cannot use up the login one.
AUTH_REFRESH_THROTTLE_RATE = env('AUTH_REFRESH_THROTTLE_RATE', default='300/min')

# Number of trusted reverse proxies in front of gunicorn (Traefik, plus
# Cloudflare if used). DRF throttles read the client IP from that position
# in X-Forwarded-For. Unset = use REMOTE_ADDR only, so a client cannot
# pick its own throttle bucket by sending a fake header (audit H-2).
NUM_PROXIES = env.int('NUM_PROXIES', default=None)

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        # Rejects pre-2FA tokens except on views that opt in (audit H-4).
        'accounts.authentication.EMSJWTAuthentication',
    ),
    # SessionAuthentication is omitted on purpose: it would CSRF-check
    # session-authenticated requests. Bearer JWT APIs stay CSRF-exempt.
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_CLASSES': (
        'accounts.throttles.ClientIPAnonRateThrottle',
        'accounts.throttles.ClientIPUserRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'auth': AUTH_THROTTLE_RATE,
        'auth_email': AUTH_EMAIL_THROTTLE_RATE,
        'auth_user': AUTH_USER_THROTTLE_RATE,
        'auth_refresh': AUTH_REFRESH_THROTTLE_RATE,
        'anon': env('ANON_THROTTLE_RATE', default='120/min'),
        'user': env('USER_THROTTLE_RATE', default='600/min'),
        'payment_init': env('PAYMENT_INIT_THROTTLE_RATE', default='10/min'),
        'linking_code': env('LINKING_CODE_THROTTLE_RATE', default='10/hour'),
        'report_card': env('REPORT_CARD_THROTTLE_RATE', default='30/min'),
        'report_card_regenerate': env('REPORT_CARD_REGENERATE_THROTTLE_RATE', default='5/hour'),
        'receipt': env('RECEIPT_THROTTLE_RATE', default='60/min'),
        'gateway_check': env('GATEWAY_CHECK_THROTTLE_RATE', default='20/min'),
        'bank_resolve': env('BANK_RESOLVE_THROTTLE_RATE', default='30/hour'),
        'transcript_verify': env('TRANSCRIPT_VERIFY_THROTTLE_RATE', default='30/min'),
        # Self-serve signup (EMS-Self-Serve-Signup-Playbook.md, D10), per IP.
        'signup_check': env('SIGNUP_CHECK_THROTTLE_RATE', default='60/min'),
        'signup_create': env('SIGNUP_CREATE_THROTTLE_RATE', default='5/day'),
        'school_lookup': env('SCHOOL_LOOKUP_THROTTLE_RATE', default='60/min'),
        # Finding a school by name, as you type (EMS-School-Name-Search-Playbook.md, D3).
        'school_search': env('SCHOOL_SEARCH_THROTTLE_RATE', default='40/min'),
    },
    'NUM_PROXIES': NUM_PROXIES,
    # Reports handled 5xx to PostHog (DRF turns exceptions into responses
    # before middleware sees them). Same as DRF's default otherwise.
    'EXCEPTION_HANDLER': 'posthog.integrations.drf.exception_handler',
    # Every list is capped (audit M-10). Responses are
    # {count, next, previous, results}; ``?page=`` / ``?page_size=``.
    'DEFAULT_PAGINATION_CLASS': 'config.pagination.StandardPagination',
}

API_PAGE_SIZE = env.int('API_PAGE_SIZE', default=200)
API_MAX_PAGE_SIZE = env.int('API_MAX_PAGE_SIZE', default=1000)

# Per-account login lockout (audit H-2). See accounts.lockout.
LOGIN_MAX_FAILURES = env.int('LOGIN_MAX_FAILURES', default=10)
LOGIN_LOCKOUT_SECONDS = env.int('LOGIN_LOCKOUT_SECONDS', default=900)

# Throttle counters and the login lockout live in the cache. Local and test
# use per-process memory; production overrides this with Redis so every
# gunicorn worker shares one counter.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'ems-default',
    }
}

SIMPLE_JWT = {
    # Separate from SECRET_KEY so either can be rotated on its own (audit L-3).
    'SIGNING_KEY': env('JWT_SIGNING_KEY', default='') or SECRET_KEY,
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
    'TOKEN_OBTAIN_SERIALIZER': 'accounts.serializers.EMSTokenObtainPairSerializer',
    'TOKEN_REFRESH_SERIALIZER': 'accounts.serializers.CookieTokenRefreshSerializer',
}

# --- Celery / Redis ---
# Phase 0 set the broker URL. The app lives in config/celery.py and the
# compose `worker` service runs `celery -A config worker`. Tasks stay off
# the request cycle: do not set CELERY_TASK_ALWAYS_EAGER.
REDIS_URL = env('REDIS_URL', default='redis://localhost:6379/0')
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True
CELERY_TASK_TRACK_STARTED = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Two queues: PDF rendering (documents.*) goes to 'pdf' so a report-card
# release never delays WhatsApp/email on 'default'. Renaming the default
# queue away from 'celery' means every worker command must pass -Q
# (scripts/start.sh, docker-compose.yml) or it ignores 'pdf'.
CELERY_TASK_DEFAULT_QUEUE = 'default'
CELERY_TASK_ROUTES = {'documents.*': {'queue': 'pdf'}}

# Periodic jobs. Run beat with the worker (``CELERY_BEAT=true`` in
# scripts/start.sh, ``--beat`` in docker-compose); one beat per deployment.
CELERY_BEAT_SCHEDULE = {
    # Item 10i: credit online payments whose webhook never arrived.
    'recheck-pending-online-payments': {
        'task': 'finance.recheck_pending_online_payments',
        'schedule': 60 * 60,
    },
    # Self-serve signup: drop unfinished signups older than a day.
    'purge-stale-signups': {
        'task': 'platform_admin.purge_stale_signups',
        'schedule': 60 * 60,
    },
    # Deletes what is past its period in the privacy policy, at 02:30 Lagos
    # time (platform_admin/retention.py).
    'run-retention': {
        'task': 'platform_admin.run_retention',
        'schedule': crontab(hour=2, minute=30),
    },
}

PAYSTACK_SECRET_KEY = env('PAYSTACK_SECRET_KEY', default='')
# Platform-wide commission on online fee payments (percent of each
# transaction retained by the platform account via Paystack subaccount
# percentage_charge). Deliberately NOT settable by school admins.
# Zero until the business model is decided (2026-12-24). It is fixed on each
# school's Paystack subaccount when it is created, so a change here does not
# reach schools already connected. Say so in the Terms before raising it.
PLATFORM_COMMISSION_PCT = Decimal(env('PLATFORM_COMMISSION_PCT', default='0.00'))
# Short git sha baked into the image (Dockerfile ARG GIT_SHA). /api/health/
# reports it so the deploy pipeline can tell the new container is serving.
KOWE_RELEASE = env('KOWE_RELEASE', default='dev')

# --- PostHog: analytics and error tracking (config/analytics.py) ---
# Off when the project token is empty: local dev, tests and CI send nothing.
POSTHOG_PROJECT_TOKEN = env('POSTHOG_PROJECT_TOKEN', default='')
POSTHOG_HOST = env('POSTHOG_HOST', default='https://eu.i.posthog.com')
# Sent on every event as `environment`; dashboards filter on production.
KOWE_ENVIRONMENT = env('KOWE_ENVIRONMENT', default='development')
POSTHOG_ENABLED = bool(POSTHOG_PROJECT_TOKEN.strip())

from config.analytics import (  # noqa: E402 — needs nothing from settings at import
    middleware_extra_properties,
    middleware_properties_map,
    middleware_request_filter,
)

POSTHOG_MW_CAPTURE_EXCEPTIONS = POSTHOG_ENABLED
# The browser's X-PostHog-Distinct-Id / X-PostHog-Session-Id headers are
# analytics context only. Any client can set them: never use them for auth.
POSTHOG_MW_CAPTURE_TRACING_HEADERS = True
POSTHOG_MW_REQUEST_FILTER = middleware_request_filter
POSTHOG_MW_EXTRA_PROPERTIES = middleware_extra_properties
POSTHOG_MW_PROPERTIES_MAP = middleware_properties_map

# --- Email / staff invites ---
# Local (config.settings.local) forces the console backend so messages
# print to stdout. Production keeps Django's generic SMTP backend — host,
# port, and credentials are set in config.settings.production from the
# environment. No provider SDK.
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', default='noreply@ems.local')
EMAIL_BACKEND = env(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.smtp.EmailBackend',
)
STAFF_INVITE_EXPIRY_DAYS = env.int('STAFF_INVITE_EXPIRY_DAYS', default=7)
# Frontend path on the school subdomain; email link is {frontend-origin}{path}?token=...
STAFF_INVITE_ACCEPT_PATH = env('STAFF_INVITE_ACCEPT_PATH', default='/accept-invite')
# Parent self-signup is confirmed by an emailed link (audit C-1).
PARENT_SIGNUP_CONFIRM_PATH = env(
    'PARENT_SIGNUP_CONFIRM_PATH', default='/parents/signup/confirm',
)
PARENT_SIGNUP_TOKEN_MAX_AGE = env.int(
    'PARENT_SIGNUP_TOKEN_MAX_AGE', default=60 * 60 * 24,
)
PASSWORD_RESET_CONFIRM_PATH = env(
    'PASSWORD_RESET_CONFIRM_PATH', default='/reset-password',
)
# Origin of the platform operator app (password reset links on the public
# schema). School links use TENANT_FRONTEND_ORIGIN_TEMPLATE.
PLATFORM_FRONTEND_ORIGIN = env('PLATFORM_FRONTEND_ORIGIN', default='')
# Unused student linking codes stop working after this many days (audit M-8).
LINKING_CODE_EXPIRY_DAYS = env.int('LINKING_CODE_EXPIRY_DAYS', default=30)
# Invite / signup links point at the SPA, not the API host.
# Template may use {slug} (first Domain label) and {domain} (full Domain.domain).
TENANT_FRONTEND_ORIGIN_TEMPLATE = env('TENANT_FRONTEND_ORIGIN_TEMPLATE', default='')
TENANT_FRONTEND_SCHEME = env('TENANT_FRONTEND_SCHEME', default='https')
TENANT_FRONTEND_PORT = env('TENANT_FRONTEND_PORT', default='')
# Parent domain for new schools: provisioning ``greenfield`` creates the
# Domain ``greenfield.<TENANT_ROOT_DOMAIN>``.
TENANT_ROOT_DOMAIN = env('TENANT_ROOT_DOMAIN', default='localhost')

# --- WhatsApp (Meta Cloud API / Graph). No BSP SDK. ---
# Local forces the console backend (prints the template). Production posts
# to Graph when WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID are set.
# Templates are submitted by hand; see communications/whatsapp_templates.py.
# Pair limit is 1 message per recipient per 6 seconds (error 131056). The
# queue spaces a bulk enqueue by WHATSAPP_PAIR_INTERVAL_SECONDS.
WHATSAPP_BACKEND = env('WHATSAPP_BACKEND', default='cloud')

# Fee reminders: the same guardian is not reminded about the same invoice
# on the same channel more than once in this many days.
FEE_REMINDER_COOLDOWN_DAYS = env.int('FEE_REMINDER_COOLDOWN_DAYS', default=7)
WHATSAPP_ACCESS_TOKEN = env('WHATSAPP_ACCESS_TOKEN', default='')
WHATSAPP_PHONE_NUMBER_ID = env('WHATSAPP_PHONE_NUMBER_ID', default='')
WHATSAPP_BUSINESS_ACCOUNT_ID = env('WHATSAPP_BUSINESS_ACCOUNT_ID', default='')
WHATSAPP_API_VERSION = env('WHATSAPP_API_VERSION', default='v21.0')
WHATSAPP_API_BASE_URL = env(
    'WHATSAPP_API_BASE_URL', default='https://graph.facebook.com',
)
WHATSAPP_TIMEOUT = env.int('WHATSAPP_TIMEOUT', default=30)
WHATSAPP_PAIR_INTERVAL_SECONDS = env.int(
    'WHATSAPP_PAIR_INTERVAL_SECONDS', default=6,
)

# --- Two-factor auth (TOTP via django-otp) ---
# Short-lived JWT after password for admin/bursar until TOTP succeeds.
# Claim ``ems_purpose=pre_2fa``; full access/refresh tokens are not issued yet.
# Covers school admin, bursar, and platform admin. Off by default for local
# development only; config.settings.production forces it on (audit H-1).
REQUIRE_ADMIN_2FA = env.bool('REQUIRE_ADMIN_2FA', default=False)
PRE_2FA_TOKEN_LIFETIME = timedelta(minutes=env.int('PRE_2FA_TOKEN_MINUTES', default=10))
TOTP_DEVICE_NAME = 'default'
# Issuer shown in authenticator apps (otpauth label).
OTP_TOTP_ISSUER = env('OTP_TOTP_ISSUER', default='EMS')

# --- Django admin (audit M-11) ---
# Path is configurable so production can move it off the obvious /admin/.
# ADMIN_REQUIRE_OTP wraps the admin site in django_otp's OTPAdminSite, so a
# superuser needs a confirmed TOTP device as well as a password.
DJANGO_ADMIN_PATH = env('DJANGO_ADMIN_PATH', default='admin/').strip('/') + '/'
ADMIN_REQUIRE_OTP = env.bool('ADMIN_REQUIRE_OTP', default=False)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'plain': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'plain'},
        # logger.exception(...) records to PostHog error tracking. A no-op
        # while PostHog is off.
        'posthog': {'class': 'config.analytics.PostHogErrorHandler', 'level': 'ERROR'},
    },
    'root': {'handlers': ['console', 'posthog'], 'level': env('LOG_LEVEL', default='INFO')},
    'loggers': {
        'django.security': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
    },
}


# --- Self-serve school signup (EMS-Self-Serve-Signup-Playbook.md) ---------
# Cloudflare Turnstile secret for kowe.app/start. Empty skips the check
# (local, CI); set it in production.
TURNSTILE_SECRET_KEY = env('TURNSTILE_SECRET_KEY', default='')
SIGNUP_CODE_TTL_MINUTES = env.int('SIGNUP_CODE_TTL_MINUTES', default=15)
SIGNUP_CODE_MAX_ATTEMPTS = env.int('SIGNUP_CODE_MAX_ATTEMPTS', default=5)
SIGNUP_RESEND_COOLDOWN_SECONDS = env.int('SIGNUP_RESEND_COOLDOWN_SECONDS', default=60)
SIGNUP_TOKEN_MAX_AGE_SECONDS = env.int('SIGNUP_TOKEN_MAX_AGE_SECONDS', default=60 * 60)
# Self-serve schools one owner may create; beyond it they contact us.
SIGNUP_MAX_SCHOOLS_PER_OWNER = env.int('SIGNUP_MAX_SCHOOLS_PER_OWNER', default=3)
# Who hears about each new self-serve school (comma-separated; empty = nobody).
PLATFORM_SIGNUP_NOTIFY_EMAIL = env.list('PLATFORM_SIGNUP_NOTIFY_EMAIL', default=[])
