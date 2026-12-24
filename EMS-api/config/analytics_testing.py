"""Test helper for server-side PostHog events (playbook Prompt 4).

Mix into a TenantTestCase subclass, before the base class. PostHog is turned
on and its SDK replaced by a mock, so nothing reaches the network. Wrap the
action in ``self.committed()``: the test transaction never commits, so
on-commit captures only run inside it.
"""

from contextlib import contextmanager
from unittest import mock

from django.test import override_settings

from config import analytics


class AnalyticsCaptureMixin:
    def setUp(self):
        super().setUp()
        analytics._slug_cache.clear()
        enabled = override_settings(POSTHOG_ENABLED=True)
        enabled.enable()
        self.addCleanup(enabled.disable)
        sdk = mock.patch.object(analytics, 'posthog')
        self.sdk = sdk.start()
        self.addCleanup(sdk.stop)
        # No browser distinct id from tracing headers.
        context = mock.patch.object(
            analytics.posthog_contexts, 'get_context_distinct_id', return_value=None,
        )
        context.start()
        self.addCleanup(context.stop)

    def accept_analytics(self, *users):
        """Server events carry a person's id only once they have accepted."""
        for user in users:
            user.record_analytics_consent(True, 'test')

    @contextmanager
    def committed(self):
        with self.captureOnCommitCallbacks(execute=True):
            yield

    @property
    def school_slug(self):
        from platform_admin.tenancy import tenant_slug_for

        return tenant_slug_for(self.tenant)

    def captured(self, event):
        return [
            call.kwargs for call in self.sdk.capture.call_args_list if call.args[0] == event
        ]

    def assert_event(self, event, *, distinct_id, properties, school=None):
        """Exactly one ``event``, with exactly these properties and the school group."""
        calls = self.captured(event)
        self.assertEqual(len(calls), 1, f'{event}: {calls}')
        sent = calls[0]
        if distinct_id is analytics.SCHOOL:
            slug = school or self.school_slug
            self.assertEqual(sent['distinct_id'], f'school:{slug}')
            self.assertEqual(sent['options'], {'process_person_profile': False})
        else:
            self.assertEqual(sent['distinct_id'], str(distinct_id))
            self.assertNotIn('options', sent)
        self.assertEqual(sent['properties'], properties)
        self.assertEqual(sent['groups'], {analytics.SCHOOL_GROUP: school or self.school_slug})
        return sent

    def assert_not_sent(self, event):
        self.assertEqual(self.captured(event), [])
