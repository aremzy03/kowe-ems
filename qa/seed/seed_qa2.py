"""Seed qa2 with a small, known data set. Safe to re-run (looks up before creating).
Writes the IDs it ends up with to qa/.sessions/qa2_ids.json."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import Client, SESS

a = Client('qa2:admin')
ids = {}


def need(s, d, what):
    if s not in (200, 201):
        print(f'FAILED {what}: {s} {json.dumps(d)[:800]}')
        sys.exit(1)
    return d


def rows(d):
    return d['results'] if isinstance(d, dict) and 'results' in d else d


def find_or_create(path, match, body, what):
    s, d = a.call('GET', path)
    for r in rows(need(s, d, f'list {what}')):
        if all(r.get(k) == v for k, v in match.items()):
            return r
    s, d = a.call('POST', path, body)
    return need(s, d, f'create {what}')


sess = find_or_create('/api/academics/sessions/', {'name': '2026/2027'},
                      {'name': '2026/2027', 'start_date': '2026-09-07', 'end_date': '2027-07-23', 'is_current': True}, 'session')
ids['session'] = sess['id']
term = find_or_create('/api/academics/terms/', {'name': '1st', 'session': sess['id']},
                      {'session': sess['id'], 'name': '1st', 'start_date': '2026-09-07', 'end_date': '2026-12-18', 'is_current': True}, 'term')
ids['term'] = term['id']

s, d = a.call('POST', '/api/academics/class-levels/preset/', {'groups': ['jss'], 'arms': ['A']})
need(s, d, 'class preset')
s, d = a.call('GET', '/api/academics/class-levels/')
levels = rows(need(s, d, 'levels'))
ids['class_level'] = levels[0]['id']
s, d = a.call('GET', '/api/academics/arms/')
arms = rows(need(s, d, 'arms'))
ids['arm'] = next(x['id'] for x in arms if x.get('class_level') == ids['class_level'])

subs = []
for name, code in (('Mathematics', 'MTH'), ('English Language', 'ENG')):
    subs.append(find_or_create('/api/academics/subjects/', {'code': code}, {'name': name, 'code': code}, f'subject {code}')['id'])
ids['subjects'] = subs

students = []
for i, (fn, ln, g) in enumerate((('Ada', 'Okafor', 'female'), ('Bayo', 'Adeyemi', 'male'), ('Chika', 'Eze', 'female')), 1):
    st = find_or_create('/api/academics/students/', {'admission_number': f'QA2-{i:03d}'},
                        {'first_name': fn, 'last_name': ln, 'date_of_birth': '2014-03-0%d' % i, 'gender': g,
                         'admission_number': f'QA2-{i:03d}', 'admission_date': '2026-09-07'}, f'student {i}')
    students.append(st['id'])
ids['students'] = students

s, d = a.call('GET', f"/api/academics/enrollments/?term={ids['term']}")
enrolled = {r.get('student') for r in rows(need(s, d, 'enrollments'))}
for st in students:
    if st not in enrolled:
        s, d = a.call('POST', '/api/academics/enrollments/', {'student': st, 'session': ids['session'], 'class_level': ids['class_level'], 'arm': ids['arm'], 'term': ids['term']})
        need(s, d, 'enroll')
s, d = a.call('GET', f"/api/academics/enrollments/?term={ids['term']}")
ids['enrollments'] = [r['id'] for r in rows(d)]

fs = find_or_create('/api/finance/fee-structures/', {'name': 'JSS1 Tuition'},
                    {'term': ids['term'], 'name': 'JSS1 Tuition', 'amount': '50000.00', 'class_level': ids['class_level']}, 'fee structure')
ids['fee_structure'] = fs['id']

s, d = a.call('GET', '/api/finance/invoices/')
inv = rows(need(s, d, 'invoices'))
if not inv:
    s, d = a.call('POST', '/api/finance/invoices/generate/', {'term': ids['term']})
    need(s, d, 'generate invoices')
    s, d = a.call('GET', '/api/finance/invoices/')
    inv = rows(d)
ids['invoices'] = [r['id'] for r in inv]

(SESS / 'qa2_ids.json').write_text(json.dumps(ids, indent=2))
print(json.dumps({k: (v if not isinstance(v, list) else f'{len(v)} ids') for k, v in ids.items()}, indent=1))
