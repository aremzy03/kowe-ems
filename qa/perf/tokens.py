"""Write fresh access tokens for k6 to qa/.sessions/perf.json (git-ignored, valid 15 minutes)."""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import API, SESS, Client

out = {'api': API, 'ids': json.loads((SESS / 'qa2_ids.json').read_text()), 'users': {}}
for role in ('admin', 'bursar', 'teacher', 'parent', 'parent2'):
    c = Client(f'qa2:{role}')
    if not c.refresh():
        r = c.login()
        if not r['ok']:
            sys.exit(f'{role}: {r}')
        time.sleep(26)  # login and 2FA share 5 requests/min per IP
    out['users'][role] = c.access
p = SESS / 'perf.json'
p.write_text(json.dumps(out)); os.chmod(p, 0o600)
print('tokens for', ', '.join(out['users']))
