"""After the bulk rewrite: recompute matches stored results, then time saves (one at a time, then 10 teachers at once)."""
import json, random, sys, threading, time, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import API, SESS
S = json.loads((SESS / 'perf.json').read_text()); P = json.loads((SESS / 'perf_class.json').read_text()); term = S['ids']['term']
def call(m, p, b=None):
    req = urllib.request.Request(API + p, method=m, data=json.dumps(b).encode() if b else None, headers={'Authorization': 'Bearer ' + S['users']['admin'],
        'X-Tenant-Slug': 'qa2', 'Content-Type': 'application/json', 'Origin': 'https://qa2.kowe-staging.app', 'User-Agent': 'kowe-qa-claude/1.0'})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=110) as r: s, d = r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: s, d = e.code, e.read()[:200]
    return s, d, time.time() - t
def scope(arm): return {'class_level': P['class_level'], 'arm': arm, 'term': term}
def stored(arm):
    out = {}
    for x in P['roster'][arm][:15]:
        d = call('GET', f'/api/assessment/results/student/?student={x}&term={term}')[1]
        out[x] = (d['summary']['overall_average'], d['summary']['class_position'], sorted((r['subject_code'], r['computed_score']) for r in d['subject_results']))
    return out
for arm in P['arms'][2:]:
    before = stored(arm); s, d, dt = call('POST', '/api/assessment/results/recompute/', scope(arm)); after = stored(arm)
    print(f"recompute {s} {dt:.2f}s, {d['students']} students, {d['subjects']} subjects; 15 pupils same as the old code: {before == after}")
def entries(arm, subj): return {'entries': [{'student_id': x, 'assessment_component_id': c, 'score': str(round(random.uniform(.3, 1) * m, 1))} for x in P['roster'][arm] for c, m in P['components'][subj]]}
ts = []
for subj in P['subjects']:
    s, d, dt = call('POST', '/api/assessment/scores/bulk-upsert/', entries(P['arms'][2], subj)); ts.append(dt); assert s == 200 and d['succeeded'] == 150, (s, d)
print('save 150 marks, one at a time:', ' '.join(f'{t:.2f}' for t in ts))
res = []
def go(arm, subj): res.append(call('POST', '/api/assessment/scores/bulk-upsert/', entries(arm, subj)))
th = [threading.Thread(target=go, args=(P['arms'][3], q)) for q in P['subjects']]; [t.start() for t in th]; [t.join() for t in th]
print('10 teachers at once:', ' '.join(f'{s}/{dt:.2f}' for s, d, dt in sorted(res, key=lambda r: r[2])))
