"""Endpoint x persona authorization matrix against staging (qa2 as the target tenant).

    python3 -I qa/security/authz_matrix.py            # full run
    python3 -I qa/security/authz_matrix.py --only teacher,parent

Expected access comes from qa/security/routes.json (dump_routes.py: each view's real
get_permissions() per method). Rules:
  * Personas that SHOULD be refused get every method, with an empty body and random
    UUIDs in the path, so a broken check yields 404/400 instead of touching real data.
  * Personas that SHOULD be allowed get GET only (no writes against real data).
Outputs qa/security/results/authz-<UTC timestamp>.{json,md}. No tokens are written.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'lib'))
import kowe  # noqa: E402
from kowe import Client  # noqa: E402

TARGET = 'qa2'
ROLES4 = {'admin', 'teacher', 'bursar', 'parent'}
PERM_ROLES = {
    'IsSchoolAdmin': {'admin'},
    'IsTeacher': {'teacher'},
    'IsBursar': {'bursar'},
    'IsParent': {'parent'},
    'IsAdminOrBursar': {'admin', 'bursar'},
    'IsSchoolMember': set(ROLES4),
    'IsAdminOrTeacher': {'admin', 'teacher'},
    'IsAdminOrTeacherOrBursar': {'admin', 'teacher', 'bursar'},
    'IsAdminOrTeacherOrParent': {'admin', 'teacher', 'parent'},
    'IsAssignedTeacherOrAdmin': {'admin', 'teacher'},
    'IsAssignedClassTeacherOrAdmin': {'admin', 'teacher'},
    'HasLinkedStudentAccess': {'parent'},
    'IsAuthenticated': set(ROLES4) | {'platform'},
    'AllowAny': set(ROLES4) | {'platform', 'anon', 'pre2fa_admin', 'xt_teacher', 'xt_parent'},
    'IsPlatformAdmin': {'platform'},
}
# Persona -> (role used for expectations, client account, slug header override)
PERSONAS = {
    'anon': ('anon', None, TARGET),
    'admin': ('admin', 'qa2:admin', None),
    'bursar': ('bursar', 'qa2:bursar', None),
    'teacher': ('teacher', 'qa2:teacher', None),
    'parent': ('parent', 'qa2:parent', None),
    'platform': ('platform', 'platform', TARGET),       # platform token pushed into a tenant
    'pre2fa_admin': ('pre2fa_admin', 'qa2:admin', None),  # password-only token
    'xt_teacher': ('xt_teacher', 'sgss:teacher', TARGET),  # other tenant's token, qa2 header
    'xt_parent': ('xt_parent', 'sgss:parent', TARGET),
}
SKIP_PATHS = {'/api/auth/login/', '/api/auth/refresh/', '/api/auth/verify/', '/api/auth/logout/'}
RATE = {'anon': 1.5}  # requests/second; default below
DEFAULT_RATE = 6.0


def allowed_roles(perms: list[str]) -> set[str]:
    sets = [PERM_ROLES.get(p) for p in perms]
    if not perms or any(s is None for s in sets):
        return None  # unknown -> not judged
    out = set.intersection(*sets)
    if 'pre2fa_admin' not in out and 'AllowAny' not in perms:
        out.discard('pre2fa_admin')
    return out


def fill(path: str) -> str:
    def sub(m):
        name = m.group(1)
        if 'schema_name' in name:
            return 'qa_nonexistent'
        if 'code' in name:
            return 'QA-NONEXISTENT'
        return str(uuid.uuid4())
    return re.sub(r'<(?:[a-z]+:)?([a-z_]+)>', sub, path)


class Persona:
    def __init__(self, key):
        self.key = key
        self.role, acct, self.slug = PERSONAS[key]
        self.client = Client(acct) if acct else None
        self.fresh_at = 0.0
        self.lock = threading.Lock()

    def ensure(self):
        if not self.client or time.time() - self.fresh_at < 480:
            return
        c = self.client
        if self.key == 'pre2fa_admin':
            # Isolated session files so the real admin session is untouched.
            c._state = kowe.SESS / 'authz_pre2fa.json'
            c.jar.filename = str(kowe.SESS / 'authz_pre2fa.cookies')
            c.access = None
            c.request('GET', '/api/auth/csrf/', auth=False)
            c.csrf = next((k.value for k in c.jar if k.name == 'csrftoken'), None)
            s, d = c.request('POST', '/api/auth/login/',
                             {'email': c.acct['email'], 'password': c.acct['password']}, auth=False)
            c.csrf = d.get('csrfToken', c.csrf)
            c.access = d['pre_auth_token']
        elif not c.refresh():
            r = c.login()
            if not r.get('ok'):
                raise SystemExit(f'{self.key}: cannot log in: {r}')
        self.fresh_at = time.time()

    def send(self, method, path):
        self.ensure()
        headers = {'X-Tenant-Slug': self.slug} if self.slug else {}
        body = None if method in ('GET', 'DELETE') else {}
        if self.client is None:
            c = Client.__new__(Client)
            c.acct = {'slug': None, 'origin': f'https://{TARGET}.kowe-staging.app'}
            c.access = c.csrf = None
            import urllib.request
            c.opener = urllib.request.build_opener()
            c._save = lambda: None
            c.jar = []
            return c.request(method, path, body, auth=False, headers=headers)
        if path.startswith('/api/platform/') and self.key == 'platform':
            headers = {}
        return self.client.request(method, path, body, headers=headers)


def verdict(should_allow: bool, status: int) -> str:
    if status == 429:
        return 'throttled'
    if status >= 500:
        return 'SERVER_ERROR'
    denied = status in (401, 403)
    if should_allow:
        return 'ok' if not denied else 'DENIED_BUT_EXPECTED_ALLOWED'
    return 'ok' if denied else 'ALLOWED_BUT_EXPECTED_DENIED'


def run_persona(p: Persona, routes, results, progress):
    rate = RATE.get(p.key, DEFAULT_RATE)
    for r in routes:
        if r['path'] in SKIP_PATHS:
            continue
        allow = allowed_roles(r['permissions'])
        if allow is None:
            continue
        should = p.role in allow
        if p.key == 'pre2fa_admin' and r.get('pre2fa'):
            should = True  # views that explicitly accept the pre-2FA token
        if should and r['method'] != 'GET':
            continue  # never write as an allowed persona
        if r['path'].startswith('/api/platform/') and p.key in ('anon',):
            pass
        path = fill(r['path'])
        t0 = time.time()
        try:
            status, body = p.send(r['method'], path)
        except Exception as e:  # network etc.
            status, body = 0, repr(e)
        snippet = json.dumps(body)[:160] if not isinstance(body, str) else body[:160]
        v = verdict(should, status) if status else 'NETWORK_ERROR'
        results.append({'persona': p.key, 'method': r['method'], 'route': r['path'], 'path': path,
                        'perms': r['permissions'], 'expected': 'allow' if should else 'deny',
                        'status': status, 'verdict': v, 'body': snippet if v != 'ok' else ''})
        progress[p.key] = progress.get(p.key, 0) + 1
        dt = time.time() - t0
        time.sleep(max(0, 1 / rate - dt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', help='comma-separated personas')
    args = ap.parse_args()
    routes = json.loads((HERE / 'routes.json').read_text())
    keys = args.only.split(',') if args.only else list(PERSONAS)
    personas = [Persona(k) for k in keys]
    for p in personas:
        p.ensure()
    results, progress = [], {}
    threads = [threading.Thread(target=run_persona, args=(p, routes, results, progress)) for p in personas]
    started = time.time()
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        time.sleep(15)
        print(f'[{int(time.time() - started)}s] ' + ' '.join(f'{k}={v}' for k, v in sorted(progress.items())), flush=True)
    for t in threads:
        t.join()

    ts = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = HERE / 'results'
    out.mkdir(exist_ok=True)
    (out / f'authz-{ts}.json').write_text(json.dumps(results, indent=1))
    bad = [r for r in results if r['verdict'] != 'ok']
    counts = {}
    for r in results:
        counts[r['verdict']] = counts.get(r['verdict'], 0) + 1
    lines = [f'# Authz matrix {ts}', '', f'Target tenant: `{TARGET}` · requests: {len(results)}', '',
             '| verdict | count |', '|---|---|'] + [f'| {k} | {v} |' for k, v in sorted(counts.items())]
    order = ['ALLOWED_BUT_EXPECTED_DENIED', 'SERVER_ERROR', 'DENIED_BUT_EXPECTED_ALLOWED', 'throttled', 'NETWORK_ERROR']
    for v in order:
        rows = [r for r in bad if r['verdict'] == v]
        if not rows:
            continue
        lines += ['', f'## {v} ({len(rows)})', '', '| persona | method | route | perms | status | body |', '|---|---|---|---|---|---|']
        for r in sorted(rows, key=lambda x: (x['route'], x['persona'])):
            body = r['body'].replace('|', '\\|').replace('\n', ' ')
            lines.append(f"| {r['persona']} | {r['method']} | `{r['route']}` | {','.join(r['perms'])} | {r['status']} | {body} |")
    (out / f'authz-{ts}.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines[:12]))
    print(f'\nReport: {out / f"authz-{ts}.md"}')


if __name__ == '__main__':
    main()
