"""config.analytics: PostHog wrapper, middleware callbacks, CORS headers.

The PostHog SDK is always mocked. Nothing here may reach the network.
"""

from unittest import mock

from django.db import connection, transaction
from django.test import Client, RequestFactory, override_settings
from django_tenants.test.cases import TenantTestCase

from config import analytics

ENABLED = override_settings(POSTHOG_ENABLED=True)


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        analytics._slug_cache.clear()
        patcher = mock.patch.object(analytics, 'posthog')
        self.sdk = patcher.start()
        self.addCleanup(patcher.stop)
        # No request context: no browser distinct id.
        ctx = mock.patch.object(
            analytics.posthog_contexts, 'get_context_distinct_id', return_value=None
        )
        self.context_id = ctx.start()
        self.addCleanup(ctx.stop)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    @property
    def slug(self):
        return self.domain.domain.split('.')[0].lower()


class CaptureTests(_Base):
    def test_disabled_sends_nothing(self):
        analytics.capture('anything', distinct_id='u1')
        analytics.capture_exception(ValueError('x'))
        analytics.group_identify_school(self.tenant)
        self.sdk.capture.assert_not_called()
        self.sdk.capture_exception.assert_not_called()
        self.sdk.group_identify.assert_not_called()

    @ENABLED
    def test_adds_the_school_group_inside_a_tenant(self):
        analytics.capture('results_published', distinct_id='u1', properties={'count': 3})
        self.sdk.capture.assert_called_once_with(
            'results_published',
            distinct_id='u1',
            properties={'count': 3},
            groups={'school': self.slug},
        )

    @ENABLED
    def test_no_group_on_the_public_schema(self):
        connection.set_schema_to_public()
        analytics.capture('school_provisioned', distinct_id='u1')
        kwargs = self.sdk.capture.call_args.kwargs
        self.assertNotIn('groups', kwargs)

    @ENABLED
    def test_explicit_none_groups_sends_no_group(self):
        analytics.capture('x', distinct_id='u1', groups=None)
        self.assertNotIn('groups', self.sdk.capture.call_args.kwargs)

    @ENABLED
    def test_no_actor_falls_back_to_the_school_without_a_person(self):
        analytics.capture('payment_succeeded')
        kwargs = self.sdk.capture.call_args.kwargs
        self.assertEqual(kwargs['distinct_id'], f'school:{self.slug}')
        self.assertEqual(kwargs['options'], {'process_person_profile': False})

    @ENABLED
    def test_school_owned_event_ignores_the_browser_id(self):
        self.context_id.return_value = 'browser-user'
        analytics.capture('report_card_generated', distinct_id=analytics.SCHOOL)
        kwargs = self.sdk.capture.call_args.kwargs
        self.assertEqual(kwargs['distinct_id'], f'school:{self.slug}')
        self.assertEqual(kwargs['options'], {'process_person_profile': False})

    @ENABLED
    def test_actor_event_without_a_membership_has_no_role(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user(email='nobody@example.com', password='x')
        with self.captureOnCommitCallbacks(execute=True):
            analytics.capture_actor_on_commit('x', actor=user, properties={'n': 1})
        kwargs = self.sdk.capture.call_args.kwargs
        self.assertEqual(kwargs['properties'], {'n': 1})

    @ENABLED
    def test_actor_id_is_sent_only_after_they_accept(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user(email='nobody@example.com', password='x')
        for choice, expected in (
            (None, f'school:{self.slug}'),
            (False, f'school:{self.slug}'),
            (True, str(user.pk)),
        ):
            with self.subTest(choice=choice):
                user.analytics_consent = choice
                # The browser's id must not stand in for the missing one.
                self.context_id.return_value = str(user.pk)
                with self.captureOnCommitCallbacks(execute=True):
                    analytics.capture_actor_on_commit('x', actor=user)
                kwargs = self.sdk.capture.call_args.kwargs
                self.assertEqual(kwargs['distinct_id'], expected)

    @ENABLED
    def test_no_actor_uses_the_browser_id_from_the_request_context(self):
        self.context_id.return_value = 'browser-user'
        analytics.capture('attendance_marked')
        kwargs = self.sdk.capture.call_args.kwargs
        self.assertEqual(kwargs['distinct_id'], 'browser-user')
        self.assertNotIn('options', kwargs)

    @ENABLED
    def test_uuid_distinct_ids_are_sent_as_strings(self):
        import uuid

        user_id = uuid.uuid4()
        analytics.capture('x', distinct_id=user_id)
        self.assertEqual(self.sdk.capture.call_args.kwargs['distinct_id'], str(user_id))

    @ENABLED
    def test_sdk_errors_are_swallowed_and_logged(self):
        self.sdk.capture.side_effect = RuntimeError('network down')
        with self.assertLogs('config.analytics', level='WARNING'):
            analytics.capture('x', distinct_id='u1')

    @ENABLED
    def test_capture_exception_carries_the_school_group(self):
        err = ValueError('boom')
        analytics.capture_exception(err, task='documents.generate')
        self.sdk.capture_exception.assert_called_once_with(
            err, properties={'task': 'documents.generate'}, groups={'school': self.slug}
        )

    @ENABLED
    def test_group_identify_school(self):
        analytics.group_identify_school(self.tenant)
        group_type, key, props = self.sdk.group_identify.call_args.args
        self.assertEqual((group_type, key), ('school', self.slug))
        self.assertEqual(props['schema'], self.tenant.schema_name)
        self.assertIn('name', props)
        self.assertIn('created_at', props)


class CaptureOnCommitTests(_Base):
    @ENABLED
    def test_sends_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            analytics.capture_on_commit('invoices_generated', distinct_id='u1')
        self.sdk.capture.assert_called_once()
        self.assertEqual(self.sdk.capture.call_args.kwargs['groups'], {'school': self.slug})

    @ENABLED
    def test_sends_nothing_on_rollback(self):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    analytics.capture_on_commit('invoices_generated', distinct_id='u1')
                    raise RuntimeError('rolled back')
            except RuntimeError:
                pass
        self.sdk.capture.assert_not_called()

    @ENABLED
    def test_group_is_resolved_before_the_schema_changes(self):
        with self.captureOnCommitCallbacks(execute=True):
            analytics.capture_on_commit('x', distinct_id='u1')
            connection.set_schema_to_public()
        self.assertEqual(self.sdk.capture.call_args.kwargs['groups'], {'school': self.slug})

    def test_disabled_registers_nothing(self):
        with self.captureOnCommitCallbacks() as callbacks:
            analytics.capture_on_commit('x', distinct_id='u1')
        self.assertEqual(callbacks, [])


class MiddlewareCallbackTests(_Base):
    def test_health_is_skipped(self):
        rf = RequestFactory()
        self.assertFalse(analytics.middleware_request_filter(rf.get('/api/health/')))
        self.assertFalse(analytics.middleware_request_filter(rf.get('/api/health/ready/')))
        self.assertTrue(analytics.middleware_request_filter(rf.get('/api/auth/me/')))

    def test_extra_properties_tag_the_school(self):
        request = RequestFactory().get('/api/academics/students/')
        self.assertEqual(
            analytics.middleware_extra_properties(request), {'$groups': {'school': self.slug}}
        )
        connection.set_schema_to_public()
        self.assertEqual(analytics.middleware_extra_properties(request), {})

    def test_email_and_ip_are_dropped_from_request_properties(self):
        props = analytics.middleware_properties_map(
            {'email': 'admin@example.com', '$ip': '102.89.0.1', '$request_path': '/x'}
        )
        self.assertEqual(props, {'$request_path': '/x'})

    def test_slug_is_looked_up_once_per_schema(self):
        analytics.school_group()
        with self.assertNumQueries(0):
            analytics.school_group()


class SettingsTests(_Base):
    def test_off_in_tests(self):
        from django.conf import settings

        self.assertFalse(settings.POSTHOG_ENABLED)
        self.assertFalse(settings.POSTHOG_MW_CAPTURE_EXCEPTIONS)

    @override_settings(
        CORS_ALLOWED_ORIGINS=['https://school.kowe.app'],
        CORS_ALLOW_ALL_ORIGINS=False,
    )
    def test_cors_preflight_allows_the_posthog_tracing_headers(self):
        response = Client().options(
            '/api/auth/me/',
            HTTP_ORIGIN='https://school.kowe.app',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='x-posthog-distinct-id,x-posthog-session-id,x-posthog-window-id',
        )
        allowed = response.get('Access-Control-Allow-Headers', '').lower()
        self.assertIn('x-posthog-distinct-id', allowed)
        self.assertIn('x-posthog-session-id', allowed)
        self.assertIn('x-posthog-window-id', allowed)

    @ENABLED
    @override_settings(POSTHOG_MW_CAPTURE_EXCEPTIONS=True)
    def test_health_still_answers_with_posthog_on(self):
        response = Client().get('/api/health/')
        self.assertEqual(response.status_code, 200)
