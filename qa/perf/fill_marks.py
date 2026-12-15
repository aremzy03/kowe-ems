"""Marks for the arms of Perf 1 that heavy_jobs.py leaves unpublished (C, D, E)."""
import json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import SESS, Client
a = Client('qa2:admin'); P = json.loads((SESS / 'perf_class.json').read_text())
for arm in P['arms'][2:]:
    ok = bad = 0
    for s in P['subjects']:
        c, d = a.call('POST', '/api/assessment/scores/bulk-upsert/', {'entries': [{'student_id': x, 'assessment_component_id': i, 'score': str(round(random.uniform(.3, 1) * m, 1))} for x in P['roster'][arm] for i, m in P['components'][s]]})
        ok += d.get('succeeded', 0); bad += d.get('failed', 0)
    print(arm[:8], 'saved', ok, 'failed', bad)
