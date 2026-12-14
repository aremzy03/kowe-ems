"""render_pdf only loads data: URIs (QA finding S-2)."""

import http.server
import tempfile
import threading

from django.test import SimpleTestCase

from documents.pdf import render_pdf

PIXEL = (
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk'
    'YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='
)


class RenderPdfTests(SimpleTestCase):
    def test_http_resources_are_not_requested(self):
        hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(404)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        pdf = render_pdf(f'<link rel="stylesheet" href="{base}/x.css"><img src="{base}/x.png">hi')
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertEqual(hits, [])

    def test_file_images_are_dropped_and_data_images_kept(self):
        import base64

        with tempfile.NamedTemporaryFile(suffix='.png') as image:
            image.write(base64.b64decode(PIXEL.split(',', 1)[1]))
            image.flush()
            from_file = render_pdf(f'<img src="file://{image.name}">')
        self.assertNotIn(b'/Subtype /Image', from_file)
        self.assertIn(b'/Subtype /Image', render_pdf(f'<img src="{PIXEL}">'))
