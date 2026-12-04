"""Parent signup from an invite link: the codes ride in the token and link children on confirm."""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Guardian, Student, StudentGuardianLink
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
SIGNUP_URL = '/api/memberships/parents/signup/'
CONFIRM_URL = '/api/memberships/parents/signup/confirm/'
REDEEM_URL = '/api/academics/linking-codes/redeem/'


def _token():
    line = next(r for r in mail.outbox[-1].body.splitlines() if 'token=' in r)
    return line.split('token=', 1)[1].strip()


class ParentSignupCodesTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.ada = self._student('Ada', 1)
        self.tunde = self._student('Tunde', 2)

    def _student(self, first, number):
        return Student.objects.create_with_linking_code(
            first_name=first, last_name='Obi', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=f'ADM-{number}', admission_date=date(2026, 9, 1),
        )

    def _code(self, student):
        return student.linking_codes.filter(is_used=False).first().code

    def _signup_and_confirm(self, codes, email='mum@example.com'):
        response = self.api.post(SIGNUP_URL, {'email': email, 'codes': codes}, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        return self.api.post(CONFIRM_URL, {'token': _token(), 'password': 'Parent-Pass-77'}, format='json')

    def test_confirm_links_every_child(self):
        # Dashes and lower case, as typed off a printed slip.
        code = self._code(self.ada)
        typed = f'{code[:4].lower()}-{code[4:].lower()}'
        response = self._signup_and_confirm([typed, self._code(self.tunde)])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual({c['name'] for c in response.data['linked']}, {'Ada Obi', 'Tunde Obi'})
        self.assertEqual(response.data['not_linked'], [])
        guardian = Guardian.objects.get(user__email='mum@example.com')
        self.assertEqual(
            set(StudentGuardianLink.objects.filter(guardian=guardian).values_list('student_id', flat=True)),
            {self.ada.pk, self.tunde.pk},
        )

    def test_codes_may_be_a_comma_string(self):
        response = self._signup_and_confirm(f'{self._code(self.ada)},{self._code(self.tunde)}')
        self.assertEqual(len(response.data['linked']), 2)

    def test_bad_code_does_not_block_the_account(self):
        used = self._code(self.tunde)
        other = User.objects.create_user(email='dad@example.com', password='x')
        SchoolMembership.objects.create(user=other, role=SchoolMembership.Role.PARENT)
        self.tunde.linking_codes.get(code=used).redeem_for_parent(other)

        response = self._signup_and_confirm([self._code(self.ada), used, 'ZZZZZZZZ'])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual([c['name'] for c in response.data['linked']], ['Ada Obi'])
        self.assertEqual({c['code'] for c in response.data['not_linked']}, {used, 'ZZZZZZZZ'})
        reasons = {c['reason'] for c in response.data['not_linked']}
        self.assertEqual(reasons, {'Invalid or already used linking code.'})
        self.assertTrue(SchoolMembership.objects.filter(user__email='mum@example.com').exists())

    def test_expired_code_is_not_linked(self):
        code = self.ada.linking_codes.get(is_used=False)
        code.expires_at = timezone.now() - timedelta(days=1)
        code.save(update_fields=['expires_at'])
        response = self._signup_and_confirm([code.code])
        self.assertEqual(response.data['linked'], [])
        self.assertEqual(len(response.data['not_linked']), 1)

    def test_signup_rejects_malformed_codes(self):
        for codes in (['short'], ['ABCD-EFG!'], [f'AAAA{i:04d}' for i in range(11)], {'a': 1}):
            response = self.api.post(SIGNUP_URL, {'email': 'mum@example.com', 'codes': codes}, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, codes)
            cache.clear()  # the endpoint is throttled
        self.assertEqual(len(mail.outbox), 0)

    def test_signup_without_codes_still_works(self):
        response = self._signup_and_confirm([])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['linked'], [])

    def test_existing_member_gets_login_link_with_codes(self):
        user = User.objects.create_user(email='mum@example.com', password='x')
        SchoolMembership.objects.create(user=user, role=SchoolMembership.Role.PARENT)
        code = self._code(self.ada)
        response = self.api.post(SIGNUP_URL, {'email': 'mum@example.com', 'codes': [code]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn(f'/login?codes={code}', mail.outbox[-1].body)
        # Nothing was redeemed: the parent links the child after signing in.
        self.assertFalse(self.ada.linking_codes.filter(is_used=True).exists())

    def test_redeem_accepts_dashed_code_and_returns_student_name(self):
        user = User.objects.create_user(email='mum@example.com', password='x')
        SchoolMembership.objects.create(user=user, role=SchoolMembership.Role.PARENT)
        self.api.force_authenticate(user=user)
        code = self._code(self.ada)
        response = self.api.post(REDEEM_URL, {'code': f'{code[:4]}-{code[4:]}'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['student_name'], 'Ada Obi')
