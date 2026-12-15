"""Time the heavy school jobs on qa2's 'Perf 1' class (250 students, 5 arms of 50). Run seed_volume.py first."""
import json, random, sys, time, datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import SESS, Client
ids = json.loads((SESS / 'qa2_ids.json').read_text()); term = ids['term']
a = Client('qa2:admin'); rows = []
def job(name, m, p, b=None, show=lambda d: ''):
    t = time.time()
    try: s, d = a.call(m, p, b)
    except Exception as e: s, d = repr(e), {}
    dt = time.time() - t; rows.append({'job': name, 'status': s, 's': round(dt, 2)})
    print(f'{name:<46}{s}  {dt:6.2f}s  {show(d) if s in (200, 201, 202) else str(d)[:250]}', flush=True); return d
def items(p): return a.call('GET', p)[1]['results']
lv = next(c for c in items('/api/academics/class-levels/?page_size=200') if c['name'] == 'Perf 1')['id']
arms = sorted((x for x in items(f'/api/academics/arms/?class_level={lv}&page_size=200') if str(x.get('class_level')) == lv), key=lambda x: x['name'])
have = {s['name']: s['id'] for s in items('/api/academics/subjects/?page_size=200')}
subj = []
for i in range(10):
    n = f'Perf Subject {i + 1}'
    if n not in have: have[n] = a.call('POST', '/api/academics/subjects/', {'name': n, 'code': f'PF{i + 1:02d}'})[1]['id']
    subj.append(have[n])
comp = {}
for s in subj:
    st, d = a.call('GET', f'/api/assessment/components/?subject={s}&class_level={lv}&term={term}&page_size=50')
    got = [c for c in d['results'] if c['subject'] == s and c['class_level'] == lv]
    if not got:
        st, d = a.call('POST', '/api/assessment/components/set-scheme/', {'subject': s, 'class_level': lv, 'term': term, 'components': [
            {'name': n, 'weight_percentage': w, 'max_score': w} for n, w in (('CA1', '20'), ('CA2', '20'), ('Exam', '60'))]})
        assert st in (200, 201), (st, d); got = d['results']
    comp[s] = [(c['id'], float(c['max_score'])) for c in got]
day = datetime.date.today().isoformat()
def roster(arm): return [e['student'] if isinstance(e['student'], str) else e['student']['id'] for e in items(f'/api/academics/enrollments/?term={term}&class_level={lv}&arm={arm}&page_size=200')]
for k, arm in enumerate(arms[:2]):
    r = roster(arm['id']); print(arm['name'], len(r), 'students'); random.seed(k)
    job('attendance register, 50 students', 'POST', '/api/attendance/daily/bulk-upsert/', {'class_level_id': lv, 'arm_id': arm['id'], 'term_id': term, 'date': day,
        'entries': [{'student_id': x, 'status': 'present'} for x in r]}, lambda d: str({q: d.get(q) for q in ('succeeded', 'failed')}))
    for n, s in enumerate(subj):
        e = [{'student_id': x, 'assessment_component_id': c, 'score': str(round(random.uniform(.3, 1) * m, 1))} for x in r for c, m in comp[s]]
        job(f'marks, 1 subject ({len(e)} scores)', 'POST', '/api/assessment/scores/bulk-upsert/', {'entries': e}, lambda d: str({q: d.get(q) for q in ('succeeded', 'failed')}))
    scope = {'class_level': lv, 'arm': arm['id'], 'term': term}; q = '&'.join(f'{x}={y}' for x, y in scope.items())
    job('recompute results (50 x 10 subjects)', 'POST', '/api/assessment/results/recompute/', scope)
    job('broadsheet (50 x 10)', 'GET', f'/api/assessment/broadsheet/?{q}')
    job('publish results', 'POST', '/api/assessment/results/publish/', scope, lambda d: str(d)[:120])
for n, p in {'export students (2,003)': '/api/academics/exports/students/', 'export invoices': f'/api/finance/exports/invoices/?term={term}',
             'export fees owed': f'/api/finance/exports/owed/?term={term}', 'export class results': f'/api/assessment/exports/class-results/?{q}'}.items():
    t = time.time(); s, d = a.request('GET', p, raw=True); print(f'{n:<46}{s}  {time.time() - t:6.2f}s  {len(d) // 1024} KB'); rows.append({'job': n, 'status': s, 's': round(time.time() - t, 2)})
(Path(__file__).parent / 'results/heavy_jobs.json').write_text(json.dumps(rows, indent=1))
(SESS / 'perf_class.json').write_text(json.dumps({'class_level': lv, 'arms': [x['id'] for x in arms], 'subjects': subj, 'components': comp, 'roster': {x['id']: roster(x['id']) for x in arms}}))
