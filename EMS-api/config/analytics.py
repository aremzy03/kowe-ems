"""
PostHog for the API: product events and error tracking.

This is the only module that talks to the PostHog SDK. Everything else calls
``capture``, ``capture_on_commit``, ``capture_exception`` or
``group_identify_school`` from here. See EMS-api/EMS-PostHog-Playbook.md.

Rules (playbook D3-D8):

- Off unless ``POSTHOG_PROJECT_TOKEN`` is set. Local dev, tests and CI send
  nothing.
- Analytics must never break a request or a task: every call is wrapped,
  and a failure is logged at warning and swallowed.
- Every event fired inside a school carries the ``school`` group, keyed by
  the tenant slug.
- distinct_id is ``User.id``, never an email, and only for someone who
  accepted analytics (``User.analytics_consent``). Anyone else's events
  belong to the school (``person_id``), and their errors carry no id
  (``apply_consent``). With no actor, the request's
  PostHog context id is used (sent by the browser in the tracing headers);
  failing that, ``school:<slug>`` without a person profile.
- Never put child data in properties (names, admission numbers, scores,
  codes, tokens).

Settings imports the middleware callbacks below, so this module must not
import models at import time.
"""

from __future__ import annotations

import inspect
import logging
from typing import Any, Mapping

import posthog
from posthog import contexts as posthog_contexts
from django.conf import settings
from django.db import connection, transaction

logger = logging.getLogger(__name__)

SCHOOL_GROUP = 'school'

# Request paths PostHog's middleware skips entirely (no context, no
# exception capture). Liveness must not depend on analytics.
_SKIPPED_PATH_PREFIXES = ('/api/health/',)

# Request properties the middleware adds that Kowe must not send (D5).
_DROPPED_REQUEST_PROPERTIES = ('email', '$ip')

# schema_name -> slug. A slug only changes if a school's primary domain is
# renamed, which needs a restart to show up here. Saves a Domain query on
# every request.
_slug_cache: dict[str, str] = {}

_initialised = False

_UNSET = object()

#: Pass as ``distinct_id`` for an event that belongs to the school, not a
#: person (webhook, Celery batch): ``school:<slug>`` without a person
#: profile, even inside a request that carries a browser distinct id.
SCHOOL = object()


def is_enabled() -> bool:
    return bool(getattr(settings, 'POSTHOG_ENABLED', False))


def init_posthog() -> None:
    """
    Configure the global PostHog client once per process.

    Called from ``PlatformAdminConfig.ready()``. The SDK rebuilds its sender
    thread after a fork, so gunicorn and Celery prefork children can share
    this setup.
    """
    global _initialised
    if _initialised:
        return
    _initialised = True

    if not is_enabled():
        posthog.disabled = True
        return

    posthog.api_key = settings.POSTHOG_PROJECT_TOKEN
    posthog.host = settings.POSTHOG_HOST
    posthog.disabled = False
    # Unhandled exceptions outside a request (management commands, threads).
    posthog.enable_exception_autocapture = True
    # Local variables can hold student data; never send them (D8).
    posthog.capture_exception_code_variables = False
    posthog.project_root = str(settings.BASE_DIR)
    posthog.super_properties = {
        'environment': settings.KOWE_ENVIRONMENT,
        'release': settings.KOWE_RELEASE,
    }
    instrument_celery()


# --- Consent ----------------------------------------------------------------


def has_consent(user) -> bool:
    """True only for someone who accepted. Not asked yet counts as no."""
    return getattr(user, 'analytics_consent', None) is True


def person_id(user) -> Any:
    """``distinct_id`` for something ``user`` did: their id, or ``SCHOOL``."""
    return user.pk if has_consent(user) else SCHOOL


def apply_consent(user) -> None:
    """
    Clear the browser's ids from this request unless ``user`` accepted.

    The ids come from tracing headers. A browser that hasn't heard about a
    withdrawal made on another device still sends them, so the account decides.
    Empty strings, because the SDK has no way to unset an id and reads an empty
    one as none; that also stops Celery tasks from inheriting it.
    """
    if not is_enabled() or has_consent(user):
        return
    try:
        posthog_contexts.identify_context('')
        posthog_contexts.set_context_session('')
    except Exception:
        logger.warning('analytics: could not clear the request ids', exc_info=True)


# --- School group -----------------------------------------------------------


def _current_school_slug() -> str | None:
    """Slug of the tenant on the current connection; None on the public schema."""
    from django_tenants.utils import get_public_schema_name

    tenant = getattr(connection, 'tenant', None)
    schema = getattr(tenant, 'schema_name', None) or connection.schema_name
    if not schema or schema == get_public_schema_name() or tenant is None:
        return None

    slug = _slug_cache.get(schema)
    if slug is None:
        from platform_admin.tenancy import tenant_slug_for

        slug = tenant_slug_for(tenant)
        _slug_cache[schema] = slug
    return slug


def school_group() -> dict[str, str] | None:
    """``{'school': <slug>}`` inside a school, None on the public schema."""
    try:
        slug = _current_school_slug()
    except Exception:
        logger.warning('analytics: could not resolve the school slug', exc_info=True)
        return None
    return {SCHOOL_GROUP: slug} if slug else None


