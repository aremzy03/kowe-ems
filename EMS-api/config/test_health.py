"""Health endpoints, production settings for the proxy chain, reserved slugs."""

from unittest import mock

from django.db import connection
from django.test import Client
from django_tenants.test.cases import TenantTestCase


class HealthEndpointTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        # No X-Tenant-Slug header and no credentials, like Docker and UptimeRobot.
        self.anon = Client()

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def test_health_is_public_and_needs_no_tenant(self):
        response = self.anon.get('/api/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok', 'release': 'dev'})
        self.assertIn('no-cache', response['Cache-Control'])

    def test_health_does_not_touch_the_database(self):
        # Liveness must stay 200 while Postgres is down; ready reports it.
        with self.assertNumQueries(0):
            response = self.anon.get('/api/health/', HTTP_X_TENANT_SLUG='no-such-school')
        self.assertEqual(response.status_code, 200)

    def test_ready_is_503_when_the_database_is_down(self):
        from config import health

        def down():
            raise OSError('db down')

        checks = tuple((name, down if name == 'database' else fn) for name, fn in health.CHECKS)
        with mock.patch.object(health, 'CHECKS', checks), self.assertLogs('config.health', level='ERROR'):
            response = self.anon.get('/api/health/ready/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['checks']['database'], 'error')

    def test_health_refuses_writes(self):
        self.assertEqual(self.anon.post('/api/health/').status_code, 405)

    def test_ready_reports_every_check_ok(self):
        response = self.anon.get('/api/health/ready/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {'status': 'ok', 'checks': {'database': 'ok', 'cache': 'ok', 'storage': 'ok'}},
        )

    def test_ready_is_503_when_the_cache_is_down(self):
        with mock.patch('config.health.cache.set', side_effect=ConnectionError('redis down')), \
                self.assertLogs('config.health', level='ERROR'):
            response = self.anon.get('/api/health/ready/')
        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body['status'], 'error')
        self.assertEqual(body['checks'], {'database': 'ok', 'cache': 'error', 'storage': 'ok'})
        self.assertNotIn('redis down', response.content.decode())

    def test_ready_is_503_when_storage_is_down(self):
        with mock.patch('config.health.default_storage.exists', side_effect=OSError('R2 down')), \
                self.assertLogs('config.health', level='ERROR'):
            response = self.anon.get('/api/health/ready/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['checks']['storage'], 'error')


class ProductionSettingsTests(TenantTestCase):
    def test_health_is_exempt_from_the_https_redirect(self):
        import re

        import config.settings.production as production

        self.assertTrue(production.SECURE_SSL_REDIRECT)
        self.assertTrue(any(re.search(p, 'api/health/ready/') for p in production.SECURE_REDIRECT_EXEMPT))
        self.assertFalse(any(re.search(p, 'api/auth/login/') for p in production.SECURE_REDIRECT_EXEMPT))
        self.assertTrue(production.DATABASES['default']['CONN_HEALTH_CHECKS'])
        self.assertGreater(production.DATABASES['default']['CONN_MAX_AGE'], 0)


class ReservedSlugTests(TenantTestCase):
    def test_infrastructure_hosts_are_reserved(self):
        from platform_admin.services import RESERVED_SLUGS

        for slug in ('staging', 'ops', 'dokploy', 'traefik', 'cdn', 'files', 'assets', 'api', 'platform', 'www'):
            self.assertIn(slug, RESERVED_SLUGS, slug)
