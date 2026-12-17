"""
Platform tenant management: provisioning validation, detail, edit, admin invites.

Schema creation itself cannot run inside this SQLite TenantTestCase (it cannot
create a second schema inside the test transaction), so the provisioning flow
test turns ``auto_create_schema`` off. Real schema creation was checked
against Postgres separately.
"""

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from memberships.models import SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()

TENANTS_URL = '/api/platform/tenants/'


class _Base(TenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.school_name = 'Managed School'
        return tenant

    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        self.operator = User.objects.create_user(
            email='ops-tm@example.com', password='pass12345', is_platform_admin=True,
        )
        self.admin = User.objects.create_user(email='admin-tm@example.com', password='pass12345')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.public = APIClient()
        self.public.force_authenticate(user=self.operator)

    def tearDown(self):
        connection.set_tenant(self.tenant)
        super().tearDown()

    def _url(self, suffix=''):
        return f'{TENANTS_URL}{self.tenant.pk}/{suffix}'


class ProvisionValidationTests(_Base):
    def _post(self, **body):
        payload = {'school_name': 'New School', 'slug': 'new-school', 'admin_email': 'head@new.example'}
        payload.update(body)
        response = self.public.post(TENANTS_URL, payload, format='json')
        connection.set_tenant(self.tenant)
        return response

    def test_rejects_bad_reserved_and_taken_slugs(self):
        for slug in ('A', 'ab', '9school', 'bad_slug', 'ends-', 'two--dash', 'platform', 'api', 'staging', 'ops', 'traefik'):
            response = self._post(slug=slug)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, slug)
            self.assertIn('slug', response.data, slug)
        taken = self.tenant.schema_name.replace('_', '-')
        if len(taken) >= 3:
            response = self._post(slug=taken)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_requires_school_name_and_admin_email(self):
        self.assertEqual(self._post(school_name='').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._post(admin_email='nope').status_code, status.HTTP_400_BAD_REQUEST)

    @override_settings(TENANT_ROOT_DOMAIN='schools.example')
    def test_provision_creates_domain_and_emails_admin_invite(self):
        from platform_admin.models import Domain, Tenant

        # Skip real schema creation (not possible inside this SQLite test
        # transaction); the Tenant and Domain rows are still written.
        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.services._send_admin_invite', return_value=(None, True),
        ) as invite:
            response = self._post(slug='green-field')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(response.data['invite_sent'])
        self.assertEqual(response.data['primary_domain'], 'green-field.schools.example')
        self.assertTrue(Domain.objects.filter(domain='green-field.schools.example').exists())
        invite.assert_called_once()
        self.assertEqual(invite.call_args.kwargs['email'], 'head@new.example')

    def test_school_staff_cannot_provision(self):
        school = APIClient()
        set_tenant_slug(school, self.tenant)
        school.force_authenticate(user=self.admin)
        response = school.post(
            TENANTS_URL,
            {'school_name': 'X', 'slug': 'xschool', 'admin_email': 'a@x.example'},
            format='json',
        )
        connection.set_tenant(self.tenant)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))


