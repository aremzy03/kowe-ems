"""Per-email login lockout on qa2 parent2, with timestamps. Locks that account for the lockout window.
    python3 -I qa/security/login_lockout.py"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
from kowe import Client

c = Client('qa2:parent2')
email, good = c.acct['email'], c.acct['password']
c.access = None
c.request('GET', '/api/auth/csrf/', auth=False)
c.csrf = next((k.value for k in c.jar if k.name == 'csrftoken'), None)
start = time.time()


def attempt(label, password):
    while True:
        s, d = c.request('POST', '/api/auth/login/', {'email': email, 'password': password}, auth=False)
        detail = 'LOGGED IN' if isinstance(d, dict) and d.get('access') else json.dumps(d)[:160]
        print(f'{time.strftime("%H:%M:%S", time.gmtime())} +{time.time() - start:4.0f}s {label:12} {s} {detail}', flush=True)
        # IP throttle: wait and retry. Account lockout answers are kept as the result.
        if s == 429 and 'throttled' in detail and 'Expected available' in detail and time.time() - start < 400 and label != 'CORRECT':
            time.sleep(13)
            continue
        return s


for i in range(1, 11):
    attempt(f'wrong #{i}', 'Wrong-pass-123')
    time.sleep(13)
attempt('CORRECT', good)
print(f'total {time.time() - start:.0f}s (window is 15 min)')
