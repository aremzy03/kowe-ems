"""Error tracking: Django/DRF exceptions, Celery failures, logged exceptions.

PostHog's integrations call the module-level ``posthog.capture_exception``;
it is mocked here, and the mock records the PostHog context it ran in.
"""

import importlib
import logging
import sys
from unittest import mock

from django.db import connection
from django.http import HttpResponse
from django.test import Client, override_settings
from django.urls import path
from django_tenants.test.cases import TenantTestCase
from posthog import contexts
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from config import analytics
from config.celery import app


# --- URLconf for this module (ROOT_URLCONF override) ---------------------------


def plain_view_that_raises(request):
    raise RuntimeError('plain view broke')


class _OpenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


class DrfRaises(_OpenView):
    def get(self, request):
        raise RuntimeError('drf view broke')


class DrfValidation(_OpenView):
    def get(self, request):
        raise ValidationError({'field': 'bad'})


def ok_view(request):
    return HttpResponse('ok')


urlpatterns = [
    path('api/test/plain-raises/', plain_view_that_raises),
    path('api/test/drf-raises/', DrfRaises.as_view()),
    path('api/test/drf-400/', DrfValidation.as_view()),
    path('api/test/ok/', ok_view),
]


@app.task(bind=True, name='config.test_error_tracking.failing_task')
def failing_task(self, item_id, schema_name):
    raise RuntimeError(f'task failed for {item_id}')


class _Recorder:
    """Stands in for posthog.capture_exception; keeps the context of each call."""

    def __init__(self):
        self.calls = []

    def __call__(self, exc=None, **kwargs):
        self.calls.append(
            {
                'exc': exc,
                'kwargs': kwargs,
                'distinct_id': contexts.get_context_distinct_id(),
                'tags': dict(contexts.get_tags()),
            }
        )


ENABLED = override_settings(POSTHOG_ENABLED=True, POSTHOG_MW_CAPTURE_EXCEPTIONS=True)


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        analytics._slug_cache.clear()
        self.recorder = _Recorder()
        patcher = mock.patch('posthog.capture_exception', self.recorder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    @property
    def slug(self):
        return self.domain.domain.split('.')[0].lower()

    def use_settings(self, **overrides):
        # Class-level override_settings is ignored on TenantTestCase (its
        # setUpClass skips Django's hook), so tests enable it here.
        cm = override_settings(**overrides)
        cm.enable()
        self.addCleanup(cm.disable)


class RequestErrorTests(_Base):
    def setUp(self):
        super().setUp()
        self.use_settings(
            POSTHOG_ENABLED=True,
            POSTHOG_MW_CAPTURE_EXCEPTIONS=True,
            ROOT_URLCONF='config.test_error_tracking',
        )

    def get(self, url, **headers):
        client = Client(raise_request_exception=False)
        return client.get(url, HTTP_X_TENANT_SLUG=self.slug, **headers)

    def test_view_error_is_captured_with_the_browser_identity_and_school(self):
        response = self.get(
            '/api/test/plain-raises/',
            HTTP_X_POSTHOG_DISTINCT_ID='user-123',
            HTTP_X_POSTHOG_SESSION_ID='session-abc',
        )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(self.recorder.calls), 1)
        call = self.recorder.calls[0]
        self.assertIsInstance(call['exc'], RuntimeError)
        self.assertEqual(call['distinct_id'], 'user-123')
        self.assertEqual(call['tags']['$groups'], {'school': self.slug})
        self.assertNotIn('email', call['tags'])

    def test_drf_server_error_is_captured_once(self):
        response = self.get('/api/test/drf-raises/')
        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(self.recorder.calls), 1)

    def test_drf_validation_error_is_not_captured(self):
        response = self.get('/api/test/drf-400/')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.recorder.calls, [])

    def test_success_is_not_captured(self):
        self.assertEqual(self.get('/api/test/ok/').status_code, 200)
        self.assertEqual(self.recorder.calls, [])

    @override_settings(POSTHOG_ENABLED=False, POSTHOG_MW_CAPTURE_EXCEPTIONS=False)
    def test_nothing_is_captured_when_posthog_is_off(self):
        self.assertEqual(self.get('/api/test/plain-raises/').status_code, 500)
        self.assertEqual(self.get('/api/test/drf-raises/').status_code, 500)
        self.assertEqual(self.recorder.calls, [])


