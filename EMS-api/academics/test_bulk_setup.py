"""Bulk academics tools: many subjects at once, one arm on many classes. Both are safe to run twice."""

from django.contrib.auth import get_user_model
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Arm, ClassLevel, Subject
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
SUBJECTS = '/api/academics/subjects/'
ARMS = '/api/academics/arms/bulk/'


class BulkSetupTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email='bulk-admin@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)

    def post(self, url, body):
        return self.api.post(url, body, format='json')

    def test_subjects_bulk_adds_missing_and_reports_clashes(self):
        Subject.objects.create(code='PHY', name='Physical and Health Education')
        Subject.objects.create(code='MTH', name='Mathematics')
        response = self.post(SUBJECTS + 'bulk/', {'subjects': [
            {'code': 'eng', 'name': 'English Language'},
            {'code': 'MTH', 'name': 'mathematics'},
            {'code': 'PHY', 'name': 'Physics'},
            {'code': 'ENG', 'name': 'English Language'},
        ]})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['created'], ['ENG English Language'])
        self.assertEqual(response.data['skipped'], ['MTH mathematics', 'ENG English Language'])
        self.assertEqual(
            response.data['conflicts'],
            ['PHY is already used by Physical and Health Education, so Physics was not added.'],
        )
        again = self.post(SUBJECTS + 'bulk/', {'subjects': [{'code': 'ENG', 'name': 'English Language'}]})
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(Subject.objects.count(), 3)

    def test_subjects_bulk_rejects_rows_without_a_code_or_name(self):
        response = self.post(SUBJECTS + 'bulk/', {'subjects': [{'code': 'ENG', 'name': ''}]})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Subject.objects.count(), 0)

    def test_codes_are_stored_in_capitals_and_case_does_not_dodge_uniqueness(self):
        response = self.post(SUBJECTS, {'code': ' mth ', 'name': 'Mathematics'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['code'], 'MTH')
        clash = self.post(SUBJECTS, {'code': 'Mth', 'name': 'Maths again'})
        self.assertEqual(clash.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('code', clash.data)

    def test_arm_added_to_many_classes_once(self):
        jss1, jss2 = ClassLevel.objects.create(name='JSS1'), ClassLevel.objects.create(name='JSS2')
        Arm.objects.create(class_level=jss1, name='C')
        response = self.post(ARMS, {'class_levels': [str(jss1.pk), str(jss2.pk)], 'name': 'C'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data, {'created': ['JSS2 C'], 'skipped': ['JSS1 C']})
        self.assertEqual(Arm.objects.filter(name='C').count(), 2)

    def test_arm_bulk_checks_its_input_before_adding_anything(self):
        jss1 = ClassLevel.objects.create(name='JSS1')
        missing = '00000000-0000-0000-0000-000000000000'
        response = self.post(ARMS, {'class_levels': [str(jss1.pk), missing], 'name': 'C'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.post(ARMS, {'class_levels': [str(jss1.pk)], 'name': ' '}).status_code, 400)
        self.assertFalse(Arm.objects.exists())

    def test_bulk_tools_are_admin_only(self):
        teacher = User.objects.create_user(email='bulk-teacher@example.com', password='x')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        self.api.force_authenticate(user=teacher)
        self.assertEqual(self.post(SUBJECTS + 'bulk/', {'subjects': []}).status_code, 403)
        self.assertEqual(self.post(ARMS, {'class_levels': [], 'name': 'C'}).status_code, 403)
