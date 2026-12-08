#!/usr/bin/env sh
# Docker HEALTHCHECK for the Kowe API image.
#
# web: GET http://127.0.0.1:$PORT/api/health/ (Host: localhost, which must be
# in ALLOWED_HOSTS). Liveness only: a DB or Redis outage should not make
# Docker restart a healthy gunicorn; /api/health/ready/ covers those.
# Any other role (worker, migrate) has no HTTP port: always healthy.
set -eu

if [ "${SERVICE_ROLE:-web}" != "web" ]; then
  exit 0
fi

exec python -c "
import sys, urllib.request
req = urllib.request.Request('http://127.0.0.1:${PORT:-8000}/api/health/', headers={'Host': 'localhost'})
try:
    with urllib.request.urlopen(req, timeout=4) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception as exc:
    print(exc, file=sys.stderr)
    sys.exit(1)
"
