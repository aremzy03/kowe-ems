"""Erasing an account: on request, and after six months in no school."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework import status

from academics.models import Guardian, StudentGuardianLink
from accounts.erasure import clean_up_accounts
from finance.tests import FinanceInvoicingTestCase
from memberships.models import MembershipAuditLog, SchoolMembership, StaffInvite

User = get_user_model()
URL = '/api/auth/delete-account/'


class DeleteAccountTests(FinanceInvoicingTestCase):
    def post(self, user, password='pass12345', **body):
        self.api.force_authenticate(user=user)
        return self.api.post(URL, {'password': password, **body}, format='json')

    def test_parent_deletes_their_account(self):
        User.objects.filter(pk=self.parent.pk).update(first_name='Mum', last_name='Ade')
        self.parent.refresh_from_db()
        self.parent.record_analytics_consent(True, 'v1')
        response = self.post(self.parent)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        gone = User.objects.get(pk=self.parent.pk)
        self.assertNotIn('parent-inv', gone.email)
        self.assertEqual((gone.first_name, gone.last_name, gone.is_active), ('', '', False))
        self.assertFalse(gone.has_usable_password())
        self.assertEqual(gone.get_full_name(), 'Deleted account')
        self.assertFalse(gone.analytics_consent_records.exists())
        self.assertFalse(SchoolMembership.objects.filter(user=gone).exists())
        # The school's contact for the child stays, with no account.
        self.assertTrue(StudentGuardianLink.objects.filter(
            student=self.students[0], guardian__user__isnull=True).exists())
        self.assertFalse(Guardian.objects.filter(user=gone).exists())
        self.assertEqual(mail.outbox[-1].to, ['parent-inv@example.com'])
        # The school hears that a parent left, not who.
        self.assertEqual(MembershipAuditLog.objects.get(action='account_deleted').details, {'role': 'parent'})
        # The address can sign up again.
        User.objects.create_user(email='parent-inv@example.com', password='x')

    def test_wrong_password_and_code_are_refused(self):
        self.assertEqual(self.post(self.parent, password='nope').status_code, 400)
        TOTPDevice.objects.create(user=self.parent, name='default', confirmed=True)
        self.assertIn('totp_code', self.post(self.parent).data)
        with mock.patch.object(TOTPDevice, 'verify_token', return_value=True):
            self.assertEqual(self.post(self.parent, totp_code='123456').status_code, 200)
        self.assertFalse(TOTPDevice.objects.filter(user=self.parent).exists())

    def test_staff_and_operators_are_refused(self):
        SchoolMembership.objects.filter(user=self.teacher).update(is_active=False)
        User.objects.filter(pk=self.other_parent.pk).update(is_platform_admin=True)
        self.other_parent.refresh_from_db()
        with mock.patch.object(TOTPDevice, 'verify_token', return_value=True):
            for user in (self.admin, self.bursar, self.teacher, self.other_parent):
                response = self.post(user, totp_code='123456')
                self.assertEqual(response.status_code, 400, user.email)
                user.refresh_from_db()
                self.assertIsNone(user.erased_at)
                self.assertTrue(SchoolMembership.objects.filter(user=user).exists())
        self.assertIn('Ask a school admin', self.post(self.teacher).data['detail'])


class DeleteStaffTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        User.objects.filter(pk=self.teacher.pk).update(first_name='Ada', last_name='Obi')
        self.member = SchoolMembership.objects.get(user=self.teacher)
        self.email = self.teacher.email

    def delete(self, member=None, by=None):
        self.api.force_authenticate(user=by or self.admin)
        return self.api.post(f'/api/memberships/members/{(member or self.member).pk}/delete-account/')

    def test_admin_deletes_someone_who_left(self):
        response = self.delete()
        self.assertEqual(response.status_code, 400)
        self.assertIn('Deactivate', response.data['detail'])
        SchoolMembership.objects.filter(pk=self.member.pk).update(is_active=False)
        StaffInvite.objects.create(email=self.email, role='teacher')

        response = self.delete()
        self.assertEqual((response.status_code, response.data), (200, {'account_deleted': True}))
        self.assertFalse(SchoolMembership.objects.filter(pk=self.member.pk).exists())
        self.assertFalse(StaffInvite.objects.exists())
        self.teacher.refresh_from_db()
        self.assertTrue(self.teacher.email.endswith('@deleted.invalid'))
        # The name stays in the school's history for two years.
        self.assertEqual(self.teacher.first_name, 'Ada')
        self.assertEqual(mail.outbox[-1].to, [self.email])
        self.assertIn('by an admin at Test School', mail.outbox[-1].body)
        entry = MembershipAuditLog.objects.get(action='account_deleted')
        self.assertEqual((entry.actor, entry.details['name']), (self.admin, 'Ada Obi'))
        clean_up_accounts(now=timezone.now() + timedelta(days=731))
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.first_name, '')

    def test_account_another_part_of_kowe_uses_is_kept(self):
        SchoolMembership.objects.filter(pk=self.member.pk).update(is_active=False)
        User.objects.filter(pk=self.teacher.pk).update(is_platform_admin=True)
        self.assertEqual(self.delete().data, {'account_deleted': False})
        self.assertFalse(SchoolMembership.objects.filter(pk=self.member.pk).exists())
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.email, self.email)

    def test_only_admins_and_only_staff(self):
        SchoolMembership.objects.filter(pk=self.member.pk).update(is_active=False)
        for user in (self.bursar, self.parent):
            self.assertEqual(self.delete(by=user).status_code, 403)
        parent = SchoolMembership.objects.get(user=self.parent)
        SchoolMembership.objects.filter(pk=parent.pk).update(is_active=False)
        self.assertEqual(self.delete(parent).status_code, 400)
        self.assertTrue(SchoolMembership.objects.filter(pk=self.member.pk).exists())


class UnlinkedAccountTests(FinanceInvoicingTestCase):
    def test_six_months_in_no_school(self):
        now = timezone.now()
        operator = User.objects.create_user(
            email='ops-er@example.com', password='x', is_platform_admin=True)
        # Former staff stay until an admin deletes them; a parent does not.
        SchoolMembership.objects.filter(user__in=[self.teacher, self.parent]).update(is_active=False)
        SchoolMembership.objects.filter(user=self.other_parent).delete()

        self.assertEqual(clean_up_accounts(now=now)['accounts'], 0)
        self.parent.refresh_from_db()
        self.assertEqual(self.parent.unlinked_since, now)

        # Joining again stops the clock.
        SchoolMembership.objects.create(user=self.other_parent, role='parent')
        clean_up_accounts(now=now + timedelta(days=100))
        self.other_parent.refresh_from_db()
        self.assertIsNone(self.other_parent.unlinked_since)

        self.assertEqual(clean_up_accounts(now=now + timedelta(days=182))['accounts'], 0)
        later = now + timedelta(days=184)
        self.assertEqual(clean_up_accounts(now=later, dry_run=True)['accounts'], 1)
        self.parent.refresh_from_db()
        self.assertIsNone(self.parent.erased_at)
        self.assertEqual(clean_up_accounts(now=later)['accounts'], 1)
        self.parent.refresh_from_db()
        self.assertTrue(self.parent.email.endswith('@deleted.invalid'))
        clean_up_accounts(now=now + timedelta(days=2000))
        for user in (operator, self.admin, self.teacher, self.other_parent):
            user.refresh_from_db()
            self.assertIsNone(user.erased_at, user.email)

    def test_an_unreadable_school_stops_the_step(self):
        SchoolMembership.objects.all().delete()
        with mock.patch('accounts.erasure.schema_exists', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                clean_up_accounts()
        self.assertFalse(User.objects.filter(unlinked_since__isnull=False).exists())
