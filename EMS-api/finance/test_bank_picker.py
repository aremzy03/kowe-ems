"""Bank picker: Paystack bank list (cached) and account-name lookup."""

from unittest import mock

import requests

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_tenants.test.cases import TenantTestCase
from rest_framework import status
from rest_framework.test import APIClient

from finance.banks import BANKS_CACHE_KEY
from finance.models import SchoolPaymentAccount
from finance.tests import RESOLVE_FAILED, RESOLVE_OK, _response
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()

BANKS = '/api/finance/banks/'
LOOKUP = '/api/finance/payment-account/lookup/'

BANKS_PAGE_1 = {
    'status': True,
    'data': [
        {'name': 'Zenith Bank', 'code': '057', 'active': True, 'is_deleted': False},
        {'name': 'Access Bank', 'code': '044', 'active': True, 'is_deleted': False},
        {'name': 'Old Bank', 'code': '999', 'active': False, 'is_deleted': False},
    ],
    'meta': {'next': 'cursor-2'},
}
BANKS_PAGE_2 = {
    'status': True,
    'data': [
        {'name': 'Access Bank (Diamond)', 'code': '044', 'active': True, 'is_deleted': False},
        {'name': 'Gone Bank', 'code': '998', 'active': True, 'is_deleted': True},
        {'name': 'Kuda Bank', 'code': '50211', 'active': True, 'is_deleted': False},
    ],
    'meta': {'next': None},
}


class _Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        overrides = override_settings(PAYSTACK_SECRET_KEY='sk_test_dummy')
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.admin = self._user('admin-bank', SchoolMembership.Role.ADMIN)
        self.bursar = self._user('bursar-bank', SchoolMembership.Role.BURSAR)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        cache.clear()  # bank list and throttle counters
        self.addCleanup(cache.clear)

    def _user(self, prefix, role):
        user = User.objects.create_user(email=f'{prefix}@example.com', password='pass12345')
        SchoolMembership.objects.create(user=user, role=role, is_active=True)
        TOTPDevice.objects.create(user=user, name='test', confirmed=True)
        return user


