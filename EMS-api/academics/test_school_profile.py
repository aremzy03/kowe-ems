"""School profile: edit rights, image upload checks, use on PDFs and emails."""

import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from PIL import Image
from rest_framework import status

from academics.models import SchoolProfile
from academics.school_profile import branding_context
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

        stored = Image.open(io.BytesIO(bytes(SchoolProfile.load().logo)))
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
        self.assertFalse(SchoolProfile.load().logo)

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
