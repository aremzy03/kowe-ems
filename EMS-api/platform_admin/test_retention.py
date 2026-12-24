"""The nightly clean-up, and deleting a school that leaves."""

import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.core import mail
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context

from academics.models import ActivityLog, Student
from academics.test_deletion import run_file_deletions
from communications.models import NotificationLog
from documents import storage
from documents.models import StoredDocument
from documents.services import store_document
from finance.models import Invoice, OverpaymentResolution, Payment
from finance.tests import FinanceInvoicingTestCase
from memberships.models import MembershipAuditLog
from platform_admin.models import (
    PlatformAuditLog,
    PlatformTransactionLog,
    SchoolSignup,
    Tenant,
    WebhookLog,
)
from platform_admin.retention import run
from platform_admin.services import revenue_overview
from platform_admin.test_tenant_management import _DangerBase


def age(queryset, days, field='created_at'):
    queryset.update(**{field: timezone.now() - timedelta(days=days)})


class NightlyTests(FinanceInvoicingTestCase):
    def test_each_period(self):
        for days in (89, 91):
            row = WebhookLog.objects.create(signature_valid=True, outcome='applied', payload='{}')
            age(WebhookLog.objects.filter(pk=row.pk), days, 'received_at')
        for days in (729, 731):
            for model, action in ((ActivityLog, 'rollover_run'), (MembershipAuditLog, 'deactivated')):
                row = model.objects.create(action=action)
                age(model.objects.filter(pk=row.pk), days)
        for days in (364, 366):
            row = NotificationLog.objects.create(
                recipient=self.parent, channel='email', trigger_type='announcement',
                related_object_id=self.term.pk)
            age(NotificationLog.objects.filter(pk=row.pk), days)
        self.assertIn(self.tenant.schema_name, run(dry_run=True))
        self.assertEqual(WebhookLog.objects.count(), 2)
        run()
        for model in (WebhookLog, ActivityLog, MembershipAuditLog, NotificationLog):
            self.assertEqual(model.objects.count(), 1, model)

    def test_one_failure_does_not_stop_the_rest(self):
        row = WebhookLog.objects.create(signature_valid=True, outcome='applied')
        age(WebhookLog.objects.filter(pk=row.pk), 91, 'received_at')
        with mock.patch('platform_admin.retention._school_records', side_effect=RuntimeError), \
                self.assertLogs('platform_admin.retention', 'ERROR'):
            summary = run()
        self.assertEqual(summary[self.tenant.schema_name], 'failed')
        self.assertFalse(WebhookLog.objects.exists())


class FinanceRetentionTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        self._make_fees()
        self._generate(self.admin)
        self.old, self.linked, self.new = (
            Invoice.objects.get(student=student) for student in self.students)
        self.years = 6 * 365 + 10

    def pay(self, invoice, days, **fields):
        fields = {'gateway': 'manual', 'method': 'cash', **fields}
        payment = Payment.objects.create(
            invoice=invoice, amount=Decimal('100'), reference=f'P-{Payment.objects.count()}',
            status='success', recorded_by=self.bursar, **fields)
        age(Payment.objects.filter(pk=payment.pk), days)
        age(Payment.objects.filter(pk=payment.pk), days, 'paid_at')
        return payment

    def age_invoice(self, invoice, days):
        age(Invoice.objects.filter(pk=invoice.pk), days)
        age(invoice.line_items.all(), days)

    def test_old_records_go_with_their_receipts_and_removed_student(self):
        for invoice in (self.old, self.new):
            self.age_invoice(invoice, self.years)
        payment = self.pay(self.old, self.years)
        self.pay(self.new, 30)  # still being paid
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        with override_settings(MEDIA_ROOT=media.name):
            receipt = store_document(
                kind=StoredDocument.Kind.RECEIPT, object_id=payment.pk, data=b'x',
                key_parts=('receipts', 'v1.pdf'), template_version='1')
            Student.objects.filter(pk=self.students[0].pk).update(removed_at=timezone.now())
            with run_file_deletions(), self.captureOnCommitCallbacks(execute=True):
                run()
            self.assertFalse((Path(media.name) / receipt.storage_key).exists())
        self.assertEqual(set(Invoice.objects.all()), {self.linked, self.new})
        self.assertFalse(Student.all_students.filter(pk=self.students[0].pk).exists())
        self.assertEqual(Student.objects.count(), 2)

    def test_a_credit_keeps_both_invoices(self):
        for invoice in (self.old, self.linked):
            self.age_invoice(invoice, self.years)
        self.pay(self.old, self.years)
        credit = self.pay(self.linked, self.years, gateway='credit', method=None)
        row = OverpaymentResolution.objects.create(
            source_invoice=self.old, kind='credit', amount=Decimal('100'),
            credit_payment=credit, created_by=self.bursar)
        age(OverpaymentResolution.objects.filter(pk=row.pk), self.years)
        recent = self.pay(self.linked, 30)
        run()
        self.assertEqual(Invoice.objects.count(), 3)
        age(Payment.objects.filter(pk=recent.pk), self.years)
        age(Payment.objects.filter(pk=recent.pk), self.years, 'paid_at')
        run()
        self.assertEqual(list(Invoice.objects.all()), [self.new])
        self.assertFalse(OverpaymentResolution.objects.exists())