class CreatedViaTests(_Base):
    """Self-serve signup playbook, Prompt 1: shared create_school core."""

    @override_settings(TENANT_ROOT_DOMAIN='schools.example')
    def test_platform_provision_records_platform_source(self):
        from platform_admin.models import PlatformAuditLog, Tenant

        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.services._send_admin_invite', return_value=(None, True),
        ):
            response = self.public.post(
                TENANTS_URL,
                {'school_name': 'Plat School', 'slug': 'plat-school', 'admin_email': 'h@plat.example'},
                format='json',
            )
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['created_via'], 'platform')
        entry = PlatformAuditLog.objects.get(action='provisioned', schema_name='plat_school')
        self.assertEqual(entry.details['source'], 'platform')
        self.assertEqual(entry.details['admin_email'], 'h@plat.example')

    @override_settings(TENANT_ROOT_DOMAIN='schools.example')
    def test_create_school_self_serve_stores_source_and_audits_it(self):
        from platform_admin.models import Domain, PlatformAuditLog, Tenant
        from platform_admin.services import create_school

        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.services._send_admin_invite',
        ) as invite, mock.patch(
            'platform_admin.services.analytics.capture_actor_on_commit',
        ) as capture:
            connection.set_schema_to_public()
            tenant = create_school(
                school_name='  Owner School ', slug='Owner-School', actor=self.admin,
                created_via=Tenant.CreatedVia.SELF_SERVE,
            )
        connection.set_tenant(self.tenant)
        invite.assert_not_called()
        tenant.refresh_from_db()
        self.assertEqual(tenant.school_name, 'Owner School')
        self.assertEqual(tenant.schema_name, 'owner_school')
        self.assertEqual(tenant.created_via, 'self_serve')
        self.assertTrue(Domain.objects.filter(domain='owner-school.schools.example', is_primary=True).exists())
        entry = PlatformAuditLog.objects.get(action='provisioned', tenant=tenant)
        self.assertEqual(entry.details['source'], 'self_serve')
        self.assertEqual(entry.actor_email, 'admin-tm@example.com')
        self.assertEqual(capture.call_args.kwargs['properties'], {'slug': 'owner-school', 'source': 'self_serve'})

    def test_create_school_rejects_unknown_source(self):
        from platform_admin.services import create_school

        with self.assertRaises(ValueError):
            create_school(school_name='X School', slug='x-school', actor=None, created_via='magic')

    def test_list_filters_by_created_via(self):
        from platform_admin.models import Tenant

        self.assertEqual(self.tenant.created_via, 'platform')
        connection.set_schema_to_public()
        with mock.patch.object(Tenant, 'auto_create_schema', False):
            Tenant.objects.create(
                schema_name='selfserve_one', school_name='Self One',
                created_via=Tenant.CreatedVia.SELF_SERVE,
            )
        connection.set_tenant(self.tenant)

        def names(query):
            response = self.public.get(f'{TENANTS_URL}{query}')
            connection.set_tenant(self.tenant)
            self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
            return {row['school_name']: row['created_via'] for row in response.data['results']}

        self.assertEqual(names('?created_via=self_serve'), {'Self One': 'self_serve'})
        platform = names('?created_via=platform')
        self.assertIn('Managed School', platform)
        self.assertNotIn('Self One', platform)
        self.assertEqual(len(names('')), len(platform) + 1)
        bad = self.public.get(f'{TENANTS_URL}?created_via=nope')
        connection.set_tenant(self.tenant)
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)


class TenantDetailTests(_Base):
    def test_detail_shows_members_admins_and_account(self):
        response = self.public.get(self._url())
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['school_name'], 'Managed School')
        self.assertEqual(response.data['members'].get('admin'), 1)
        self.assertEqual(response.data['admins'][0]['email'], 'admin-tm@example.com')
        self.assertIsNone(response.data['payment_account'])
        self.assertEqual(response.data['revenue']['transaction_count'], 0)

    def test_unknown_tenant_is_404(self):
        import uuid

        response = self.public.get(f'{TENANTS_URL}{uuid.uuid4()}/')
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_edit_name_and_deactivate(self):
        response = self.public.patch(
            self._url(), {'school_name': 'Renamed School', 'is_active': False}, format='json',
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.school_name, 'Renamed School')
        self.assertFalse(self.tenant.is_active)
        blank = self.public.patch(self._url(), {'school_name': '  '}, format='json')
        connection.set_tenant(self.tenant)
        self.assertEqual(blank.status_code, status.HTTP_400_BAD_REQUEST)


