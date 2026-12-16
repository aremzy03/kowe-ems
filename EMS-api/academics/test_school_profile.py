"""School profile: edit rights, image upload checks, use on PDFs and emails."""

import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from PIL import Image
from rest_framework import status

from academics.models import SchoolProfile
from academics.school_profile import branding_context
from documents import storage
from finance.tests import FinanceInvoicingTestCase

URL = '/api/academics/school-profile/'


def _image(fmt='PNG', size=(1200, 800), color=(91, 61, 232)):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, format=fmt)
    return buf.getvalue()


def _upload(data, name='crest.png', content_type='image/png'):
    return SimpleUploadedFile(name, data, content_type=content_type)


class SchoolProfileTests(FinanceInvoicingTestCase):
    """Reuses the finance fixture: admin, bursar, parent, students, a term."""

    def test_any_member_reads_only_admin_edits(self):
        self.api.force_authenticate(user=self.parent)
        read = self.api.get(URL)
        self.assertEqual(read.status_code, status.HTTP_200_OK)
        self.assertFalse(read.data['has_logo'])
        self.assertEqual(
            self.api.patch(URL, {'motto': 'x'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(
            self.api.patch(URL, {'motto': 'x'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.api.force_authenticate(user=self.admin)
        saved = self.api.patch(
            URL,
            {'motto': '  Knowledge and service ', 'phone': '0803 000 0000', 'principal_name': 'Mrs A. Bello'},
            format='json',
        )
        self.assertEqual(saved.status_code, status.HTTP_200_OK, saved.data)
        self.assertEqual(saved.data['motto'], 'Knowledge and service')
        self.assertEqual(SchoolProfile.load().principal_name, 'Mrs A. Bello')

    def test_logo_upload_is_resized_and_served(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.put(f'{URL}logo/', {'file': _upload(_image())}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data['has_logo'])

        stored = Image.open(io.BytesIO(storage.read_bytes(SchoolProfile.load().logo_key)))
        self.assertLessEqual(max(stored.size), 600)

        self.api.force_authenticate(user=self.parent)
        served = self.api.get(f'{URL}logo/')
        self.assertEqual(served.status_code, status.HTTP_200_OK)
        self.assertEqual(served['Content-Type'], 'image/png')

    def test_rejects_wrong_type_bad_bytes_and_big_files(self):
        self.api.force_authenticate(user=self.admin)
        gif = self.api.put(
            f'{URL}logo/', {'file': _upload(_image('GIF'), 'a.gif', 'image/gif')}, format='multipart',
        )
        self.assertEqual(gif.status_code, status.HTTP_400_BAD_REQUEST)
        junk = self.api.put(
            f'{URL}logo/', {'file': _upload(b'<svg onload=alert(1)>', 'a.png')}, format='multipart',
        )
        self.assertEqual(junk.status_code, status.HTTP_400_BAD_REQUEST)
        big = self.api.put(
            f'{URL}logo/', {'file': _upload(b'\x89PNG' + b'0' * (1024 * 1024 + 1))}, format='multipart',
        )
        self.assertEqual(big.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SchoolProfile.load().logo_key)

    def test_signature_image_is_admin_only_and_removable(self):
        self.api.force_authenticate(user=self.admin)
        self.api.put(
            f'{URL}signature/', {'file': _upload(_image('JPEG'), 's.jpg', 'image/jpeg')}, format='multipart',
        )
        self.assertEqual(self.api.get(f'{URL}signature/').status_code, status.HTTP_200_OK)
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(self.api.get(f'{URL}signature/').status_code, status.HTTP_403_FORBIDDEN)
        self.api.force_authenticate(user=self.admin)
        removed = self.api.delete(f'{URL}signature/')
        self.assertFalse(removed.data['has_signature'])

    def test_branding_reaches_report_card_and_receipt(self):
        self.api.force_authenticate(user=self.admin)
        self.api.patch(URL, {'motto': 'Light and truth', 'address': '12 Allen Ave\nIkeja'}, format='json')
        self.api.put(f'{URL}logo/', {'file': _upload(_image(size=(200, 200)))}, format='multipart')
        self.api.put(
            f'{URL}signature/', {'file': _upload(_image('JPEG', (400, 120)), 's.jpg', 'image/jpeg')},
            format='multipart',
        )
        context = branding_context()
        self.assertTrue(context['logo_data_uri'].startswith('data:image/png;base64,'))
        self.assertTrue(context['signature_data_uri'].startswith('data:image/jpeg;base64,'))

        html = render_to_string(
            'assessment/report_card.html',
            {**context, 'subjects': [], 'attendance': {}, 'student_name': 'Obi, Ada'},
        )
        self.assertIn(context['logo_data_uri'], html)
        self.assertIn(context['signature_data_uri'], html)
        self.assertIn('Light and truth', html)
        self.assertIn('12 Allen Ave<br>Ikeja', html)
        self.assertNotIn('logo-box', html)

        from finance.models import Invoice, Payment
        from finance.receipts import build_receipt_context

        self._make_fees()
        self._generate(self.admin)
        invoice = Invoice.objects.filter(student=self.students[0]).first()
        self.api.force_authenticate(user=self.bursar)
        recorded = self.api.post(
            '/api/finance/payments/manual/',
            {'invoice': str(invoice.id), 'amount': '1000.00', 'method': 'cash', 'reference': 'CASH-BRAND-1'},
            format='json',
        )
        self.assertEqual(recorded.status_code, status.HTTP_201_CREATED, recorded.data)
        payment = Payment.objects.get(pk=recorded.data['payment_id'])
        receipt = build_receipt_context(payment)
        self.assertEqual(receipt['logo_data_uri'], context['logo_data_uri'])
        self.assertEqual(receipt['school_motto'], 'Light and truth')


class SchoolImageStorageTests(FinanceInvoicingTestCase):
    """Logo and signature bytes live in object storage, keyed per school."""

    def setUp(self):
        super().setUp()
        self.api.force_authenticate(user=self.admin)

    def _put(self, kind='logo', data=None, **upload):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.api.put(
                f'{URL}{kind}/', {'file': _upload(data or _image(), **upload)}, format='multipart',
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK, getattr(response, 'data', None))
        return SchoolProfile.load()

    def test_upload_writes_under_the_schools_branding_prefix(self):
        profile = self._put()
        prefix = f'{self.tenant.schema_name}/branding/logo-'
        self.assertTrue(profile.logo_key.startswith(prefix), profile.logo_key)
        self.assertTrue(profile.logo_key.endswith('.png'))
        self.assertTrue(storage.exists(profile.logo_key))

        profile = self._put('signature', _image('JPEG'), name='s.jpg', content_type='image/jpeg')
        self.assertTrue(profile.signature_key.startswith(f'{self.tenant.schema_name}/branding/signature-'))
        self.assertTrue(profile.signature_key.endswith('.jpg'))

    def test_replacing_an_image_deletes_the_old_object(self):
        old = self._put().logo_key
        new = self._put(data=_image(color=(255, 122, 69))).logo_key
        self.assertNotEqual(old, new)
        self.assertFalse(storage.exists(old))
        self.assertTrue(storage.exists(new))

    def test_removing_an_image_deletes_the_object(self):
        key = self._put().logo_key
        with self.captureOnCommitCallbacks(execute=True):
            removed = self.api.delete(f'{URL}logo/')
        self.assertFalse(removed.data['has_logo'])
        self.assertFalse(storage.exists(key))
        self.assertEqual(self.api.get(f'{URL}logo/').status_code, status.HTTP_404_NOT_FOUND)

    def test_branding_context_reads_storage_once_then_uses_the_cache(self):
        self._put()
        with mock.patch('academics.school_profile.storage.read_bytes', wraps=storage.read_bytes) as read:
            first = branding_context()
            second = branding_context()
        self.assertEqual(read.call_count, 1)
        self.assertEqual(first['logo_data_uri'], second['logo_data_uri'])
        self.assertTrue(first['logo_data_uri'].startswith('data:image/png;base64,'))

    def test_a_new_upload_is_not_served_from_the_old_cache_entry(self):
        self._put()
        before = branding_context()['logo_data_uri']
        self._put(data=_image(color=(255, 122, 69)))
        self.assertNotEqual(branding_context()['logo_data_uri'], before)

    def test_a_missing_object_gives_no_image_and_no_error(self):
        profile = self._put()
        storage.delete(profile.logo_key)  # gone from storage, key still on the row
        with self.assertLogs('academics.school_profile', level='ERROR'):
            context = branding_context()
        self.assertIsNone(context['logo_data_uri'])
        with self.assertLogs('academics.school_profile', level='ERROR'):
            self.assertEqual(self.api.get(f'{URL}logo/').status_code, status.HTTP_404_NOT_FOUND)

    def test_printed_changes_queue_report_card_regeneration(self):
        target = 'academics.school_profile.regenerate_current_term_report_cards'
        with mock.patch(target) as regenerate:
            self._put()
        regenerate.assert_called_once_with()

        with mock.patch(target) as regenerate:
            with self.captureOnCommitCallbacks(execute=True):
                self.api.patch(URL, {'principal_name': 'Mrs A. Bello'}, format='json')
        regenerate.assert_called_once_with()

        with mock.patch(target) as regenerate:
            with self.captureOnCommitCallbacks(execute=True):
                self.api.patch(URL, {'principal_name': 'Mrs A. Bello'}, format='json')  # unchanged
                self.api.delete(f'{URL}signature/')  # nothing to remove
        regenerate.assert_not_called()


class SchoolFindingTests(FinanceInvoicingTestCase):
    """EMS-School-Name-Search-Playbook.md, Prompt 2 (D5): state and the opt-out live on the Tenant."""

    def _search(self, q):
        from django.db import connection
        from rest_framework.test import APIClient

        response = APIClient().get('/api/schools/search/', {'q': q})
        connection.set_tenant(self.tenant)
        return [row['school_name'] for row in response.data['results']]

    def setUp(self):
        super().setUp()
        self.tenant.school_name = 'Findable Harbour Academy'
        self.tenant.save(update_fields=['school_name'])

    def test_admin_sets_state_and_opts_out_and_search_follows(self):
        from platform_admin.models import Tenant

        self.api.force_authenticate(user=self.admin)
        read = self.api.get(URL)
        self.assertEqual((read.data['state'], read.data['listed_by_name']), ('', True))

        target = 'academics.school_profile.regenerate_current_term_report_cards'
        with mock.patch(target) as regenerate, self.captureOnCommitCallbacks(execute=True):
            saved = self.api.patch(URL, {'state': 'Lagos', 'listed_by_name': False}, format='json')
        regenerate.assert_not_called()  # not printed on report cards
        self.assertEqual(saved.status_code, status.HTTP_200_OK, saved.data)
        self.assertEqual((saved.data['state'], saved.data['listed_by_name']), ('Lagos', False))
        stored = Tenant.objects.get(pk=self.tenant.pk)
        self.assertEqual((stored.state, stored.listed_by_name), ('Lagos', False))
        self.assertEqual(stored.school_name, 'Findable Harbour Academy')  # nothing else touched
        self.assertEqual(self._search('findable harbour'), [])

        self.api.patch(URL, {'listed_by_name': True}, format='json')
        self.assertEqual(self._search('findable harbour'), ['Findable Harbour Academy'])
        self.assertEqual(self.api.get(URL).data['state'], 'Lagos')

    def test_only_admins_change_them_and_state_is_checked(self):
        self.api.force_authenticate(user=self.bursar)
        self.assertEqual(
            self.api.patch(URL, {'listed_by_name': False}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.api.force_authenticate(user=self.admin)
        bad = self.api.patch(URL, {'state': 'Wakanda'}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('state', bad.data)
