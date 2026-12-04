"""
Scheduled finance jobs (item 10i).

``recheck_pending_online_payments`` runs from Celery beat (see
``CELERY_BEAT_SCHEDULE``). For every school it asks Paystack about online
checkouts that have been pending for over an hour, so a payment whose
webhook was missed is credited without anyone pressing "Check with
Paystack". Each check is logged like the manual one, with no actor.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.core.exceptions import ValidationError
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, get_tenant_model, schema_context

logger = logging.getLogger(__name__)

PENDING_AT_LEAST = timedelta(hours=1)
PENDING_AT_MOST = timedelta(days=7)
MAX_CHECKS_PER_SCHOOL = 50


def recheck_pending_in_current_schema(*, now=None):
    """Check each pending checkout once (combined checkouts share a reference)."""
    from finance.models import Payment
    from finance.paystack import PaystackError
    from finance.services import check_online_payment_with_gateway

    now = now or timezone.now()
    pending = (
        Payment.objects.filter(
            gateway=Payment.Gateway.PAYSTACK,
            status=Payment.Status.PENDING,
            created_at__lte=now - PENDING_AT_LEAST,
            created_at__gte=now - PENDING_AT_MOST,
        )
        .select_related('checkout')
        .order_by('created_at')
    )
    counts = {'checked': 0, 'paid': 0, 'errors': 0}
    seen = set()
    for payment in pending:
        reference = payment.checkout.reference if payment.checkout_id else payment.reference
        if reference in seen:
            continue
        seen.add(reference)
        if counts['checked'] >= MAX_CHECKS_PER_SCHOOL:
            break
        try:
            result = check_online_payment_with_gateway(payment=payment, actor=None)
        except (PaystackError, ValidationError) as exc:
            counts['errors'] += 1
            logger.warning('Scheduled Paystack check failed for %s: %s', reference, exc)
            continue
        counts['checked'] += 1
        if result['outcome'] == 'paid':
            counts['paid'] += 1
    return counts


@shared_task(name='finance.recheck_pending_online_payments')
def recheck_pending_online_payments():
    public = get_public_schema_name()
    summary = {}
    for tenant in get_tenant_model().objects.exclude(schema_name=public).filter(is_active=True):
        with schema_context(tenant.schema_name):
            try:
                counts = recheck_pending_in_current_schema()
            except Exception:
                logger.exception('Scheduled Paystack check crashed for %s', tenant.schema_name)
                continue
        if counts['checked'] or counts['errors']:
            summary[tenant.schema_name] = counts
    if summary:
        logger.info('Scheduled Paystack checks: %s', summary)
    return summary
