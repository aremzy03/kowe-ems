"""Run inside EMS-api with its venv:
   cd EMS-api && PYTHONPATH=. DJANGO_SETTINGS_MODULE=config.settings.local .venv/bin/python ../qa/security/dump_routes.py > ../qa/security/routes.json
Emits [{path, view, method, action, permissions:[...], pre2fa}] using each view's real get_permissions()."""
import json, re
import django
django.setup()
from django.urls import get_resolver, URLResolver
from rest_framework.test import APIRequestFactory
from rest_framework.request import Request

rf = APIRequestFactory()
out = []


def walk(ps, pre=''):
    for p in ps:
        if isinstance(p, URLResolver):
            yield from walk(p.url_patterns, pre + str(p.pattern))
        else:
            yield pre + str(p.pattern), p


def clean(path):
    path = path.replace('^', '').replace('$', '')
    path = re.sub(r'\(\?P<([a-z_]+)>[^)]*\)', r'<\1>', path)
    return '/' + path


for raw, p in walk(get_resolver().url_patterns):
    if not raw.startswith('api/') and not raw.startswith('^api/'):
        continue
    if 'format' in raw or raw.endswith('\\.(?P<format>[a-z0-9]+)/?$'):
        continue
    cb = p.callback
    cls = getattr(cb, 'cls', None)
    if cls is None:
        continue
    actions = getattr(cb, 'actions', None)
    initkwargs = getattr(cb, 'initkwargs', {}) or {}
    path = clean(raw)
    if actions:
        methods = {m.upper(): a for m, a in actions.items()}
    else:
        methods = {m.upper(): None for m in ('get', 'post', 'put', 'patch', 'delete') if hasattr(cls, m)}
    for method, action in methods.items():
        if method in ('HEAD', 'OPTIONS'):
            continue
        view = cls(**initkwargs)
        view.action = action
        view.args, view.kwargs = (), {}
        req = getattr(rf, method.lower())(path)
        view.request = Request(req)
        view.format_kwarg = None
        try:
            perms = [type(x).__name__ for x in view.get_permissions()]
        except Exception as e:  # noqa
            perms = [f'ERROR:{e.__class__.__name__}']
        out.append({'path': path, 'view': cls.__name__, 'method': method, 'action': action,
                    'permissions': perms, 'pre2fa': bool(getattr(cls, 'allow_pre_2fa_token', False))})

print(json.dumps(out, indent=1))
