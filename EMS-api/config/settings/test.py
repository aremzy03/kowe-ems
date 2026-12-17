"""Pytest settings. SQLite only — the suite never opens the app database.

A file (not ``:memory:``) is required. django-tenants drops the connection
after each schema migrate, and SQLite discards an in-memory database when
that happens. The file lives in the system temp directory.
"""

import os
import tempfile
from pathlib import Path

# Lets tests import config.settings.production, which refuses to load
# without a dedicated JWT signing key.
os.environ.setdefault('JWT_SIGNING_KEY', 'test-only-jwt-signing-key-0123456789abcdef')
# base.py requires these; CI has no .env. The suite runs on SQLite, so the DB
# values are placeholders that are never used.
for _name, _value in (
    ('SECRET_KEY', 'test-only-secret-key'),
    ('DB_NAME', 'unused'),
    ('DB_USER', 'unused'),
    ('DB_PASSWORD', 'unused'),
):
    os.environ.setdefault(_name, _value)

from .base import *  # noqa: F401, F403, E402

DEBUG = False

_TEST_DB = Path(tempfile.gettempdir()) / f'kowe-ems-pytest-{os.getpid()}.sqlite3'

DATABASES = {
    'default': {
        'ENGINE': 'config.db.sqlite_tenant',
        'NAME': str(_TEST_DB),
        'TEST': {'NAME': str(_TEST_DB)},
    }
}

# Public migrate and tenant migrate must not share one django_migrations
# history, and contenttypes must not be created twice. See sqlite_tenant.
TENANT_SYNC_ROUTER = 'config.db.sqlite_tenant.router.SqliteTenantRouter'
DATABASE_ROUTERS = [TENANT_SYNC_ROUTER]

PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]

# Keep queued tasks inside the test process. With the real Redis URL, a
# test that doesn't mock .delay() hands its job (naming the "test" schema)
# to a dev worker, which then fails against the dev database.
CELERY_BROKER_URL = 'memory://'

# Stored documents go to a per-process temp dir, never to R2 or ./media.
STORAGE_BACKEND = 'filesystem'
MEDIA_ROOT = Path(tempfile.gettempdir()) / f'kowe-ems-pytest-media-{os.getpid()}'
CELERY_RESULT_BACKEND = 'cache+memory://'

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
# Link-building tests expect the local frontend origin. Pinned so the suite
# gives the same result with or without a developer .env (CI has none).
TENANT_FRONTEND_ORIGIN_TEMPLATE = 'http://{slug}.localhost:3000'
TENANT_FRONTEND_SCHEME = 'http'
TENANT_FRONTEND_PORT = '3000'
WHATSAPP_BACKEND = 'console'
PAYSTACK_STUB_GATEWAY = False

# Default throttles are exercised by dedicated tests; keep the suite from
# tripping them by volume. Auth-scope throttles keep their production rate,
# pinned so a developer .env can't change what the tests check.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    'DEFAULT_THROTTLE_RATES': {
        **REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'],  # noqa: F405
        'anon': '100000/min',
        'user': '100000/min',
        'payment_init': '100000/min',
        'linking_code': '100000/min',
        'report_card': '100000/min',
        'auth': '60/min',
        'auth_email': '5/hour',
        'auth_user': '5/min',
        'auth_refresh': '300/min',
        'signup_check': '60/min',
        'signup_create': '5/day',
        'school_lookup': '60/min',
        'school_search': '40/min',
    },
}

# Self-serve signup: no Turnstile unless a test sets it; no platform email.
TURNSTILE_SECRET_KEY = ''
PLATFORM_SIGNUP_NOTIFY_EMAIL = []

# PostHog is never called from tests (tests that need it mock the SDK and
# override POSTHOG_ENABLED).
POSTHOG_PROJECT_TOKEN = ''
POSTHOG_ENABLED = False
POSTHOG_MW_CAPTURE_EXCEPTIONS = False
