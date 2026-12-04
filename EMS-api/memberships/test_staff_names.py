"""Staff names: admins fill in missing names; people change their own."""

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
MEMBERS_URL = '/api/memberships/members/'


class StaffNameTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.admin = User.objects.create_user(email='admin-n@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.nameless = User.objects.create_user(email='t-nameless@example.com', password='pass12345')
        self.nameless_m = SchoolMembership.objects.create(
            user=self.nameless, role=SchoolMembership.Role.TEACHER,
        )
        self.named = User.objects.create_user(
            email='t-named@example.com', password='pass12345', first_name='Ada', last_name='Obi',
        )
        self.named_m = SchoolMembership.objects.create(
            user=self.named, role=SchoolMembership.Role.TEACHER,
        )
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def _patch(self, user, membership, body):
        self.api.force_authenticate(user=user)
        return self.api.patch(f'{MEMBERS_URL}{membership.pk}/', body, format='json')

    def test_admin_can_fill_in_a_missing_name(self):
        response = self._patch(self.admin, self.nameless_m, {'first_name': ' Bola ', 'last_name': 'Ade'})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.nameless.refresh_from_db()
        self.assertEqual((self.nameless.first_name, self.nameless.last_name), ('Bola', 'Ade'))
        self.assertEqual(response.data['first_name'], 'Bola')

    def test_admin_cannot_overwrite_a_name_the_person_set(self):
        response = self._patch(self.admin, self.named_m, {'first_name': 'Someone'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.named.refresh_from_db()
        self.assertEqual(self.named.first_name, 'Ada')
        # Sending the same value (e.g. a form resubmitting it) is fine.
        same = self._patch(self.admin, self.named_m, {'first_name': 'Ada', 'role': 'bursar'})
        self.assertEqual(same.status_code, status.HTTP_200_OK, same.data)

    def test_non_admin_cannot_edit_names(self):
        response = self._patch(self.named, self.nameless_m, {'first_name': 'X'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_anyone_can_change_their_own_name(self):
        self.api.force_authenticate(user=self.named)
        response = self.api.patch('/api/auth/me/', {'first_name': 'Adaeze'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.named.refresh_from_db()
        self.assertEqual(self.named.first_name, 'Adaeze')
        self.assertEqual(response.data['first_name'], 'Adaeze')
        empty = self.api.patch('/api/auth/me/', {}, format='json')
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)
