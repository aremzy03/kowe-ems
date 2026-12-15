"""Generate one live PDF of each type on qa2 and save it. Records a 1,000 naira manual
payment and publishes JSS1 A results the first time (dummy data).
    <venv-with-pypdf>/bin/python -I qa/security/pdf_live_checks.py <out dir>"""
import io, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import Client, SESS
import pypdf

out = Path(sys.argv[1]); out.mkdir(exist_ok=True)
a = Client('qa2:admin')
ids = json.loads((SESS / 'qa2_ids.json').read_text())
ada, term = ids['students'][0], ids['term']
cls = {'class_level': ids['class_level'], 'arm': ids['arm'], 'term': term}
rows = lambda d: d['results'] if isinstance(d, dict) and 'results' in d else d

print('recompute:', a.call('POST', '/api/assessment/results/recompute/', cls)[0])
s, d = a.call('POST', '/api/assessment/results/publish/', {**cls, 'allow_missing_marks': True})
print('publish results:', s, json.dumps(d)[:160])
s, d = a.call('POST', '/api/finance/payments/manual/', {'invoice': ids['invoices'][0], 'amount': '1000.00', 'method': 'cash', 'idempotency_key': 'qa-pdf-live-1'})
pay = d['payment_id'] if s in (200, 201) else None
print('manual payment:', s, '' if pay else json.dumps(d)[:200])

for name, path in (
    ('report-card', f'/api/assessment/report-cards/?student={ada}&term={term}'),
    ('transcript', f'/api/assessment/transcripts/preview/{ada}/'),
    ('receipt', f'/api/finance/payments/{pay}/receipt/'),
    ('timetable', f"/api/academics/timetable/pdf/?term={term}&arm={ids['arm']}"),
    ('slips', '/api/communications/parent-invites/slips.pdf'),
):
    s, b = a.request('GET', path, raw=True)
    if s == 200 and b[:4] == b'%PDF':
        (out / f'{name}.pdf').write_bytes(b)
        r = pypdf.PdfReader(io.BytesIO(b))
        print(f'PASS {name:12} {len(b)} bytes, {len(r.pages)} page(s), {(r.metadata or {}).get("/Producer")}')
    else:
        print(f'FAIL {name:12} {s} {b[:200]}')
