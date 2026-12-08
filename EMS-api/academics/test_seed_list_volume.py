"""seed_list_volume: dev-only, idempotent per tag (pagination playbook, Prompt 9)."""

from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from finance.tests import FinanceInvoicingTestCase


class SeedListVolumeTests(FinanceInvoicingTestCase):
    def _counts(self):
        from academics.models import Enrollment, Student
        from communications.models import Announcement, NotificationLog
        from finance.models import FinanceAuditLog, Invoice, Payment
        from memberships.models import SchoolMembership, StaffInvite

        return {
            model.__name__: model.objects.count()
            for model in (
                Student, Enrollment, Invoice, Payment, NotificationLog, FinanceAuditLog,
                Announcement, SchoolMembership, StaffInvite,
            )
        }

    @override_settings(DEBUG=True)
    def test_second_run_adds_nothing(self):
        call_command('seed_list_volume', schema=self.tenant.schema_name, stdout=StringIO())
        first = self._counts()
        self.assertGreaterEqual(first['Student'], 1200)
        self.assertGreater(first['NotificationLog'], 200)
        call_command('seed_list_volume', schema=self.tenant.schema_name, stdout=StringIO())
        self.assertEqual(self._counts(), first)

    @override_settings(DEBUG=False)
    def test_refuses_without_debug(self):
        with self.assertRaises(CommandError):
            call_command('seed_list_volume', schema=self.tenant.schema_name, stdout=StringIO())