class TenantAdminInviteTests(_Base):
    def test_operator_can_invite_another_admin(self):
        response = self.public.post(
            self._url('admin-invites/'), {'email': 'second-admin@example.com'}, format='json',
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertTrue(response.data['invite_sent'])
        invite = StaffInvite.objects.get(email='second-admin@example.com')
        self.assertEqual(invite.role, StaffInvite.Role.ADMIN)
        self.assertEqual(invite.invited_by, self.operator)
        self.assertEqual(mail.outbox[-1].to, ['second-admin@example.com'])
        detail = self.public.get(self._url())
        connection.set_tenant(self.tenant)
        self.assertEqual(
            [row['email'] for row in detail.data['pending_admin_invites']],
            ['second-admin@example.com'],
        )

    def test_existing_active_member_cannot_be_reinvited(self):
        response = self.public.post(
            self._url('admin-invites/'), {'email': 'admin-tm@example.com'}, format='json',
        )
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class _DangerBase(_Base):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)
        self.slug = self.tenant.domains.get(is_primary=True).domain.split('.')[0]

    def _post(self, suffix, **body):
        response = self.public.post(self._url(suffix), body, format='json')
        connection.set_tenant(self.tenant)
        return response


class ChangeAddressTests(_DangerBase):
    def _change(self, **body):
        payload = {
            'new_slug': 'fresh-name',
            'confirm_slug': self.slug,
            'password': 'pass12345',
        }
        payload.update(body)
        return self._post('change-address/', **payload)

    def test_requires_typed_address_and_password(self):
        from platform_admin.models import Domain

        wrong_confirm = self._change(confirm_slug='not-it')
        self.assertEqual(wrong_confirm.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirm_slug', wrong_confirm.data)
        wrong_password = self._change(password='nope')
        self.assertEqual(wrong_password.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', wrong_password.data)
        self.assertFalse(Domain.objects.filter(domain__startswith='fresh-name.').exists())

    def test_requires_totp_when_operator_has_device(self):
        from django_otp.plugins.otp_totp.models import TOTPDevice

        TOTPDevice.objects.create(user=self.operator, name='t', confirmed=True)
        missing = self._change()
        self.assertIn('totp_code', missing.data)
        with mock.patch.object(TOTPDevice, 'verify_token', return_value=False):
            self.assertIn('totp_code', self._change(totp_code='000000').data)
        with mock.patch.object(TOTPDevice, 'verify_token', return_value=True):
            ok = self._change(totp_code='123456')
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.data)

    def test_moves_primary_keeps_alias_audits_and_emails_admins(self):
        from platform_admin.models import Domain, PlatformAuditLog

        old = self.tenant.domains.get(is_primary=True).domain
        response = self._change()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['primary_domain'], 'fresh-name.localhost')
        self.assertTrue(Domain.objects.filter(domain=old, tenant=self.tenant, is_primary=False).exists())
        self.assertEqual(
            PlatformAuditLog.objects.get(action='address_changed').details['to_address'],
            'fresh-name.localhost',
        )
        self.assertEqual(response.data['history'][0]['action'], 'address_changed')
        self.assertIn('admin-tm@example.com', mail.outbox[-1].to)
        self.assertIn('fresh-name', mail.outbox[-1].body)

    def test_can_drop_old_address(self):
        from platform_admin.models import Domain

        old = self.tenant.domains.get(is_primary=True).domain
        response = self._change(keep_old_address=False)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(Domain.objects.filter(domain=old).exists())

    def test_rejects_reserved_and_same_address(self):
        self.assertIn('slug', self._change(new_slug='platform').data)
        self.assertEqual(self._change().status_code, status.HTTP_200_OK)
        again = self._change(confirm_slug='fresh-name')
        self.assertIn('new_slug', again.data)

    def test_wrong_passwords_lock_the_account(self):
        with override_settings(LOGIN_MAX_FAILURES=2):
            self._change(password='x1')
            self._change(password='x2')
            locked = self._change()  # correct password, but locked now
        self.assertIn('Too many failed attempts', str(locked.data))


