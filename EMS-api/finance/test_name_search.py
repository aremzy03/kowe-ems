"""Full names match in every search box: "Ada Okafor", "Okafor, Ada", any case."""

from django.test import SimpleTestCase

from config.search import search_q
from finance.tests import FinanceInvoicingTestCase


class SearchQTests(SimpleTestCase):
    def test_blank_text_does_not_filter(self):
        self.assertFalse(search_q('  , ', 'first_name'))


class FullNameSearchTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self._make_fees()
        self._generate(self.admin)
        self.ada, self.other = self.students[0], self.students[1]
        self.ada.first_name, self.ada.last_name = 'Ada Grace', 'Okafor'
        self.ada.save()
        # Shares a first name, so a match on any one word would be wrong.
        self.other.first_name, self.other.last_name = 'Ada', 'Bello'
        self.other.save()
        self.api.force_authenticate(user=self.admin)

    def test_student_searches(self):
        urls = (
            ('/api/academics/students/', {}),
            ('/api/academics/enrollments/', {}),
            ('/api/finance/students/', {}),
            ('/api/finance/students/', {'all_terms': '1'}),
            ('/api/finance/invoices/', {}),
            ('/api/finance/defaulters/', {}),
        )
        for url, params in urls:
            for text in ('Ada Okafor', 'Okafor, Ada', 'okafor ada grace', 'Ada Grace', 'Okaf'):
                with self.subTest(url=url, params=params, text=text):
                    response = self.api.get(url, {**params, 'search': text})
                    self.assertEqual(response.status_code, 200)
                    body = response.content.decode()
                    self.assertIn(self.ada.admission_number, body)
                    self.assertNotIn(self.other.admission_number, body)

    def test_student_export(self):
        response = self.api.get('/api/academics/exports/students/', {'search': 'Ada Okafor'})
        body = b''.join(response.streaming_content).decode()
        self.assertIn(self.ada.admission_number, body)
        self.assertNotIn(self.other.admission_number, body)

    def test_staff_directory(self):
        self.bursar.first_name, self.bursar.last_name = 'Ngozi', 'Bello'
        self.bursar.save()
        self.teacher.first_name, self.teacher.last_name = 'Ngozi', 'Musa'
        self.teacher.save()
        body = self.api.get('/api/memberships/members/', {'search': 'Ngozi Bello'}).content.decode()
        self.assertIn(self.bursar.email, body)
        self.assertNotIn(self.teacher.email, body)
