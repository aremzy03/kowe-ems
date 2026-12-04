"""
Per-account login failure counter (audit H-2).

The IP throttle stops one client hammering the API. This stops many
clients guessing one account's password: after ``LOGIN_MAX_FAILURES``
wrong passwords in ``LOGIN_LOCKOUT_SECONDS`` the email is refused until
the window passes, even with the right password.

Counters live in the Django cache. Production must point CACHES at
Redis so every worker shares them.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache


def _key(email: str) -> str:
    digest = hashlib.sha256((email or '').strip().lower().encode('utf-8')).hexdigest()
    return f'ems:login-fail:{digest}'


def _limit() -> int:
    return int(getattr(settings, 'LOGIN_MAX_FAILURES', 10))


def _window() -> int:
    return int(getattr(settings, 'LOGIN_LOCKOUT_SECONDS', 900))


def is_locked_out(email: str) -> bool:
    return int(cache.get(_key(email), 0) or 0) >= _limit()


def record_failure(email: str) -> None:
    key = _key(email)
    if cache.add(key, 1, timeout=_window()):
        return
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=_window())


def clear_failures(email: str) -> None:
    cache.delete(_key(email))