class LeavingSchoolTests(_DangerBase):
    def schedule(self, days=30, **body):
        due = timezone.localdate() + timedelta(days=days)
        return self._post('scheduled-deletion/', confirm_slug=self.slug, password='pass12345',
                          due_on=str(due), **body)

    def test_schedule_and_cancel(self):
        self.assertIn('due_on', self.schedule(days=91).data)
        self.assertIn('due_on', self.schedule(days=0).data)
        response = self.schedule()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['history'][0]['action'], 'deletion_scheduled')
        self.assertIn('admin-tm@example.com', mail.outbox[-1].to)
        self.assertIn('download the records', mail.outbox[-1].body)
        response = self.public.delete(self._url('scheduled-deletion/'))
        connection.set_tenant(self.tenant)
        self.assertIsNone(response.data['deletion_due_on'])
        with mock.patch.object(Tenant, 'delete') as delete:
            run(now=timezone.now() + timedelta(days=60))
        delete.assert_not_called()

    def test_reminder_then_deletion_on_the_day(self):
        self.schedule()
        sent = len(mail.outbox)
        with mock.patch.object(Tenant, 'delete') as delete:
            run(now=timezone.now() + timedelta(days=23))
            self.assertEqual(len(mail.outbox), sent + 1)
            run(now=timezone.now() + timedelta(days=29))
            delete.assert_not_called()
            self.assertEqual(
                run(now=timezone.now() + timedelta(days=30), dry_run=True)['leaving schools'],
                {'schools': [self.tenant.schema_name]})
            delete.assert_not_called()
            run(now=timezone.now() + timedelta(days=30))
        delete.assert_called_once_with(force_drop=True)

    def test_ledger_stays_and_the_signup_goes(self):
        connection.set_schema_to_public()
        PlatformTransactionLog.objects.create(
            tenant=self.tenant, payment_reference='pay_l', gross_amount=Decimal('10'),
            commission_amount=Decimal('0'), net_to_school=Decimal('10'), timestamp=timezone.now())
        SchoolSignup.objects.create(
            email='o@example.com', first_name='O', last_name='W', phone='+2348030000000',
            code_hash='x', code_sent_at=timezone.now(), code_expires_at=timezone.now(),
            tenant=self.tenant, status='ready')
        connection.set_tenant(self.tenant)
        self.schedule()
        with mock.patch.object(Tenant, 'delete'):
            run(now=timezone.now() + timedelta(days=30))
        self.assertFalse(SchoolSignup.objects.exists())
        # What the database does to the row when the school goes.
        PlatformTransactionLog.objects.update(tenant=None)
        row = revenue_overview()['by_school'][0]
        self.assertEqual((row['school_name'], row['tenant_id']), ('Managed School', None))

    def test_files_of_a_deleted_school(self):
        from documents.tasks import delete_school_files

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            for schema in ('gone_school', 'gone_school2'):
                with schema_context(schema):
                    storage.save_bytes(storage.tenant_key('receipts', 'a', 'v1.pdf'), b'x', 'application/pdf')
                    storage.save_bytes(storage.tenant_key('logo.png'), b'x', 'image/png')
            with schema_context(get_public_schema_name()):
                entry = PlatformAuditLog.objects.create(
                    action='deleted', schema_name='gone_school', details={'files': 'waiting'})
                live = PlatformAuditLog.objects.create(
                    action='deleted', schema_name=self.tenant.schema_name, details={'files': 'waiting'})
            self.assertEqual(delete_school_files.apply(args=(str(entry.pk),)).get(), 2)
            self.assertFalse((Path(media) / 'gone_school').exists())
            self.assertTrue((Path(media) / 'gone_school2' / 'logo.png').exists())
            entry.refresh_from_db()
            self.assertEqual(entry.details['files'], 'deleted')
            # A school that exists again under the same name keeps its files.
            with self.assertLogs('documents.tasks', 'ERROR'):
                delete_school_files.apply(args=(str(live.pk),))
            for bad in ('', 'public', 'a/b', '..'):
                with self.assertRaises(storage.StorageKeyError):
                    storage.delete_school_files(bad)
