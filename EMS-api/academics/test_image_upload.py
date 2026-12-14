"""Logo and signature uploads refuse oversized pictures before decoding (QA finding S-5)."""

import io
import struct
import zlib

from django.test import SimpleTestCase
from PIL import Image

from academics.school_profile import ImageUploadError, clean_image


def blank_png(width, height):
    """A valid, very small PNG that declares width x height pixels."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    rows = zlib.compress(bytes((1 + (width + 7) // 8) * height), 9)
    header = struct.pack('>IIBBBBB', width, height, 1, 0, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', rows) + chunk(b'IEND', b'')


class CleanImageTests(SimpleTestCase):
    def test_huge_pictures_in_small_files_are_refused(self):
        # 400M pixels makes Pillow raise; 100M pixels only makes it warn.
        for side in (20_000, 10_000):
            with self.subTest(side=side), self.assertRaisesMessage(ImageUploadError, 'too large'):
                clean_image(blank_png(side, side), 'logo')

    def test_normal_picture_is_accepted(self):
        data, content_type = clean_image(blank_png(1200, 800), 'logo')
        self.assertEqual(content_type, 'image/png')
        self.assertEqual(Image.open(io.BytesIO(data)).size, (600, 400))
