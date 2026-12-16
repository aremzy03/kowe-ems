"""
Finding a school by name on kowe.app/login (EMS-School-Name-Search-Playbook.md,
Prompt 1, D1–D4).

Extra schools are bare Tenant rows (bulk_create: no schema is made); the
search only reads the public table.
"""
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from platform_admin.lookup_views import SchoolSearchView
from platform_admin.models import Tenant
from platform_admin.search import normalise_for_search, query_words
from platform_admin.services import clean_state
from platform_admin.tenancy import frontend_origin_for_tenant, tenant_slug_for

SEARCH = '/api/schools/search/'
LOOKUP = '/api/schools/lookup/'


class NormaliseTests(SimpleTestCase):
    def test_case_accents_and_punctuation(self):
        cases = {
            'Bright Stars Academy': 'bright stars academy',
            "St. Mary's College": 'st marys college',
            'St Mary’s': 'st marys',
            'Ọ̀run Model School': 'orun model school',
            'Faith & Hope Schools': 'faith and hope schools',
            '  Kings-College, (Lagos)  ': 'kings college lagos',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalise_for_search(raw), expected)

    def test_query_words(self):
        self.assertEqual(query_words('te'), [])
        self.assertEqual(query_words('a b c'), [])  # one-letter words dropped, then too short
        self.assertEqual(query_words('st. mary'), ['st', 'mary'])
        self.assertEqual(query_words('A Bright'), ['bright'])
        self.assertEqual(query_words('abc'), ['abc'])
        self.assertEqual(query_words('x' * 200), ['x' * 80])

    def test_clean_state(self):
        self.assertEqual(clean_state(' Lagos '), 'Lagos')
        self.assertEqual(clean_state(''), '')
        self.assertEqual(clean_state(None), '')
        with self.assertRaises(ValidationError):
            clean_state('Wakanda')


class SchoolSearchTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        connection.set_schema_to_public()
        self.client_api = APIClient()  # a stranger on kowe.app: no auth, no tenant header
        # The test school is made with no name; give it one to search for.
        self.tenant.school_name = 'Test Harbour Academy'
        self.tenant.save(update_fields=['school_name'])

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _school(self, name, **extra):
        schema = 's_' + uuid.uuid4().hex[:12]
        return Tenant.objects.bulk_create([
            Tenant(
                schema_name=schema, school_name=name,
                search_name=normalise_for_search(name), **extra,
            ),
        ])[0]

    def _search(self, q):
        response = self.client_api.get(SEARCH, {'q': q})
        connection.set_schema_to_public()
        return response

    def _names(self, q):
        response = self._search(q)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return [row['school_name'] for row in response.data['results']]

    def test_every_word_must_appear_in_any_order(self):
        self._school('Bright Stars Academy', state='Lagos')
        for q in ('bright stars', 'stars bright', 'academy bright', 'BRIGHT', 'brig sta'):
            with self.subTest(q=q):
                self.assertEqual(self._names(q), ['Bright Stars Academy'])
        for q in ('bright moon', 'brite stars'):
            with self.subTest(q=q):
                self.assertEqual(self._names(q), [])

    def test_punctuation_and_accents_in_the_query(self):
        self._school("St. Mary's College")
        self._school('Ọ̀run Model School')
        self.assertEqual(self._names('st marys'), ["St. Mary's College"])
        self.assertEqual(self._names("St. Mary's"), ["St. Mary's College"])
        self.assertEqual(self._names('orun'), ['Ọ̀run Model School'])
        self.assertEqual(self._names('Ọ̀run'), ['Ọ̀run Model School'])

    def test_too_short_returns_nothing(self):
        self._school('Bright Stars Academy')
        for q in ('', 'br', 'b s', '  ', '!!!'):
            with self.subTest(q=q):
                self.assertEqual(self._names(q), [])

    def test_starts_with_first_then_alphabetical_and_at_most_three(self):
        for name in ('Zion Bright School', 'Ade Bright College', 'Bright Future', 'Bright Angels', 'Brightway'):
            self._school(name)
        response = self._search('bright')
        names = [row['school_name'] for row in response.data['results']]
        self.assertEqual(names, ['Bright Angels', 'Bright Future', 'Brightway'])
        self.assertEqual(set(response.data), {'results'})  # never a count of the rest

    def test_inactive_unlisted_and_public_never_appear(self):
        self._school('Hidden Stars School', listed_by_name=False)
        self._school('Paused Stars School', is_active=False)
        self._school('Open Stars School')
        self.assertEqual(self._names('stars school'), ['Open Stars School'])
        public = Tenant.objects.filter(schema_name='public').first()
        if public is None:
            public = Tenant.objects.bulk_create([Tenant(schema_name='public')])[0]
        Tenant.objects.filter(pk=public.pk).update(
            school_name='Public Stars School', search_name='public stars school', is_active=True,
        )
        self.assertEqual(self._names('stars school'), ['Open Stars School'])

    def test_result_fields_match_the_lookup(self):
        Tenant.objects.filter(pk=self.tenant.pk).update(state='Oyo')
        self.tenant.refresh_from_db()
        response = self._search(self.tenant.school_name)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(
            response.data['results'],
            [{
                'slug': tenant_slug_for(self.tenant),
                'school_name': self.tenant.school_name,
                'state': 'Oyo',
                'login_url': f'{frontend_origin_for_tenant(self.tenant)}/login',
            }],
        )
        lookup = self.client_api.get(LOOKUP, {'slug': tenant_slug_for(self.tenant)})
        connection.set_schema_to_public()
        self.assertEqual(lookup.data['login_url'], response.data['results'][0]['login_url'])

    def test_unlisted_school_is_still_found_by_address(self):
        Tenant.objects.filter(pk=self.tenant.pk).update(listed_by_name=False)
        self.assertEqual(self._names(self.tenant.school_name), [])
        lookup = self.client_api.get(LOOKUP, {'slug': tenant_slug_for(self.tenant)})
        connection.set_schema_to_public()
        self.assertEqual(lookup.status_code, status.HTTP_200_OK)

    def test_save_keeps_search_name_in_step_with_the_name(self):
        self.tenant.school_name = 'Renamed Stars Academy'
        self.tenant.save(update_fields=['school_name'])
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.search_name, 'renamed stars academy')
        self.assertEqual(self._names('renamed stars'), ['Renamed Stars Academy'])

    def test_needs_no_tenant_header_or_auth(self):
        response = self._search(self.tenant.school_name)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertNotIn('HTTP_X_TENANT_SLUG', response.wsgi_request.META)

    def test_throttled_per_ip_on_its_own_scope(self):
        throttle = SchoolSearchView.throttle_classes[0]()
        self.assertEqual(throttle.scope, 'school_search')
        self.assertEqual(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['school_search'], '40/min')
        for _ in range(40):
            self.assertEqual(self._search('stars').status_code, status.HTTP_200_OK)
        self.assertEqual(self._search('stars').status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class CreateSchoolStateTests(TenantTestCase):
    def test_create_school_rejects_an_unknown_state_before_creating_anything(self):
        from platform_admin.services import create_school

        connection.set_schema_to_public()
        before = Tenant.objects.count()
        with self.assertRaises(ValidationError) as ctx:
            create_school(
                school_name='Nowhere School', slug='nowhere-school', actor=None,
                created_via='platform', state='Wakanda',
            )
        self.assertIn('state', ctx.exception.message_dict)
        self.assertEqual(Tenant.objects.count(), before)
        connection.set_tenant(self.tenant)
