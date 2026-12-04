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
CELERY_RESULT_BACKEND = 'cache+memory://'

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
WHATSAPP_BACKEND = 'console'
PAYSTACK_STUB_GATEWAY = False

# Default throttles are exercised by dedicated tests; keep the suite from
# tripping them by volume. Auth-scope throttles keep their real rate.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    'DEFAULT_THROTTLE_RATES': {
        **REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'],  # noqa: F405
        'anon': '100000/min',
        'user': '100000/min',
        'payment_init': '100000/min',
        'linking_code': '100000/min',
        'report_card': '100000/min',
    },
}
