"""
Approve (or reject) a school's pending settlement account from the shell.

Same service the platform API uses (audit C-2). For local Bruno runs and
for operators without the platform UI:

    python manage.py approve_payment_account --schema testacademy
    python manage.py approve_payment_account --schema testacademy \
        --reject "Account name does not match the school"
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import get_tenant_model, tenant_context

from finance.services import (
    PaymentAccountNotPending,
    approve_school_payment_account,
    reject_school_payment_account,
)


class Command(BaseCommand):
    help = "Approve or reject a school's pending Paystack settlement account."

    def add_arguments(self, parser):
        parser.add_argument('--schema', required=True)
        parser.add_argument('--by-email', default='', help='Platform admin to record as approver.')
        parser.add_argument('--reject', default='', metavar='REASON')

    def handle(self, *args, schema, by_email, reject, **options):
        tenant = get_tenant_model().objects.filter(schema_name=schema).first()
        if tenant is None:
            raise CommandError(f'Unknown schema: {schema}')
        actor = None
        if by_email:
            actor = get_user_model().objects.filter(
                email__iexact=by_email, is_platform_admin=True,
            ).first()
            if actor is None:
                raise CommandError(f'No platform admin with email {by_email}')
        with tenant_context(tenant):
            try:
                if reject:
                    reject_school_payment_account(rejected_by=actor, reason=reject)
                    self.stdout.write(self.style.WARNING(f'Rejected settlement account for {schema}.'))
                    return
                account = approve_school_payment_account(approved_by=actor)
            except PaymentAccountNotPending as exc:
                self.stdout.write(str(exc))
                return
        self.stdout.write(
            self.style.SUCCESS(
                f'Approved {account.subaccount_code} ({account.account_name}) for {schema}.'
            )
        )
