"""Minimal staging API client for QA scripts (stdlib only).

Reads qa/.env.staging. Sessions (cookies + access token) are cached in
qa/.sessions/<name>.json, which git ignores. Never prints secrets.

    python3 qa/lib/kowe.py login platform [TOTP]
    python3 qa/lib/kowe.py login sgss:admin [TOTP]
    python3 qa/lib/kowe.py get platform /api/platform/tenants/
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

QA = Path(__file__).resolve().parent.parent
if str(QA / 'lib') not in sys.path:  # works under python -I too
    sys.path.insert(0, str(QA / 'lib'))
SESS = QA / '.sessions'


def load_env(path: Path = QA / '.env.staging') -> dict:
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            env[k] = v
    return env


ENV = load_env()
API = ENV['STAGING_API']
UA = ENV.get('QA_USER_AGENT', 'kowe-qa-claude/1.0')


def account(name: str) -> dict:
    """'platform' or '<slug>:<role>' -> creds, tenant slug, frontend origin."""
    if name == 'platform':
        return {
            'email': ENV['PLATFORM_ADMIN_EMAIL'],
            'password': ENV['PLATFORM_ADMIN_PASSWORD'],
            'slug': None,
            'origin': ENV['STAGING_PLATFORM'],
        }
    slug, role = name.split(':')
    p = f'{slug.upper()}_{role.upper()}'
    return {
        'email': ENV[f'{p}_EMAIL'],
        'password': ENV[f'{p}_PASSWORD'],
        'totp_secret': ENV.get(f'{p}_TOTP_SECRET') or None,
        'slug': slug,
        'origin': f'https://{slug}.kowe-staging.app',
    }


class Client:
    def __init__(self, name: str):
        self.name = name
        self.acct = account(name)
        self.jar = http.cookiejar.LWPCookieJar(str(SESS / f'{name.replace(":", "_")}.cookies'))
        self.access: str | None = None
        self.csrf: str | None = None
        self._state = SESS / f'{name.replace(":", "_")}.json'
        SESS.mkdir(mode=0o700, exist_ok=True)
        if self._state.exists():
            st = json.loads(self._state.read_text())
            self.access, self.csrf = st.get('access'), st.get('csrf')
            try:
                self.jar.load(ignore_discard=True)
            except FileNotFoundError:
                pass
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _save(self):
        self.jar.save(ignore_discard=True)
        self._state.write_text(json.dumps({'access': self.access, 'csrf': self.csrf}))
        os.chmod(self._state, 0o600)

    def request(self, method: str, path: str, body=None, *, auth=True, headers=None, raw=False):
        h = {'User-Agent': UA, 'Origin': self.acct['origin'], 'Accept': 'application/json'}
        if self.acct['slug']:
            h['X-Tenant-Slug'] = self.acct['slug']
        if auth and self.access:
            h['Authorization'] = f'Bearer {self.access}'
        if self.csrf:
            h['X-CSRFToken'] = self.csrf
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h['Content-Type'] = 'application/json'
        h.update(headers or {})
        req = urllib.request.Request(API + path, data=data, headers=h, method=method)
        try:
            with self.opener.open(req, timeout=60) as r:
                status, payload = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, payload = e.code, e.read()
        self._save()
        if raw:
            return status, payload
        try:
            return status, json.loads(payload or b'null')
        except ValueError:
            return status, payload[:500].decode(errors='replace')

    def login(self, totp: str | None = None) -> dict:
        self.access = None
        self.request('GET', '/api/auth/csrf/', auth=False)
        self.csrf = next((c.value for c in self.jar if c.name == 'csrftoken'), None)
        s, d = self.request('POST', '/api/auth/login/',
                            {'email': self.acct['email'], 'password': self.acct['password']}, auth=False)
        if s != 200:
            return {'ok': False, 'status': s, 'detail': d}
        self.csrf = d.get('csrfToken', self.csrf)
        if d.get('requires_2fa'):
            if not totp and self.acct.get('totp_secret'):
                from totp import totp as gen
                totp = gen(self.acct['totp_secret'])
            if not totp:
                return {'ok': False, 'needs_totp': True, 'enrollment_required': d.get('enrollment_required')}
            pre = d['pre_auth_token']
            s, d = self.request('POST', '/api/auth/2fa/verify/',
                                {'pre_auth_token': pre, 'totp_code': totp}, auth=False)
            if s == 400 and self.acct.get('totp_secret'):
                # Code already used in this 30 s window (replay guard): wait for the next one.
                import time
                from totp import totp as gen
                time.sleep(30 - time.time() % 30 + 1)
                s, d = self.request('POST', '/api/auth/2fa/verify/',
                                    {'pre_auth_token': pre, 'totp_code': gen(self.acct['totp_secret'])}, auth=False)
            if s != 200:
                return {'ok': False, 'status': s, 'detail': d}
            self.csrf = d.get('csrfToken', self.csrf)
        self.access = d['access']
        self._save()
        return {'ok': True, 'role': d.get('role')}

    def refresh(self) -> bool:
        s, d = self.request('POST', '/api/auth/refresh/', {}, auth=False)
        if s == 200 and isinstance(d, dict) and d.get('access'):
            self.access = d['access']
            self.csrf = d.get('csrfToken', self.csrf)
            self._save()
            return True
        return False

    def call(self, method: str, path: str, body=None, **kw):
        """Request; on 401 try one refresh and retry."""
        s, d = self.request(method, path, body, **kw)
        if s == 401 and self.refresh():
            s, d = self.request(method, path, body, **kw)
        return s, d


def main(argv):
    cmd, name, *rest = argv
    c = Client(name)
    if cmd == 'login':
        print(json.dumps(c.login(rest[0] if rest else None)))
    elif cmd in ('get', 'delete'):
        s, d = c.call(cmd.upper(), rest[0])
        print(s)
        print(json.dumps(d, indent=2)[:6000] if not isinstance(d, str) else d)
    elif cmd in ('post', 'patch', 'put'):
        s, d = c.call(cmd.upper(), rest[0], json.loads(rest[1]) if len(rest) > 1 else {})
        print(s)
        print(json.dumps(d, indent=2)[:6000] if not isinstance(d, str) else d)


if __name__ == '__main__':
    main(sys.argv[1:])