class BankListTests(_Base):
    def test_lists_active_banks_once_each_sorted_and_cached(self):
        self.api.force_authenticate(user=self.admin)
        with mock.patch(
            'finance.paystack.requests.request',
            side_effect=[_response(BANKS_PAGE_1), _response(BANKS_PAGE_2)],
        ) as http:
            first = self.api.get(BANKS)
            again = self.api.get(BANKS)
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.assertEqual(
            first.data['results'],
            [
                {'code': '044', 'name': 'Access Bank'},
                {'code': '50211', 'name': 'Kuda Bank'},
                # A test key adds Paystack's uncapped test bank.
                {'code': '001', 'name': 'Paystack Test Bank (test mode)'},
                {'code': '057', 'name': 'Zenith Bank'},
            ],
        )
        self.assertEqual(again.data, first.data)
        # Two cursor pages on the first call, nothing on the second.
        self.assertEqual(http.call_count, 2)
        self.assertEqual(http.call_args_list[1].kwargs['params']['next'], 'cursor-2')

    def test_gateway_failure_is_502_and_not_cached(self):
        self.api.force_authenticate(user=self.admin)
        with mock.patch(
            'finance.paystack.requests.request',
            side_effect=[_response({'status': False, 'message': 'Down'}, 500)],
        ):
            response = self.api.get(BANKS)
        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertIsNone(cache.get(BANKS_CACHE_KEY))

    @override_settings(PAYSTACK_SECRET_KEY='sk_live_dummy')
    def test_live_key_has_no_test_bank(self):
        self.api.force_authenticate(user=self.admin)
        with mock.patch(
            'finance.paystack.requests.request',
            side_effect=[_response(BANKS_PAGE_1), _response(BANKS_PAGE_2)],
        ):
            response = self.api.get(BANKS)
        self.assertNotIn('001', [bank['code'] for bank in response.data['results']])

    def test_a_dropped_connection_is_retried_once(self):
        self.api.force_authenticate(user=self.admin)
        with mock.patch(
            'finance.paystack.requests.request',
            side_effect=[
                requests.ConnectionError('Temporary failure in name resolution'),
                _response(BANKS_PAGE_1),
                _response(BANKS_PAGE_2),
            ],
        ) as http:
            response = self.api.get(BANKS)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(http.call_count, 3)

    def test_bursar_cannot_list(self):
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(self.api.get(BANKS).status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(DEBUG=True, PAYSTACK_STUB_GATEWAY=True)
    def test_stub_mode_lists_fixed_banks(self):
        self.api.force_authenticate(user=self.admin)
        with mock.patch('finance.paystack.requests.request') as http:
            response = self.api.get(BANKS)
        http.assert_not_called()
        self.assertIn({'code': '058', 'name': 'Guaranty Trust Bank'}, response.data['results'])


class AccountLookupTests(_Base):
    def _lookup(self, user=None, **body):
        self.api.force_authenticate(user=user or self.admin)
        payload = {'bank_code': '057', 'account_number': '0000000000', **body}
        return self.api.post(LOOKUP, payload, format='json')

    def test_returns_the_bank_name_for_the_account(self):
        cache.set(BANKS_CACHE_KEY, [{'code': '057', 'name': 'Zenith Bank'}])
        with mock.patch(
            'finance.paystack.requests.request', return_value=_response(RESOLVE_OK),
        ) as http:
            response = self._lookup()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['account_name'], 'PAYSTACK TEST ACCOUNT')
        self.assertEqual(response.data['bank_name'], 'Zenith Bank')
        self.assertEqual(
            http.call_args.kwargs['params'], {'account_number': '0000000000', 'bank_code': '057'},
        )
        self.assertFalse(SchoolPaymentAccount.objects.exists())

    def test_unknown_account_is_a_field_error(self):
        with mock.patch(
            'finance.paystack.requests.request', return_value=_response(RESOLVE_FAILED, 422),
        ):
            response = self._lookup()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('account_number', response.data)

    def test_gateway_down_is_502(self):
        with mock.patch(
            'finance.paystack.requests.request',
            return_value=_response({'status': False, 'message': 'Oops'}, 503),
        ):
            self.assertEqual(self._lookup().status_code, status.HTTP_502_BAD_GATEWAY)

    def test_two_dropped_connections_are_502(self):
        with mock.patch(
            'finance.paystack.requests.request',
            side_effect=requests.ConnectionError('Temporary failure in name resolution'),
        ) as http:
            response = self._lookup()
        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(http.call_count, 2)

    def test_test_mode_daily_cap_is_not_account_not_found(self):
        capped = {
            'status': False,
            'message': 'Test mode daily limit of 3 live bank resolves exceeded.',
        }
        with mock.patch(
            'finance.paystack.requests.request', return_value=_response(capped, 429),
        ):
            response = self._lookup()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertNotIn('account_number', response.data)
        self.assertIn('Paystack Test Bank', response.data['detail'])

    @override_settings(PAYSTACK_SECRET_KEY='sk_live_dummy')
    def test_live_rate_limit_asks_to_wait(self):
        with mock.patch(
            'finance.paystack.requests.request',
            return_value=_response({'status': False, 'message': 'Too many'}, 429),
        ):
            response = self._lookup()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn('Try again in a few minutes', response.data['detail'])

    def test_needs_ten_digits_and_a_numeric_bank(self):
        with mock.patch('finance.paystack.requests.request') as http:
            short = self._lookup(account_number='12345')
            bad_bank = self._lookup(bank_code='ZEN')
        http.assert_not_called()
        self.assertIn('account_number', short.data)
        self.assertIn('bank_code', bad_bank.data)

    def test_refused_once_an_account_exists(self):
        SchoolPaymentAccount.objects.create(
            gateway=SchoolPaymentAccount.Gateway.PAYSTACK, subaccount_code='ACCT_x',
            bank_name='Zenith Bank', bank_code='057', account_name='X', is_verified=True,
            platform_commission_pct='5.00', created_by=self.admin,
        )
        with mock.patch('finance.paystack.requests.request') as http:
            response = self._lookup()
        http.assert_not_called()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_bursar_cannot_look_up(self):
        self.assertEqual(self._lookup(user=self.bursar).status_code, status.HTTP_403_FORBIDDEN)
