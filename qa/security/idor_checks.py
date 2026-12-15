"""Object-level (IDOR) and cross-tenant object checks with real IDs.

    python3 -I qa/security/idor_checks.py

Setup it relies on (seed_qa2.py + onboarding): qa2 teacher is form teacher of JSS1 A and
teaches Mathematics only; qa2 `parent` is linked to Ada (students[0]); `parent2` has no links.
Writes qa/security/results/idor-<ts>.md.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'lib'))
from kowe import Client, SESS  # noqa: E402

ids = json.loads((SESS / 'qa2_ids.json').read_text())
ADA, BAYO = ids['students'][0], ids['students'][1]
TERM = ids['term']
MTH, ENG = ids['subjects']

admin, teacher = Client('qa2:admin'), Client('qa2:teacher')
parent, parent2 = Client('qa2:parent'), Client('qa2:parent2')
s_teacher, s_parent = Client('sgss:teacher'), Client('sgss:parent')
rows = []


def rowsof(d):
    return d['results'] if isinstance(d, dict) and 'results' in d else (d or [])


def check(name, client, method, path, body=None, expect='deny', headers=None, data_test=None):
    s, d = client.call(method, path, body, headers=headers) if not headers else client.request(method, path, body, headers=headers)
    if expect == 'deny':
        ok = s in (400, 401, 403, 404)
        if ok and data_test:
            ok = not data_test(d)
    else:
        ok = s in (200, 201) and (data_test(d) if data_test else True)
    snippet = (json.dumps(d) if not isinstance(d, (str, bytes)) else str(d))[:180]
    rows.append((('PASS' if ok else 'FAIL'), name, f'{method} {path.split("?")[0]}', expect, s, snippet if not ok or expect == 'deny' else ''))
    print(('PASS' if ok else 'FAIL'), s, name)
    return s, d


# --- set up: assessment components for MTH and ENG (admin), idempotent ---
comps = {}
s, d = admin.call('GET', f"/api/assessment/components/?term={TERM}")
for c in rowsof(d):
    comps[c['subject']] = c['id']
for sub in (MTH, ENG):
    if sub not in comps:
        s, d = admin.call('POST', '/api/assessment/components/', {
            'subject': sub, 'class_level': ids['class_level'], 'term': TERM,
            'name': 'CA1', 'weight_percentage': 100, 'max_score': 100})
        comps[sub] = d.get('id') if isinstance(d, dict) else None
        print('component', sub, s)

# --- invoices: find Ada's and Bayo's ---
s, d = admin.call('GET', '/api/finance/invoices/')
inv_by_student = {}
for inv in rowsof(d):
    st = inv.get('student') if isinstance(inv.get('student'), str) else (inv.get('student') or {}).get('id')
    inv_by_student[st or inv.get('student_id')] = inv['id']
ADA_INV, BAYO_INV = inv_by_student.get(ADA), inv_by_student.get(BAYO)

# ===== Parent ↔ student (HasLinkedStudentAccess, L-8) =====
check('linked parent reads own child results', parent, 'GET', f'/api/assessment/results/student/?student={ADA}&term={TERM}', expect='allow')
for who, c in (('unlinked parent2', parent2), ('linked parent (other child)', parent)):
    sid = ADA if c is parent2 else BAYO
    check(f'{who} → results', c, 'GET', f'/api/assessment/results/student/?student={sid}&term={TERM}')
    check(f'{who} → report card', c, 'GET', f'/api/assessment/report-cards/?student={sid}&term={TERM}')
    check(f'{who} → attendance summary', c, 'GET', f'/api/attendance/summaries/student/?student={sid}&term={TERM}')
    check(f'{who} → daily attendance', c, 'GET', f'/api/attendance/parents/daily/?student={sid}&term={TERM}')
    check(f'{who} → my-students/<id>', c, 'GET', f'/api/academics/my-students/{sid}/')
    inv = ADA_INV if c is parent2 else BAYO_INV
    if inv:
        check(f'{who} → initialize payment on that invoice', c, 'POST', '/api/finance/payments/initialize/', {'invoice': inv})
check('parent2 my-invoices has none of Ada\'s', parent2, 'GET', '/api/finance/my-invoices/', expect='allow',
      data_test=lambda d: ADA_INV not in json.dumps(d))
check('parent my-invoices has Ada\'s, not Bayo\'s', parent, 'GET', '/api/finance/my-invoices/', expect='allow',
      data_test=lambda d: (ADA_INV in json.dumps(d)) and (BAYO_INV not in json.dumps(d)))

# ===== Teacher ↔ assignment (IsAssignedTeacherOrAdmin) =====
if comps.get(MTH):
    check('teacher writes MTH score (assigned)', teacher, 'POST', '/api/assessment/scores/bulk-upsert/',
          {'entries': [{'student_id': ADA, 'assessment_component_id': comps[MTH], 'score': 70}]}, expect='allow')
if comps.get(ENG):
    s, d = admin.call('POST', '/api/assessment/scores/bulk-upsert/',
                      {'entries': [{'student_id': BAYO, 'assessment_component_id': comps[ENG], 'score': 55}]})
    print('admin seeds ENG score for Bayo:', s)
    check('teacher writes ENG score (NOT assigned) single', teacher, 'POST', '/api/assessment/scores/',
          {'student': ADA, 'assessment_component': comps[ENG], 'score': 99})
    check('teacher writes ENG score (NOT assigned) bulk', teacher, 'POST', '/api/assessment/scores/bulk-upsert/',
          {'entries': [{'student_id': ADA, 'assessment_component_id': comps[ENG], 'score': 99}]})
    check('teacher lists ENG scores → no ENG rows', teacher, 'GET', f'/api/assessment/scores/?assessment_component={comps[ENG]}',
          expect='allow', data_test=lambda d: all(r.get('assessment_component') != comps[ENG] for r in rowsof(d)))
    check('teacher lists all scores → no ENG rows', teacher, 'GET', '/api/assessment/scores/',
          expect='allow', data_test=lambda d: comps[ENG] not in json.dumps(d))

# ===== Cross-tenant objects =====
QA2 = {'X-Tenant-Slug': 'qa2'}
SG = {'X-Tenant-Slug': 'sgss'}
s, d = s_parent.call('GET', '/api/academics/my-students/')
sg_student = rowsof(d)[0]['id'] if rowsof(d) else None
s, d = s_parent.call('GET', '/api/academics/terms/')
sg_term = rowsof(d)[0]['id'] if rowsof(d) else None
if sg_student:
    check('qa2 parent → sgss student id (qa2 slug)', parent, 'GET', f'/api/assessment/results/student/?student={sg_student}&term={sg_term}')
    check('qa2 admin → sgss student id (qa2 slug)', admin, 'GET', f'/api/academics/students/{sg_student}/')
    check('qa2 parent redeems nothing via sgss student', parent, 'GET', f'/api/academics/my-students/{sg_student}/')
check('sgss parent → qa2 Ada results (own slug)', s_parent, 'GET', f'/api/assessment/results/student/?student={ADA}&term={TERM}')
check('sgss teacher → qa2 Ada attendance summary (own slug)', s_teacher, 'GET', f'/api/attendance/summaries/student/?student={ADA}&term={TERM}')
if ADA_INV:
    check('sgss parent → initialize qa2 invoice (own slug)', s_parent, 'POST', '/api/finance/payments/initialize/', {'invoice': ADA_INV})

ts = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
out = HERE / 'results'
out.mkdir(exist_ok=True)
lines = [f'# IDOR / object-level checks {ts}', '', '| result | check | request | expect | status | body |', '|---|---|---|---|---|---|']
for r in rows:
    lines.append('| ' + ' | '.join(str(x).replace('|', '\\|') for x in r) + ' |')
(out / f'idor-{ts}.md').write_text('\n'.join(lines) + '\n')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows) - len(fails)} pass, {len(fails)} fail → {out / f"idor-{ts}.md"}')
