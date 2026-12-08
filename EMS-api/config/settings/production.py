"""Production settings."""

from .base import *  # noqa: F401, F403

from django.core.exceptions import ImproperlyConfigured

import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration

DEBUG = False

# Never reflect arbitrary Origins in production. Set CORS_ALLOWED_ORIGINS
# and/or CORS_ALLOWED_ORIGIN_REGEXES (frontend school subdomains) in env.
CORS_ALLOW_ALL_ORIGINS = False

# Require HTTPS behind Cloudflare + Traefik.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
# The container healthcheck calls plain HTTP inside the container; a 301 to
# https would fail it. Regexes match the path without its leading slash.
SECURE_REDIRECT_EXEMPT = [r'^api/health/']

# Persistent DB connections (one per gunicorn/Celery process).
# django-tenants sets search_path on every request, so reuse is safe. Never
# put a transaction-mode pooler (PgBouncer transaction mode) in front: it
# would hand a connection to another client with the wrong search_path.
DATABASES['default']['CONN_MAX_AGE'] = env.int('DB_CONN_MAX_AGE', default=60)  # noqa: F405
DATABASES['default']['CONN_HEALTH_CHECKS'] = True  # noqa: F405
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
AUTH_COOKIE_SECURE = env.bool('AUTH_COOKIE_SECURE', default=True)  # noqa: F405

# Static files: gzip/brotli + content-hashed names, served by WhiteNoise
# with far-future cache headers. Requires `manage.py collectstatic`.
STORAGES = {
    **STORAGES,  # noqa: F405
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Stored documents in Cloudflare R2 (S3 API). The bucket is private: files
# are streamed through the API after permission checks, never linked
# directly. 'filesystem' keeps the base FileSystemStorage (image smoke
# tests only; containers have no persistent media volume).
if STORAGE_BACKEND == 'r2':  # noqa: F405
    _r2 = {
        name: env(name, default='')  # noqa: F405
        for name in ('R2_ACCOUNT_ID', 'R2_BUCKET', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY')
    }
    _missing = [name for name, value in _r2.items() if not value]
    if _missing:
        raise ImproperlyConfigured(
            'STORAGE_BACKEND=r2 needs ' + ', '.join(_missing) + '.'
        )
    STORAGES = {
        **STORAGES,
        'default': {
            'BACKEND': 'storages.backends.s3.S3Storage',
            'OPTIONS': {
                'bucket_name': _r2['R2_BUCKET'],
                'endpoint_url': f"https://{_r2['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
                'access_key': _r2['R2_ACCESS_KEY_ID'],
                'secret_key': _r2['R2_SECRET_ACCESS_KEY'],
                'region_name': 'auto',
                'signature_version': 's3v4',
                'default_acl': None,
                'file_overwrite': False,
                'querystring_auth': True,
            },
        },
    }
elif STORAGE_BACKEND != 'filesystem':  # noqa: F405
    raise ImproperlyConfigured(
        f"STORAGE_BACKEND must be 'filesystem' or 'r2', not {STORAGE_BACKEND!r}."  # noqa: F405
    )

# HSTS (audit L-2). Start lower while testing a new domain; subdomain and
# preload flags are opt-in because they affect every host under the domain.
SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=31536000)  # noqa: F405
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(  # noqa: F405
    'SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False,
)
SECURE_HSTS_PRELOAD = env.bool('SECURE_HSTS_PRELOAD', default=False)  # noqa: F405

# TOTP is mandatory for admin, bursar, and platform admin in production
# (audit H-1). Not configurable here on purpose.
REQUIRE_ADMIN_2FA = True
ADMIN_REQUIRE_OTP = True

# Cloudflare -> Traefik -> gunicorn = 2 proxies in production. Traefik must
# trust X-Forwarded-For only from Cloudflare's IP ranges, or the client IP
# is lost and every user shares one throttle bucket. Set NUM_PROXIES=2.
NUM_PROXIES = env.int('NUM_PROXIES', default=1)  # noqa: F405
REST_FRAMEWORK = {**REST_FRAMEWORK, 'NUM_PROXIES': NUM_PROXIES}  # noqa: F405

# Shared counters for throttles and the login lockout (audit H-2).
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': env('CACHE_URL', default=REDIS_URL),  # noqa: F405
        'KEY_PREFIX': 'ems',
    }
}

# JWTs must not be signed with SECRET_KEY in production (audit L-3).
_jwt_key = env('JWT_SIGNING_KEY', default='')  # noqa: F405
if len(_jwt_key) < 32:
    raise ImproperlyConfigured(
        'Set JWT_SIGNING_KEY (at least 32 random characters, different from '
        'SECRET_KEY) for production.'
    )
SIMPLE_JWT = {**SIMPLE_JWT, 'SIGNING_KEY': _jwt_key}  # noqa: F405

# Email: Django's generic SMTP backend. No provider SDK — point EMAIL_HOST
# at whichever transactional service you choose. TLS and SSL are mutually
# exclusive; leave both false only for a local relay on port 25.
# Local settings override EMAIL_BACKEND to the console backend.
EMAIL_BACKEND = env(  # noqa: F405
    'EMAIL_BACKEND',
    default='django.core.mail.backends.smtp.EmailBackend',
)
EMAIL_HOST = env('EMAIL_HOST', default='localhost')  # noqa: F405
EMAIL_PORT = env.int('EMAIL_PORT', default=25)  # noqa: F405
EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')  # noqa: F405
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')  # noqa: F405
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=False)  # noqa: F405
EMAIL_USE_SSL = env.bool('EMAIL_USE_SSL', default=False)  # noqa: F405
EMAIL_TIMEOUT = env.int('EMAIL_TIMEOUT', default=30)  # noqa: F405

# WhatsApp Cloud API (Graph). No BSP SDK. Local overrides this to console.
# Leave the token empty until the Utility templates in
# communications/whatsapp_templates.py are approved in WhatsApp Manager.
WHATSAPP_BACKEND = env('WHATSAPP_BACKEND', default='cloud')  # noqa: F405

# Observability: production only. Skip init when SENTRY_DSN is empty.
# traces_sample_rate is a starting value (10%), not a final SLO.
if SENTRY_DSN:  # noqa: F405 — imported via base
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[
            DjangoIntegration(),
            CeleryIntegration(),
        ],
        traces_sample_rate=0.1,
        send_default_pii=False,
        environment=env('SENTRY_ENVIRONMENT', default='production'),  # noqa: F405
        release=KOWE_RELEASE,  # noqa: F405
    )
