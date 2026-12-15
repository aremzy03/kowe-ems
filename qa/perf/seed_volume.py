"""Import 2,000 students (no parent contacts) into qa2 through the CSV import, timing it. Admission numbers start PERF-."""
import json, sys, time, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import SESS, Client
F = 'Adaeze Bola Chinedu Damilola Emeka Funke Gbenga Halima Ifeoma Jide Kemi Lanre Musa Ngozi Obinna Peace Segun Tobi Uche Zainab'.split()
L = 'Adeyemi Bello Chukwu Danjuma Eze Fashola Garba Hassan Ibrahim Johnson Kalu Lawal Mohammed Nwosu Olawale Popoola Salami Tijani Umeh Yusuf'.split()
rows = ['first_name,last_name,admission_number,date_of_birth,gender,class,arm']
for i in range(2000):  # 8 classes x 5 arms x 50 students
    rows.append(f'{F[i % 20]},{L[i // 20 % 20]},PERF-{i:04d},2012-0{i % 9 + 1}-1{i % 9},{"MF"[i % 2]},Perf {i // 250 + 1},{"ABCDE"[i // 50 % 5]}')
ids = json.loads((SESS / 'qa2_ids.json').read_text())
a = Client('qa2:admin')
def post(dry):
    b = uuid.uuid4().hex
    body = ''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in
                   {'term': ids['term'], 'dry_run': dry, 'create_missing': 'true'}.items())
    body += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="perf.csv"\r\nContent-Type: text/csv\r\n\r\n' + '\n'.join(rows) + f'\r\n--{b}--\r\n'
    h = {'User-Agent': 'kowe-qa-claude/1.0', 'Content-Type': f'multipart/form-data; boundary={b}'}
    import urllib.request
    # reuse the client's opener with raw bytes
    req = urllib.request.Request('https://api.kowe-staging.app/api/academics/students/import/', data=body.encode(), method='POST', headers={
        **h, 'Authorization': f'Bearer {a.access}', 'X-Tenant-Slug': 'qa2', 'Origin': a.acct['origin'], 'X-CSRFToken': a.csrf or ''})
    t = time.time()
    try:
        with a.opener.open(req, timeout=110) as r: s, d = r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: s, d = e.code, {'body': e.read()[:300]}
    print(f'dry_run={dry}: {s} in {time.time() - t:.1f}s', d.get('totals', d), 'created', len(d.get('created') or []))
    return s
a.call('GET', '/api/auth/me/')
if post('true') == 200: post('false')
