"""Uploads (SVG, decompression bomb) and HTML injection into generated PDFs, on qa2.
    <venv-with-pypdf>/bin/python -I qa/security/pdf_upload_checks.py <dir with evil.svg, bomb.png>"""
import io, json, sys, urllib.request, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import Client, SESS, API, UA
import pypdf

D = Path(sys.argv[1])
a = Client('qa2:admin'); a.call('GET', '/api/auth/me/')
ids = json.loads((SESS / 'qa2_ids.json').read_text())


def upload(kind, name, data, ctype):
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f'Content-Type: {ctype}\r\n\r\n').encode() + data + f'\r\n--{b}--\r\n'.encode()
    req = urllib.request.Request(API + f'/api/academics/school-profile/{kind}/', data=body, method='PUT', headers={
        'Authorization': f'Bearer {a.access}', 'X-Tenant-Slug': 'qa2', 'User-Agent': UA,
        'X-CSRFToken': a.csrf or '', 'Origin': 'https://qa2.kowe-staging.app',
        'Content-Type': f'multipart/form-data; boundary={b}'})
    try:
        with a.opener.open(req, timeout=60) as r:
            return r.status, r.read()[:200]
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200]


if '--skip-uploads' not in sys.argv:
  print('SVG as logo (sent as image/svg+xml):', *upload('logo', 'x.svg', (D / 'evil.svg').read_bytes(), 'image/svg+xml'))
  print('SVG as logo (lying: image/png):   ', *upload('logo', 'x.png', (D / 'evil.svg').read_bytes(), 'image/png'))
  print('20000x20000 PNG (48 KB) as logo:  ', *upload('logo', 'bomb.png', (D / 'bomb.png').read_bytes(), 'image/png'))

# HTML/CSS injection through a printed name
PAY = '<img src="file:///etc/passwd"><b>INJ</b><link rel="stylesheet" href="http://169.254.169.254/x.css">'
chika = ids['students'][2]
s, d = a.call('GET', f'/api/academics/students/{chika}/'); orig = d['first_name']
s, d = a.call('PATCH', f'/api/academics/students/{chika}/', {'first_name': PAY}); print('set payload name:', s)
try:
    s, pdf = a.request('GET', f"/api/communications/parent-invites/slips.pdf?term={ids['term']}", raw=True)
    print('slips.pdf:', s, len(pdf), 'bytes')
    if s == 200 and pdf[:4] == b'%PDF':
        text = '\n'.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages)
        print('  literal payload printed as text:', '<img src="file:///etc/passwd">' in text.replace('\n', ''), '| /etc/passwd contents present:', 'root:x:0:0' in text)
        print('  sample:', text[:300].replace('\n', ' | '))
    else:
        print('  body:', pdf[:300])
finally:
    print('restore name:', a.call('PATCH', f'/api/academics/students/{chika}/', {'first_name': orig})[0])
