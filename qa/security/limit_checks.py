"""Sign-in limits on staging. Uses made-up emails, so no one is locked out and no email is sent (except the teacher's password-change check)."""
import json, sys, time, urllib.error, urllib.request
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import API, Client
run = int(time.time())
def post(path, body, **h):
    req = urllib.request.Request(API + path, method='POST', data=json.dumps(body).encode(), headers={'X-Tenant-Slug': 'qa2', 'Content-Type': 'application/json',
        'Origin': 'https://qa2.kowe-staging.app', 'User-Agent': 'kowe-qa-claude/1.0', **h})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, r.read().decode()[:160]
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:160]
def wait(): time.sleep(62)
login = lambda i, **h: post('/api/auth/login/', {'email': f'limit-{run}-{i}@example.com', 'password': 'wrong-1'}, **h)
t = time.time(); r = [login(i)[0] for i in range(20)]; print(f'20 people on one connection in {time.time() - t:.0f}s:', dict(Counter(r)))
wait()
t = time.time(); r = []
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(4) as ex: r = list(ex.map(login, range(100, 170)))
print(f'70 attempts in {time.time() - t:.0f}s:', dict(Counter(x[0] for x in r)), next((x[1] for x in r if x[0] == 429), ''))
print('while blocked, fake X-Forwarded-For:', login(999, **{'X-Forwarded-For': '198.51.100.77'})[0])
wait()
r = [post('/api/auth/login/', {'email': f'lock-{run}@example.com', 'password': 'wrong-1'}) for _ in range(11)]; print('same account, 11 wrong passwords:', [x[0] for x in r], r[-1][1]); print('another account right after:', login('b')[0])
r = [post('/api/auth/password/reset/', {'email': f'reset-{run}@example.com'})[0] for _ in range(6)]; print('6 reset emails to one address:', r, '| another address:', post('/api/auth/password/reset/', {'email': f'reset2-{run}@example.com'})[0])
c = Client('qa2:teacher'); c.call('GET', '/api/auth/me/')
print('teacher, 6 wrong current passwords:', [c.request('POST', '/api/auth/password/change/', {'current_password': 'wrong-1', 'new_password': 'Another-Horse-71'})[0] for _ in range(6)])