class CeleryFailureTests(_Base):
    def setUp(self):
        super().setUp()
        self.use_settings(POSTHOG_ENABLED=True)
        analytics.instrument_celery()
        self.addCleanup(analytics.uninstrument_celery)

    def test_failed_task_is_captured_with_its_schema_and_school(self):
        result = failing_task.apply(args=('item-1', self.tenant.schema_name))
        self.assertTrue(result.failed())
        self.assertEqual(len(self.recorder.calls), 1)
        call = self.recorder.calls[0]
        self.assertIsInstance(call['exc'], RuntimeError)
        self.assertEqual(call['tags']['schema_name'], self.tenant.schema_name)
        self.assertEqual(call['tags']['$groups'], {'school': self.slug})
        self.assertEqual(call['tags']['celery_task_name'], failing_task.name)

    def test_schema_name_is_found_by_keyword_too(self):
        failing_task.apply(kwargs={'item_id': 'x', 'schema_name': self.tenant.schema_name})
        self.assertEqual(
            self.recorder.calls[0]['tags']['schema_name'], self.tenant.schema_name
        )

    def test_no_lifecycle_events_are_sent(self):
        with mock.patch('posthog.capture') as capture:
            failing_task.apply(args=('item-1', self.tenant.schema_name))
        capture.assert_not_called()

    def test_unknown_schema_still_captures_without_a_group(self):
        failing_task.apply(args=('item-1', 'no_such_school'))
        self.assertEqual(len(self.recorder.calls), 1)
        self.assertNotIn('$groups', self.recorder.calls[0]['tags'])


class LoggedExceptionTests(_Base):
    def setUp(self):
        super().setUp()
        sdk = mock.patch.object(analytics, 'posthog')
        self.sdk = sdk.start()
        self.addCleanup(sdk.stop)
        self.handler = analytics.PostHogErrorHandler()

    def _record(self, name, *, with_exc=True, msg='Could not store receipt for payment %s'):
        try:
            raise OSError('storage down')
        except OSError:
            exc_info = sys.exc_info() if with_exc else None
        return logging.LogRecord(
            name, logging.ERROR, __file__, 1, msg, ('pay-1',), exc_info
        )

    @ENABLED
    def test_logged_exception_is_captured_with_the_template_not_the_args(self):
        self.handler.emit(self._record('finance.receipts'))
        exc = self.sdk.capture_exception.call_args.args[0]
        self.assertIsInstance(exc, OSError)
        props = self.sdk.capture_exception.call_args.kwargs['properties']
        self.assertEqual(props['logger'], 'finance.receipts')
        self.assertEqual(props['log_message'], 'Could not store receipt for payment %s')

    @ENABLED
    def test_records_without_an_exception_are_ignored(self):
        self.handler.emit(self._record('finance.receipts', with_exc=False))
        self.sdk.capture_exception.assert_not_called()

    @ENABLED
    def test_loggers_captured_elsewhere_are_skipped(self):
        for name in ('django.request', 'celery.app.trace', 'posthog', 'config.analytics'):
            self.handler.emit(self._record(name))
        self.sdk.capture_exception.assert_not_called()

    def test_off_when_posthog_is_off(self):
        self.handler.emit(self._record('finance.receipts'))
        self.sdk.capture_exception.assert_not_called()

    def test_handler_is_on_the_root_logger(self):
        handlers = logging.getLogger().handlers
        self.assertTrue(any(isinstance(h, analytics.PostHogErrorHandler) for h in handlers))


class SentryRemovedTests(TenantTestCase):
    def test_production_settings_import_without_sentry(self):
        with mock.patch.dict(sys.modules, {'sentry_sdk': None}):
            module = importlib.import_module('config.settings.production')
            importlib.reload(module)
        self.assertFalse(hasattr(module, 'SENTRY_DSN'))

