"""Parent-link status on the admin student list, and the ``?parent=`` filter."""

from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import Guardian, Student, StudentGuardianLink
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/academics/students/'


class ParentStatusTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        admin = User.objects.create_user(email='admin-ps@example.com', password='x')
        SchoolMembership.objects.create(user=admin, role=SchoolMembership.Role.ADMIN)
        parent = User.objects.create_user(email='mum-ps@example.com', password='x')

        def student(last, adm):
            return Student.objects.create(
                first_name='Kid', last_name=last, date_of_birth=date(2015, 1, 1),
                gender='female', admission_number=adm, admission_date=date(2024, 9, 1),
            )

        self.linked = student('Adeyemi', 'PS-1')
        self.pending = student('Bello', 'PS-2')
        self.none = student('Chukwu', 'PS-3')
        StudentGuardianLink.objects.create(
            student=self.linked, guardian=Guardian.objects.create(full_name='Mum', user=parent),
        )
        # A contact-only guardian alongside the parent account still reads as linked.
        StudentGuardianLink.objects.create(
            student=self.linked, guardian=Guardian.objects.create(full_name='Uncle'),
        )
        StudentGuardianLink.objects.create(
            student=self.pending, guardian=Guardian.objects.create(full_name='Dad', phone_number='0803'),
        )

        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=admin)

    def _list(self, **params):
        res = self.api.get(URL, params)
        self.assertEqual(res.status_code, 200, res.content)
        return {row['admission_number']: row['parent_status'] for row in res.json()['results']}

    def test_each_row_carries_its_status(self):
        self.assertEqual(
            self._list(), {'PS-1': 'linked', 'PS-2': 'pending', 'PS-3': 'none'},
        )

    def test_filter_by_status(self):
        self.assertEqual(self._list(parent='linked'), {'PS-1': 'linked'})
        self.assertEqual(self._list(parent='pending'), {'PS-2': 'pending'})
        self.assertEqual(self._list(parent='none'), {'PS-3': 'none'})

    def test_unknown_filter_value_is_ignored(self):
        self.assertEqual(len(self._list(parent='bogus')), 3)

    def test_detail_carries_status(self):
        res = self.api.get(f'{URL}{self.pending.id}/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['parent_status'], 'pending')
