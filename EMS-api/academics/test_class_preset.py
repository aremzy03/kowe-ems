"""Class-structure preset (D11): adds only what's missing, so applying twice is harmless."""

from django.contrib.auth import get_user_model
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Arm, ClassLevel
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/academics/class-levels/preset/'


class ClassPresetTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email='preset-admin@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)

    def test_apply_twice_creates_nothing_the_second_time(self):
        body = {'groups': ['primary', 'jss', 'ss'], 'arms': ['A', 'B']}
        first = self.api.post(URL, body, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(len(first.data['created_levels']), 12)
        self.assertEqual(len(first.data['created_arms']), 24)
        self.assertIn('JSS1 A', first.data['created_arms'])
        self.assertEqual(ClassLevel.objects.count(), 12)
        self.assertEqual(Arm.objects.count(), 24)

        second = self.api.post(URL, body, format='json')
        self.assertEqual(second.status_code, status.HTTP_200_OK, second.data)
        self.assertEqual(second.data['created_levels'], [])
        self.assertEqual(second.data['created_arms'], [])
        self.assertEqual(second.data['skipped'], 36)
        self.assertEqual(ClassLevel.objects.count(), 12)
        self.assertEqual(Arm.objects.count(), 24)

    def test_existing_classes_match_loosely(self):
        jss1 = ClassLevel.objects.create(name='JSS 1')
        Arm.objects.create(class_level=jss1, name='A')
        response = self.api.post(URL, {'groups': ['jss'], 'arms': ['A', 'B']}, format='json')
        self.assertEqual(response.data['created_levels'], ['JSS2', 'JSS3'])
        self.assertIn('JSS 1 B', response.data['created_arms'])
        self.assertNotIn('JSS 1 A', response.data['created_arms'])
        self.assertFalse(ClassLevel.objects.filter(name='JSS1').exists())
        self.assertEqual(jss1.arms.count(), 2)

    def test_adding_arm_b_later(self):
        self.api.post(URL, {'groups': ['nursery'], 'arms': ['A']}, format='json')
        response = self.api.post(URL, {'groups': ['nursery'], 'arms': ['A', 'B']}, format='json')
        self.assertEqual(response.data['created_levels'], [])
        self.assertEqual(response.data['created_arms'], ['Nursery 1 B', 'Nursery 2 B'])

    def test_validation(self):
        for body in ({}, {'groups': []}, {'groups': ['college']}, {'groups': ['jss'], 'arms': ['C']},
                     {'groups': ['jss'], 'arms': []}, {'groups': 'jss'}):
            response = self.api.post(URL, body, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, body)
        self.assertEqual(ClassLevel.objects.count(), 0)

    def test_admin_only(self):
        teacher = User.objects.create_user(email='preset-teacher@example.com', password='x')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        self.api.force_authenticate(user=teacher)
        response = self.api.post(URL, {'groups': ['jss']}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
