"""PostHog events from sign-up: staff_invite_accepted, parent_signed_up, students_linked."""

from datetime import date

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import Student
from config import analytics
from config.analytics_testing import AnalyticsCaptureMixin
from memberships.models import SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()
ACCEPT_URL = '/api/memberships/invites/accept/'
SIGNUP_URL = '/api/memberships/parents/signup/'
CONFIRM_URL = '/api/memberships/parents/signup/confirm/'
REDEEM_URL = '/api/academics/linking-codes/redeem/'
PASSWORD = 'A-reasonably-long-pass-123'


class SignupEventTests(AnalyticsCaptureMixin, TenantTestCase):
    """A new account hasn't been asked about analytics yet, so its events carry no id."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.admin = User.objects.create_user(email='head@example.com', password='pass12345')
        SchoolMembership.objects.create(
            user=self.admin, role=SchoolMembership.Role.ADMIN, is_active=True,
        )

    def _student(self, first, number):
        return Student.objects.create_with_linking_code(
            first_name=first, last_name='Obi', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number=f'ADM-{number}',
            admission_date=date(2026, 9, 1),
        )

    def _code(self, student):
        return student.linking_codes.filter(is_used=False).first().code

    def _token(self):
        line = next(r for r in mail.outbox[-1].body.splitlines() if 'token=' in r)
        return line.split('token=', 1)[1].strip()

    def test_staff_invite_accepted(self):
        invite = StaffInvite.objects.create(
            email='new.staff@example.com', role=StaffInvite.Role.TEACHER, invited_by=self.admin,
        )
        with self.committed():
            response = self.api.post(
                ACCEPT_URL, {'token': invite.token, 'password': PASSWORD}, format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        user = User.objects.get(email='new.staff@example.com')
        self.assert_event(
            'staff_invite_accepted', distinct_id=analytics.SCHOOL, properties={'role': 'teacher'},
        )

    def test_rejected_invite_sends_nothing(self):
        with self.committed():
            response = self.api.post(
                ACCEPT_URL, {'token': 'not-a-token', 'password': PASSWORD}, format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.sdk.capture.assert_not_called()

    def test_parent_signed_up_with_codes_links_students(self):
        ada, tunde = self._student('Ada', 1), self._student('Tunde', 2)
        response = self.api.post(
            SIGNUP_URL,
            {'email': 'mum@example.com', 'codes': [self._code(ada), self._code(tunde), 'ZZZZZZZZ']},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        with self.committed():
            response = self.api.post(
                CONFIRM_URL, {'token': self._token(), 'password': PASSWORD}, format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        parent = User.objects.get(email='mum@example.com')
        self.assert_event(
            'parent_signed_up',
            distinct_id=analytics.SCHOOL,
            properties={'linked_count': 2, 'role': 'parent'},
        )
        self.assert_event(
            'students_linked', distinct_id=analytics.SCHOOL, properties={'count': 2, 'role': 'parent'},
        )

    def test_parent_signed_up_without_codes_links_nothing(self):
        self.api.post(SIGNUP_URL, {'email': 'dad@example.com'}, format='json')
        with self.committed():
            self.api.post(CONFIRM_URL, {'token': self._token(), 'password': PASSWORD}, format='json')
        parent = User.objects.get(email='dad@example.com')
        self.assert_event(
            'parent_signed_up',
            distinct_id=analytics.SCHOOL,
            properties={'linked_count': 0, 'role': 'parent'},
        )
        self.assert_not_sent('students_linked')

    def test_one_code_redeemed_from_the_parent_dashboard(self):
        ada = self._student('Ada', 1)
        parent = User.objects.create_user(email='mum@example.com', password=PASSWORD)
        SchoolMembership.objects.create(user=parent, role=SchoolMembership.Role.PARENT)
        self.accept_analytics(parent)
        self.api.force_authenticate(user=parent)
        with self.committed():
            response = self.api.post(REDEEM_URL, {'code': self._code(ada)}, format='json')
        self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED), response.data)
        sent = self.assert_event(
            'students_linked', distinct_id=parent.pk, properties={'count': 1, 'role': 'parent'},
        )
        # No child data (D8).
        self.assertNotIn('Ada', str(sent))
