"""Accept qa2 staff invites / parent signups (tokens from the emails), store creds,
enroll 2FA where the role needs it. Usage: python3 -I onboard_qa2_users.py '<json {role: token}>'"""
import json, re, secrets, string, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'lib'))
import kowe
from kowe import Client
from totp import totp

tokens = json.loads(sys.argv[1])
ENVF = kowe.QA / '.env.staging'
pw = lambda: ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(18)) + '!7'

for role, tok in tokens.items():
    email = f'aremzy2018+qa2{role}@gmail.com'
    P = f'QA2_{role.upper()}'
    password = pw()
    with open(ENVF, 'a') as f:
        f.write(f'{P}_EMAIL={email}\n{P}_PASSWORD={password}\n')
    kowe.ENV.update({f'{P}_EMAIL': email, f'{P}_PASSWORD': password})
    c = Client(f'qa2:{role}')
    c.access = None
    c.request('GET', '/api/auth/csrf/', auth=False)
    c.csrf = next((k.value for k in c.jar if k.name == 'csrftoken'), None)
    path = '/api/memberships/parents/signup/confirm/' if role.startswith('parent') else '/api/memberships/invites/accept/'
    s, d = c.request('POST', path, {'token': tok, 'password': password, 'first_name': 'QA', 'last_name': role.title()}, auth=False)
    print(role, 'accept:', s, (d.get('detail') if isinstance(d, dict) else d))
    if s not in (200, 201):
        continue
    r = c.login()
    if r.get('needs_totp'):
        # enroll with the pre-auth token
        c.request('GET', '/api/auth/csrf/', auth=False)
        s, d = c.request('POST', '/api/auth/login/', {'email': email, 'password': password}, auth=False)
        c.csrf = d.get('csrfToken', c.csrf); c.access = d['pre_auth_token']
        s, d = c.request('POST', '/api/auth/2fa/enroll/', {})
        secret = d['secret'] if 'secret' in d else re.search(r'secret=([A-Z2-7]+)', d['config_url']).group(1)
        with open(ENVF, 'a') as f:
            f.write(f'{P}_TOTP_SECRET={secret}\n')
        s, d = c.request('POST', '/api/auth/2fa/enroll/confirm/', {'totp_code': totp(secret), 'issue_tokens': True})
        print(role, '2fa confirm:', s)
        if isinstance(d, dict) and d.get('access'):
            c.access = d['access']; c.csrf = d.get('csrfToken', c.csrf); c._save()
    else:
        print(role, 'login:', r)
