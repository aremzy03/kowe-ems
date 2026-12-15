"""Recompute N Perf classes at once (N admins/teachers pressing the button together): recompute.py N"""
import json, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import API, SESS
import urllib.request, urllib.error
S = json.loads((SESS / 'perf.json').read_text()); P = json.loads((SESS / 'perf_class.json').read_text())
def go(arm):
    req = urllib.request.Request(API + '/api/assessment/results/recompute/', method='POST', data=json.dumps({'class_level': P['class_level'], 'arm': arm, 'term': S['ids']['term']}).encode(),
        headers={'Authorization': 'Bearer ' + S['users']['admin'], 'X-Tenant-Slug': 'qa2', 'Content-Type': 'application/json', 'Origin': 'https://qa2.kowe-staging.app', 'User-Agent': 'kowe-qa-claude/1.0'})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=110) as r: s = r.status
    except urllib.error.HTTPError as e: s = f'{e.code} {e.read()[:150]}'
    print(f'  recompute: {s} in {time.time() - t:.1f}s', flush=True)
ts = [threading.Thread(target=go, args=(a,)) for a in P['arms'][2:2 + int(sys.argv[1])]]
[t.start() for t in ts]; [t.join() for t in ts]
