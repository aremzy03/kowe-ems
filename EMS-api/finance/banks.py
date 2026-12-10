"""
Bank picker for the settlement account form.

``settlement_banks()`` is Paystack's Nigerian bank list, cached for a day
(one list for every school). ``lookup_account_name()`` asks Paystack whose
name a bank account is in, so the admin sees it before submitting.
"""

from django.core.cache import cache

from finance.paystack import (
    TEST_MODE_BANK,
    PaystackError,
    gateway_stub_enabled,
    is_test_key,
    list_banks,
    resolve_bank_account,
)

BANKS_CACHE_KEY = 'finance:paystack-banks:ng:v1'
BANKS_CACHE_SECONDS = 24 * 60 * 60


class AccountNotFound(Exception):
    """Paystack could not match the number at that bank."""


class LookupLimited(Exception):
    """Paystack refused the check for now (429), e.g. test mode's 3-a-day cap."""


def settlement_banks():
    """
    ``[{code, name}]`` sorted by name: active, not deleted, one row per code.

    Cached for 24 hours. A Paystack failure raises ``PaystackError`` and is
    not cached, so the next request tries again.
    """
    cached = cache.get(BANKS_CACHE_KEY)
    if cached is not None:
        return cached
    seen = {}
    for bank in list_banks():
        code = str(bank.get('code') or '').strip()
        name = str(bank.get('name') or '').strip()
        if not code or not name or not code.isdigit():
            continue
        if bank.get('is_deleted') or bank.get('active') is False:
            continue
        seen.setdefault(code, name)
    if is_test_key() and not gateway_stub_enabled():
        # Real banks only resolve 3 accounts a day in test mode; this one
        # resolves any number, so local setups can always finish the form.
        seen.setdefault(TEST_MODE_BANK['code'], TEST_MODE_BANK['name'])
    banks = sorted(
        ({'code': code, 'name': name} for code, name in seen.items()),
        key=lambda row: row['name'].casefold(),
    )
    if banks:
        cache.set(BANKS_CACHE_KEY, banks, BANKS_CACHE_SECONDS)
    return banks


def bank_name_for(code):
    """Display name for a bank code from the cached list, or None."""
    for bank in cache.get(BANKS_CACHE_KEY) or []:
        if bank['code'] == code:
            return bank['name']
    return None


def lookup_account_name(*, bank_code, account_number):
    """
    The name the bank holds for this account.

    Raises ``LookupLimited`` when Paystack rate-limits the check (429),
    ``AccountNotFound`` when it can't resolve the number (any other 4xx),
    and ``PaystackError`` when the gateway itself fails.
    """
    try:
        resolved = resolve_bank_account(account_number, bank_code)
    except PaystackError as exc:
        if exc.status_code == 429:
            raise LookupLimited(str(exc)) from exc
        if exc.status_code is not None and 400 <= exc.status_code < 500:
            raise AccountNotFound(str(exc)) from exc
        raise
    name = (resolved.get('account_name') or '').strip()
    if not name:
        raise AccountNotFound('The bank did not return a name for this account.')
    return name
