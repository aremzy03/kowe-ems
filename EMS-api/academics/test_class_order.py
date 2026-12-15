"""Class order: Nursery 1 → SS3, wherever a class was added from, and the admin can change it."""

from django.contrib.auth import get_user_model
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.class_order import school_rank
from academics.models import ClassLevel
from academics.rollover import suggested_next_class
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
LIST = '/api/academics/class-levels/'
REORDER = '/api/academics/class-levels/reorder/'


def names():
    return list(ClassLevel.objects.values_list('name', flat=True))


class ClassOrderTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(email='order-admin@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)

    def test_rank_reads_the_section_before_the_number(self):
        ranked = sorted(['SS1', 'JSS3', 'Primary 6', 'Nursery 2', 'JSS1', 'Creche', 'KG 1'], key=school_rank)
        self.assertEqual(ranked, ['Creche', 'KG 1', 'Nursery 2', 'Primary 6', 'JSS1', 'JSS3', 'SS1'])

    def test_new_classes_land_in_school_order_whatever_order_they_are_added(self):
        for name in ('SS1', 'JSS1', 'Primary 2', 'Nursery 1', 'JSS2', 'Primary 1'):
            response = self.api.post(LIST, {'name': name}, format='json')
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(names(), ['Nursery 1', 'Primary 1', 'Primary 2', 'JSS1', 'JSS2', 'SS1'])
        listed = self.api.get(LIST).data
        rows = listed['results'] if isinstance(listed, dict) else listed
        self.assertEqual([row['order'] for row in rows], [1, 2, 3, 4, 5, 6])

    def test_preset_then_own_class_keeps_order(self):
        self.api.post('/api/academics/class-levels/preset/', {'groups': ['nursery', 'jss'], 'arms': ['A']}, format='json')
        ClassLevel.objects.create(name='Primary 1')
        self.assertEqual(names(), ['Nursery 1', 'Nursery 2', 'Primary 1', 'JSS1', 'JSS2', 'JSS3'])

    def test_admin_can_reorder(self):
        a, b, c = (ClassLevel.objects.create(name=n) for n in ('Year 1', 'Year 2', 'Year 3'))
        response = self.api.post(REORDER, {'ids': [str(c.pk), str(a.pk), str(b.pk)]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual([row['name'] for row in response.data], ['Year 3', 'Year 1', 'Year 2'])
        self.assertEqual(names(), ['Year 3', 'Year 1', 'Year 2'])

    def test_reorder_must_list_every_class_once(self):
        a, b = ClassLevel.objects.create(name='JSS1'), ClassLevel.objects.create(name='JSS2')
        for ids in ([str(a.pk)], [str(a.pk), str(a.pk)], [str(a.pk), str(b.pk), 'nope']):
            response = self.api.post(REORDER, {'ids': ids}, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, ids)
        self.assertEqual(names(), ['JSS1', 'JSS2'])

    def test_reorder_is_admin_only(self):
        teacher = User.objects.create_user(email='order-teacher@example.com', password='x')
        SchoolMembership.objects.create(user=teacher, role=SchoolMembership.Role.TEACHER)
        self.api.force_authenticate(user=teacher)
        self.assertEqual(self.api.post(REORDER, {'ids': []}, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_rollover_moves_jss3_up_to_ss1_not_back_to_nursery(self):
        for name in ('JSS3', 'Nursery 1', 'SS1', 'Primary 6'):
            ClassLevel.objects.create(name=name)
        by_name = {level.name: str(level.pk) for level in ClassLevel.objects.all()}
        name_of = {v: k for k, v in by_name.items()}
        moves = {name_of[src]: name_of.get(dst) for src, dst in suggested_next_class().items()}
        self.assertEqual(moves, {'Nursery 1': 'Primary 6', 'Primary 6': 'JSS3', 'JSS3': 'SS1', 'SS1': None})