# --- Capture ------------------------------------------------------------------


def _send(
    event: str,
    distinct_id: Any,
    properties: Mapping[str, Any] | None,
    groups: Mapping[str, str] | None,
) -> None:
    options = None
    if distinct_id is SCHOOL:
        distinct_id = None
    elif distinct_id is None:
        distinct_id = posthog_contexts.get_context_distinct_id()
    if not distinct_id:
        # No person behind this event (webhook, scheduled job).
        slug = (groups or {}).get(SCHOOL_GROUP)
        distinct_id = f'school:{slug}' if slug else 'kowe-api'
        options = {'process_person_profile': False}

    kwargs: dict[str, Any] = {
        'distinct_id': str(distinct_id),
        'properties': dict(properties or {}),
    }
    if groups:
        kwargs['groups'] = dict(groups)
    if options:
        kwargs['options'] = options
    posthog.capture(event, **kwargs)


def capture(
    event: str,
    *,
    distinct_id: Any = None,
    properties: Mapping[str, Any] | None = None,
    groups: Any = _UNSET,
) -> None:
    """
    Send one product event. No-op when PostHog is off; never raises.

    ``distinct_id``: a user id, ``SCHOOL`` for a school-owned event, or
    None for the request's PostHog context id. ``groups`` defaults to the
    current school. Pass ``None`` to send none.
    """
    if not is_enabled():
        return
    try:
        resolved = school_group() if groups is _UNSET else groups
        if distinct_id is not None and distinct_id is not SCHOOL:
            distinct_id = str(distinct_id)
        _send(event, distinct_id, properties, resolved)
    except Exception:
        logger.warning('analytics: capture(%s) failed', event, exc_info=True)


def capture_on_commit(
    event: str,
    *,
    distinct_id: Any = None,
    properties: Mapping[str, Any] | None = None,
    groups: Any = _UNSET,
) -> None:
    """
    ``capture`` after the current transaction commits; nothing on rollback.

    The school group is resolved now, while the request's schema is active.
    """
    if not is_enabled():
        return
    try:
        resolved = school_group() if groups is _UNSET else groups
    except Exception:
        logger.warning('analytics: capture_on_commit(%s) failed', event, exc_info=True)
        return
    props = dict(properties or {})
    transaction.on_commit(
        lambda: capture(event, distinct_id=distinct_id, properties=props, groups=resolved),
        robust=True,
    )


def actor_role(actor, request=None) -> str | None:
    """
    The actor's role at the current school, or None.

    Uses ``request.membership`` when the permission classes resolved it,
    else one query. None on the public schema or without a membership.
    """
    if actor is None or not getattr(actor, 'pk', None):
        return None
    membership = getattr(request, 'membership', None) if request is not None else None
    if membership is not None and membership.user_id == actor.pk:
        return membership.role
    try:
        if _current_school_slug() is None:
            return None
        from memberships.models import SchoolMembership

        return (
            SchoolMembership.objects.filter(user_id=actor.pk, is_active=True)
            .values_list('role', flat=True)
            .first()
        )
    except Exception:
        logger.warning('analytics: could not resolve the actor role', exc_info=True)
        return None


def capture_actor_on_commit(
    event: str,
    *,
    actor,
    properties: Mapping[str, Any] | None = None,
    request=None,
    role: str | None = None,
    groups: Any = _UNSET,
) -> None:
    """
    ``capture_on_commit`` for an event a person did: distinct_id is the
    actor's id and ``role`` is their role at this school (D5, D6). With no
    actor, or one who hasn't accepted analytics, the event belongs to the
    school (no person profile).
    """
    if not is_enabled():
        return
    props = dict(properties or {})
    if actor is not None:
        resolved_role = role or actor_role(actor, request)
        if resolved_role:
            props['role'] = resolved_role
    capture_on_commit(
        event,
        distinct_id=person_id(actor),
        properties=props,
        groups=groups,
    )


def capture_exception(exc: BaseException | None = None, **properties: Any) -> None:
    """Report a handled exception with extra properties. Never raises."""
    if not is_enabled():
        return
    try:
        kwargs: dict[str, Any] = {'properties': properties}
        group = school_group()
        if group:
            kwargs['groups'] = group
        posthog.capture_exception(exc, **kwargs)
    except Exception:
        logger.warning('analytics: capture_exception failed', exc_info=True)


def group_identify_school(tenant) -> None:
    """Set the school group's name, created date and schema. Never raises."""
    if not is_enabled():
        return
    try:
        from platform_admin.tenancy import tenant_slug_for

        slug = tenant_slug_for(tenant)
        _slug_cache[tenant.schema_name] = slug
        properties = {'name': tenant.school_name or slug, 'schema': tenant.schema_name}
        if tenant.created_at is not None:
            properties['created_at'] = tenant.created_at.isoformat()
        posthog.group_identify(SCHOOL_GROUP, slug, properties)
    except Exception:
        logger.warning('analytics: group_identify_school failed', exc_info=True)


