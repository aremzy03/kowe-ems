"""
Health endpoints for the container healthcheck, deploy pipeline and uptime
monitoring. Plain Django views: no DRF authentication or throttling, no
tenant (HeaderTenantMiddleware skips ``/api/health/`` without a query), and
exempt from the HTTPS redirect (``SECURE_REDIRECT_EXEMPT``) so an in-container
plain-HTTP check gets a 200, not a 301.

GET /api/health/        the process is up (touches nothing else) and which
                        release it runs (KOWE_RELEASE, the image's git sha)
GET /api/health/ready/  database, cache (Redis in production) and storage

Bodies never include error messages or settings, only per-check ok/error.
"""

import logging
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)

# A fixed key that never exists: the check only proves storage answers.
STORAGE_PROBE_KEY = 'health/ready-probe'


@never_cache
@require_safe
def health(request):
    return JsonResponse({'status': 'ok', 'release': settings.KOWE_RELEASE})


def _check_database():
    connection.set_schema_to_public()
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
        cursor.fetchone()


def _check_cache():
    key = f'health:{uuid.uuid4().hex}'
    cache.set(key, '1', timeout=10)
    try:
        if cache.get(key) != '1':
            raise RuntimeError('cache did not return the value it stored')
    finally:
        cache.delete(key)


def _check_storage():
    default_storage.exists(STORAGE_PROBE_KEY)


CHECKS = (
    ('database', _check_database),
    ('cache', _check_cache),
    ('storage', _check_storage),
)


@never_cache
@require_safe
def ready(request):
    results = {}
    for name, check in CHECKS:
        try:
            check()
        except Exception:
            logger.exception('Readiness check failed: %s', name)
            results[name] = 'error'
        else:
            results[name] = 'ok'
    healthy = all(value == 'ok' for value in results.values())
    return JsonResponse(
        {'status': 'ok' if healthy else 'error', 'checks': results},
        status=200 if healthy else 503,
    )
