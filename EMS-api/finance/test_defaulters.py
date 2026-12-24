"""Fees owed list and reminders: filters, reachability, cooldown, delivery."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework import status

from finance.tests import FinanceInvoicingTestCase

LIST_URL = '/api/finance/defaulters/'
REMIND_URL = '/api/finance/defaulters/remind/'
PUBLISH = 'communications.tasks.send_notification'


class DefaultersTests(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from finance.models import Invoice

        self._make_fees()  # 157,500.50 per student
        self._generate(self.admin)
        self.invoices = {
            inv.student_id: inv for inv in Invoice.objects.filter(term=self.term)
        }
        self.inv0 = self.invoices[self.students[0].pk]
        # students[0] pays 50,000 → owes 107,500.50; the others owe in full.
        self.api.force_authenticate(user=self.bursar)
        paid = self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(self.inv0.pk), 'amount': '50000.00', 'method': 'cash', 'reference': 'CASH-D-1'},
            format='json',
        )
        self.assertEqual(paid.status_code, status.HTTP_201_CREATED, paid.data)

    def _list(self, user=None, **params):
        self.api.force_authenticate(user=user or self.bursar)
        return self.api.get(LIST_URL, {'term': str(self.term.pk), **params})

    def _remind(self, invoice_ids, channel='email', dry_run=False, user=None):
        self.api.force_authenticate(user=user or self.bursar)
        with mock.patch(f'{PUBLISH}.delay'), mock.patch(f'{PUBLISH}.apply_async'):
            return self.api.post(
                REMIND_URL,
                {
                    'term': str(self.term.pk),
                    'invoice_ids': [str(i) for i in invoice_ids],
                    'channel': channel,
                    'dry_run': dry_run,
                },
                format='json',
            )

    def test_list_rows_totals_and_reachability(self):
        response = self._list()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['totals']['students'], 3)
        self.assertEqual(response.data['totals']['balance'], '422501.50')
        self.assertEqual(response.data['totals']['unreachable'], 2)
        row0 = next(r for r in response.data['results'] if r['invoice_id'] == str(self.inv0.pk))
        self.assertEqual(row0['balance'], '107500.50')
        self.assertEqual(row0['class_name'], 'JSS1 A')
        self.assertIsNotNone(row0['last_payment_at'])
        self.assertTrue(row0['guardians'][0]['can_email'])
        self.assertFalse(row0['guardians'][0]['can_whatsapp'])
        self.assertEqual(response.data['by_class'][0]['students'], 3)

    def test_counts_students_not_invoices(self):
        """A school-wide fee is its own invoice; one student, two rows, counted once."""
        from decimal import Decimal

        from finance.models import FeeStructure

        FeeStructure.objects.create(
            class_level=None, term=self.term, name='School Uniform', amount=Decimal('8000.00'),
        )
        self._generate(self.admin)
        data = self._list().data
        self.assertEqual(len(data['results']), 6)
        self.assertEqual(data['totals']['students'], 3)
        self.assertEqual(data['totals']['unreachable'], 2)
        self.assertEqual(data['by_class'][0]['students'], 3)
        names = {r['fee_names'] for r in data['results'] if r['student_id'] == str(self.students[0].pk)}
        self.assertIn('School Uniform', names)
        self.assertTrue(any('Tuition' in n for n in names))

    def test_filters(self):
        self.assertEqual(self._list(min_balance='110000').data['totals']['students'], 2)
        other = self._list(class_level=str(self.other_class_level.pk))
        self.assertEqual(other.data['totals']['students'], 0)
        self.assertEqual(self._list(search='adm-001').data['totals']['students'], 1)
        self.assertEqual(self._list(min_balance='abc').status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_and_bursar_only(self):
        self.assertEqual(self._list(user=self.admin).status_code, status.HTTP_200_OK)
        self.assertEqual(self._list(user=self.teacher).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self._list(user=self.parent).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self._remind([self.inv0.pk], user=self.parent).status_code, status.HTTP_403_FORBIDDEN,
        )

    def test_preview_counts_without_queueing(self):
        from communications.models import NotificationLog

        preview = self._remind([i.pk for i in self.invoices.values()], dry_run=True)
        self.assertEqual(preview.status_code, status.HTTP_200_OK, preview.data)
        self.assertEqual(preview.data['messages'], 1)
        self.assertEqual(preview.data['guardians'], 1)
        self.assertEqual(preview.data['skipped']['no_guardian'], 2)
        self.assertFalse(NotificationLog.objects.exists())

    def test_send_logs_and_cooldown_blocks_repeat(self):
        from communications.models import NotificationLog
        from finance.models import FinanceAuditLog

        sent = self._remind([self.inv0.pk])
        self.assertEqual(sent.status_code, status.HTTP_201_CREATED, sent.data)
        log = NotificationLog.objects.get()
        self.assertEqual(log.trigger_type, NotificationLog.TriggerType.FEE_REMINDER)
        self.assertEqual(log.recipient_id, self.parent.pk)
        self.assertEqual(log.related_object_id, self.inv0.pk)
        self.assertTrue(
            FinanceAuditLog.objects.filter(action=FinanceAuditLog.Action.REMINDERS_SENT).exists()
        )

        again = self._remind([self.inv0.pk])
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already reminded", again.data["detail"])
        self.assertEqual(NotificationLog.objects.count(), 1)
        listed = self._list().data['results']
        row0 = next(r for r in listed if r['invoice_id'] == str(self.inv0.pk))
        self.assertIsNotNone(row0['reminder_available_at'])

        # A failed delivery does not hold the cooldown.
        log.status = NotificationLog.Status.FAILED
        log.save(update_fields=['status'])
        self.assertEqual(self._remind([self.inv0.pk]).status_code, status.HTTP_201_CREATED)

        # Past the cooldown, a new reminder is allowed.
        NotificationLog.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(self._remind([self.inv0.pk]).status_code, status.HTTP_201_CREATED)

    def test_whatsapp_needs_a_phone(self):
        from academics.models import Guardian

        preview = self._remind([self.inv0.pk], channel='whatsapp', dry_run=True)
        self.assertEqual(preview.data['messages'], 0)
        self.assertEqual(preview.data['skipped']['no_phone'], 1)
        Guardian.objects.filter(user=self.parent).update(phone_number='08031234567')
        both = self._remind([self.inv0.pk], channel='both', dry_run=True)
        self.assertEqual(both.data['by_channel'], {'email': 1, 'whatsapp': 1})

    def test_invoice_from_another_term_is_refused(self):
        import uuid

        response = self._remind([self.inv0.pk, uuid.uuid4()])
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_email_shows_live_balance_and_skips_paid_invoice(self):
        from communications.email_service import EmailNotificationService
        from communications.exceptions import PermanentNotificationError

        rendered = EmailNotificationService().render_fee_reminder(
            self.inv0, self.parent, school_name='Test School', portal_url='https://x/pay',
        )
        self.assertIn('₦107,500.50', rendered.text_body)
        self.assertIn('Fee reminder for', rendered.subject)

        self.api.force_authenticate(user=self.bursar)
        self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(self.inv0.pk), 'amount': '107500.50', 'method': 'cash', 'reference': 'CASH-D-2'},
            format='json',
        )
        with self.assertRaises(PermanentNotificationError):
            EmailNotificationService().render_fee_reminder(
                self.inv0, self.parent, school_name='Test School', portal_url='https://x/pay',
            )

    def test_whatsapp_parameters(self):
        from academics.models import Guardian
        from communications.models import NotificationLog
        from communications.whatsapp_service import (
            WhatsAppNotificationService,
            _button_suffix,
        )

        Guardian.objects.filter(user=self.parent).update(phone_number='08031234567')
        log = NotificationLog.objects.create(
            recipient=self.parent,
            channel=NotificationLog.Channel.WHATSAPP,
            trigger_type=NotificationLog.TriggerType.FEE_REMINDER,
            related_object_id=self.inv0.pk,
        )
        template, params = WhatsAppNotificationService()._parameters_for_log(log)
        self.assertEqual(template.name, 'kowe_fee_reminder')
        self.assertEqual(params[4], '₦107,500.50')
        self.assertEqual(len(params), 5)
        # The link is the template's button (kowe.app/go/{slug}.pay.{invoice id}).
        self.assertTrue(_button_suffix(log).endswith(f'.pay.{self.inv0.pk}'))