# --- Celery ---------------------------------------------------------------------

_celery_integration = None


def instrument_celery() -> None:
    """
    Report Celery task failures to PostHog (D9).

    PostHog's Celery integration captures the exception on final failure only
    (a retry is not a failure) and carries the browser's distinct id from the
    request that queued the task. Lifecycle events (started, success, ...) are
    off: they would cost an event per task for nothing we chart. Our own
    task_prerun handler, connected after the integration's so it runs inside
    the task's fresh context, adds the school group and ``schema_name``.

    Instrumented in every process, not just workers: publishing a task from a
    web request is what forwards the request's distinct id.
    """
    global _celery_integration
    if _celery_integration is not None:
        return
    from celery import signals
    from posthog.integrations.celery import PosthogCeleryIntegration

    integration = PosthogCeleryIntegration(capture_task_lifecycle_events=False)
    integration.instrument()
    signals.task_prerun.connect(
        _tag_task_with_school, weak=False, dispatch_uid='kowe.analytics.task_school'
    )
    _celery_integration = integration


def uninstrument_celery() -> None:
    """Undo ``instrument_celery`` (tests)."""
    global _celery_integration
    from celery import signals

    signals.task_prerun.disconnect(dispatch_uid='kowe.analytics.task_school')
    if _celery_integration is not None:
        _celery_integration.uninstrument()
    _celery_integration = None


def _task_schema_name(task, args, kwargs) -> str | None:
    """The ``schema_name`` argument Kowe tasks take, by keyword or position."""
    if kwargs and kwargs.get('schema_name'):
        return kwargs['schema_name']
    try:
        bound = inspect.signature(task.run).bind_partial(*(args or ()), **(kwargs or {}))
    except (TypeError, ValueError):
        return None
    value = bound.arguments.get('schema_name')
    return value if isinstance(value, str) and value else None


def school_group_for_schema(schema_name: str) -> dict[str, str] | None:
    """``{'school': <slug>}`` for a tenant schema, without switching to it."""
    from django_tenants.utils import get_public_schema_name, schema_context

    if not schema_name or schema_name == get_public_schema_name():
        return None
    slug = _slug_cache.get(schema_name)
    if slug is None:
        from platform_admin.models import Tenant
        from platform_admin.tenancy import tenant_slug_for

        with schema_context(get_public_schema_name()):
            tenant = Tenant.objects.filter(schema_name=schema_name).first()
            if tenant is None:
                return None
            slug = tenant_slug_for(tenant)
        _slug_cache[schema_name] = slug
    return {SCHOOL_GROUP: slug}


def _tag_task_with_school(sender=None, task_id=None, task=None, args=None, kwargs=None, **_):
    try:
        schema_name = _task_schema_name(task or sender, args, kwargs)
        if not schema_name:
            return
        posthog_contexts.tag('schema_name', schema_name)
        group = school_group_for_schema(schema_name)
        if group:
            posthog_contexts.tag('$groups', group)
    except Exception:
        logger.warning('analytics: could not tag task %s with its school', task_id, exc_info=True)


# --- Logged exceptions ----------------------------------------------------------


class PostHogErrorHandler(logging.Handler):
    """
    Sends ``logger.exception(...)`` records to PostHog error tracking.

    Sentry's logging integration did this. Only records that carry an
    exception are sent. The unformatted message template goes with it, not
    the formatted message, because log arguments can hold emails or phone
    numbers. Loggers whose errors are already captured elsewhere are
    skipped, so nothing is reported twice.
    """

    SKIPPED_LOGGERS = (
        'posthog',
        __name__,  # our own warnings
        'django.request',  # 500s: the middleware captures them
        'django.server',
        'celery.app.trace',  # task failures: the Celery integration captures them
    )

    def __init__(self, level=logging.ERROR):
        super().__init__(level)

    def emit(self, record: logging.LogRecord) -> None:
        exc = record.exc_info[1] if record.exc_info else None
        if exc is None or not is_enabled():
            return
        name = record.name
        if any(name == skip or name.startswith(skip + '.') for skip in self.SKIPPED_LOGGERS):
            return
        try:
            capture_exception(exc, logger=name, log_message=str(record.msg))
        except Exception:
            self.handleError(record)


# --- PostHogContextMiddleware callbacks (wired in settings) -------------------


def middleware_request_filter(request) -> bool:
    """False skips PostHog for this request (health checks)."""
    return not request.path.startswith(_SKIPPED_PATH_PREFIXES)


def middleware_extra_properties(request) -> dict[str, Any]:
    """
    Tag every event in the request (exceptions included) with its school.

    The context has no groups API, so the group goes in as ``$groups``; the
    SDK merges it with any groups a capture call passes.
    """
    group = school_group()
    return {'$groups': group} if group else {}


def middleware_properties_map(properties: dict[str, Any]) -> dict[str, Any]:
    """Drop request properties Kowe never sends (email, IP address)."""
    for key in _DROPPED_REQUEST_PROPERTIES:
        properties.pop(key, None)
    return properties
