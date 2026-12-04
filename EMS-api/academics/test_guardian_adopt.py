"""Redeeming a linking code takes over the contact the school holds, and guardian email."""

from datetime import date

from django.contrib.auth import get_user_model
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Guardian, Student, StudentGuardianLink
from academics.student_import import import_students
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
REDEEM_URL = '/api/academics/linking-codes/redeem/'


class GuardianAdoptTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.parent = User.objects.create_user(email='mum@example.com', password='x')
        SchoolMembership.objects.create(user=self.parent, role=SchoolMembership.Role.PARENT)
        self.admin = User.objects.create_user(email='admin-adopt@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)

    def _student(self, number, contact=None):
        student = Student.objects.create_with_linking_code(
            first_name='Ada', last_name=f'Obi{number}', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=f'ADM-{number}', admission_date=date(2026, 9, 1),
        )
        if contact:
            guardian = contact if isinstance(contact, Guardian) else Guardian.objects.create(**contact)
            StudentGuardianLink.objects.create(student=student, guardian=guardian, is_primary_contact=True)
        return student

    def _redeem(self, student, relationship='guardian'):
        code = student.linking_codes.filter(is_used=False).first().code
        self.api.force_authenticate(user=self.parent)
        response = self.api.post(REDEEM_URL, {'code': code, 'relationship_to_student': relationship}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_parent_takes_over_the_imported_contact(self):
        student = self._student(1, {'full_name': 'Ngozi Obi', 'phone_number': '08031234567', 'email': 'ngozi@example.com'})
        contact = student.guardian_links.get().guardian
        self._redeem(student, 'father')
        guardians = Guardian.objects.filter(student_links__student=student)
        self.assertEqual(guardians.count(), 1)
        guardian = guardians.get()
        self.assertEqual(guardian.pk, contact.pk)
        self.assertEqual(guardian.user, self.parent)
        self.assertEqual(guardian.phone_number, '08031234567')
        self.assertEqual(guardian.email, 'ngozi@example.com')
        self.assertTrue(student.guardian_links.get().is_primary_contact)

    def test_sibling_contact_merges_into_the_parent(self):
        first = self._student(1, {'full_name': 'Ngozi Obi', 'phone_number': '08031234567'})
        second = self._student(2, {'full_name': 'Ngozi Obi', 'phone_number': '08031234567', 'email': 'ngozi@example.com'})
        self._redeem(first)
        self._redeem(second)
        self.assertEqual(Guardian.objects.count(), 1)
        guardian = Guardian.objects.get()
        self.assertEqual(guardian.user, self.parent)
        self.assertEqual(guardian.email, 'ngozi@example.com')  # filled from the sibling's contact
        self.assertEqual(
            set(guardian.student_links.values_list('student_id', flat=True)), {first.pk, second.pk},
        )

    def test_no_contact_creates_a_guardian(self):
        student = self._student(1)
        self._redeem(student, 'mother')
        guardian = Guardian.objects.get(user=self.parent)
        self.assertEqual(guardian.relationship_to_student, 'mother')
        self.assertTrue(StudentGuardianLink.objects.filter(student=student, guardian=guardian).exists())

    def test_shared_contact_only_passes_on_the_redeemed_student(self):
        shared = Guardian.objects.create(full_name='Ngozi Obi', phone_number='08031234567')
        first = self._student(1, shared)
        second = self._student(2, shared)
        self._redeem(first)
        guardian = Guardian.objects.get(user=self.parent)
        self.assertNotEqual(guardian.pk, shared.pk)
        self.assertEqual(guardian.phone_number, '08031234567')
        self.assertEqual(list(guardian.student_links.values_list('student_id', flat=True)), [first.pk])
        # The other child stays with the school's contact until its own code is redeemed.
        self.assertEqual(list(shared.student_links.values_list('student_id', flat=True)), [second.pk])

    def test_import_saves_guardian_email(self):
        data = (
            'first_name,last_name,admission_number,date_of_birth,gender,guardian_name,parent_email\n'
            'Ada,Obi,ADM-9,2014-01-01,female,Ngozi Obi,Ngozi@Example.com\n'
            'Bad,Mail,ADM-10,2014-01-01,male,Someone,not-an-email\n'
        ).encode()
        preview = import_students(data=data)
        self.assertEqual(preview['rows'][0]['errors'], [])
        self.assertIn('not a valid email', ' '.join(preview['rows'][1]['errors']))
        import_students(data=data, dry_run=False, skip_invalid=True)
        guardian = Guardian.objects.get(student_links__student__admission_number='ADM-9')
        self.assertEqual(guardian.email, 'ngozi@example.com')

    def test_contact_api_accepts_email(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.post('/api/academics/guardians/', {'email': 'dad@example.com'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['email'], 'dad@example.com')
        response = self.api.post('/api/academics/guardians/', {'email': 'nope'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.api.post(
            '/api/academics/students/',
            {
                'first_name': 'Tunde', 'last_name': 'Obi', 'date_of_birth': '2014-01-01', 'gender': 'male',
                'admission_number': 'ADM-77', 'admission_date': '2026-09-01',
                'guardian': {'email': 'Mum@Example.com'},
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(Guardian.objects.get(student_links__student__admission_number='ADM-77').email, 'mum@example.com')