class DeleteTenantTests(_DangerBase):
    def _delete(self, **body):
        payload = {'confirm_slug': self.slug, 'password': 'pass12345'}
        payload.update(body)
        return self._post('delete/', **payload)

    def _deactivate(self):
        self.tenant.is_active = False
        self.tenant.save(update_fields=['is_active'])

    def test_active_school_cannot_be_deleted(self):
        from platform_admin.models import Tenant

        with mock.patch.object(Tenant, 'delete') as delete:
            response = self._delete()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Deactivate', str(response.data))
        delete.assert_not_called()

    def test_school_with_payment_records_cannot_be_deleted(self):
        from decimal import Decimal

        from django.utils import timezone

        from platform_admin.models import PlatformTransactionLog, Tenant

        self._deactivate()
        PlatformTransactionLog.objects.create(
            tenant=self.tenant, payment_reference='pay_x', gross_amount=Decimal('10'),
            commission_amount=Decimal('1'), net_to_school=Decimal('9'), timestamp=timezone.now(),
        )
        with mock.patch.object(Tenant, 'delete') as delete:
            response = self._delete()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('payment records', str(response.data))
        delete.assert_not_called()

    def test_requires_typed_address_and_password(self):
        from platform_admin.models import Tenant

        self._deactivate()
        with mock.patch.object(Tenant, 'delete') as delete:
            self.assertIn('confirm_slug', self._delete(confirm_slug='nope').data)
            self.assertIn('password', self._delete(password='nope').data)
        delete.assert_not_called()

    def test_verified_delete_drops_schema_and_is_audited(self):
        from platform_admin.models import PlatformAuditLog, Tenant

        self._deactivate()
        detail = self.public.get(self._url())
        connection.set_tenant(self.tenant)
        self.assertTrue(detail.data['can_delete'])
        with mock.patch.object(Tenant, 'delete') as delete:
            response = self._delete()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        delete.assert_called_once_with(force_drop=True)
        entry = PlatformAuditLog.objects.get(action='deleted')
        self.assertEqual(entry.schema_name, self.tenant.schema_name)
        self.assertEqual(entry.actor_email, 'ops-tm@example.com')


class StateTests(_Base):
    """EMS-School-Name-Search-Playbook.md, Prompt 2 (D5): the platform sets a school's state."""

    @override_settings(TENANT_ROOT_DOMAIN='schools.example')
    def test_create_stores_an_optional_state(self):
        from platform_admin.models import Tenant

        with mock.patch.object(Tenant, 'auto_create_schema', False), mock.patch(
            'platform_admin.services._send_admin_invite', return_value=(None, True),
        ):
            bad = self.public.post(
                TENANTS_URL,
                {'school_name': 'Bad State', 'slug': 'bad-state', 'admin_email': 'h@b.example', 'state': 'Wakanda'},
                format='json',
            )
            good = self.public.post(
                TENANTS_URL,
                {'school_name': 'Kano School', 'slug': 'kano-school', 'admin_email': 'h@k.example', 'state': 'Kano'},
                format='json',
            )
            none = self.public.post(
                TENANTS_URL,
                {'school_name': 'No State', 'slug': 'no-state', 'admin_email': 'h@n.example'},
                format='json',
            )
        connection.set_tenant(self.tenant)
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('state', bad.data)
        self.assertFalse(Tenant.objects.filter(schema_name='bad_state').exists())
        self.assertEqual(good.status_code, status.HTTP_201_CREATED, good.data)
        self.assertEqual(good.data['state'], 'Kano')
        self.assertEqual(Tenant.objects.get(schema_name='kano_school').state, 'Kano')
        self.assertEqual(none.status_code, status.HTTP_201_CREATED, none.data)
        self.assertEqual(none.data['state'], '')

    def test_patch_sets_and_clears_the_state(self):
        response = self.public.patch(self._url(), {'state': 'Rivers'}, format='json')
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['state'], 'Rivers')
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.state, 'Rivers')

        response = self.public.patch(self._url(), {'state': 'Atlantis'}, format='json')
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('state', response.data)

        response = self.public.patch(self._url(), {'state': ''}, format='json')
        connection.set_tenant(self.tenant)
        self.assertEqual(response.data['state'], '')
