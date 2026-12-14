"""
HTML -> PDF bytes. Every generated PDF goes through ``render_pdf``.

The templates embed their images as ``data:`` URIs, so nothing else is ever
fetched: ``file://`` and ``http(s)://`` are refused. Escaping already keeps
user text out of the markup; this is the second lock (QA finding S-2).
"""


def render_pdf(html: str) -> bytes:
    # Local import: the apps still load where Pango and friends are missing.
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    fetcher = URLFetcher(allowed_protocols={'data'}, allow_redirects=False)
    return HTML(string=html, base_url=None, url_fetcher=fetcher).write_pdf()
