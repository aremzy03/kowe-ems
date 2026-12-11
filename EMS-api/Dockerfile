# Kowe API image for Dokploy. One image runs the api, worker and pdf-worker
# apps (SERVICE_ROLE, see scripts/start.sh). Local compose overrides the
# command to runserver / a local-settings worker.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    PORT=8000

WORKDIR /app

# libpq: Postgres client. WeasyPrint (report cards) needs Pango + friends —
# package list from https://doc.courtbouillon.org/weasyprint/stable/first_steps.html
# (Debian ≥ 11 / python:*-slim). fonts-dejavu-core avoids blank-glyph PDFs.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpq5 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz-subset0 \
        libgdk-pixbuf-2.0-0 \
        libffi8 \
        shared-mime-info \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chmod +x scripts/start.sh scripts/healthcheck.sh

# Static files are baked into the image (WhiteNoise serves them). The dummy
# values exist only for this RUN step so production settings import;
# collectstatic never opens the database, and none of them end up in the
# image environment.
RUN SECRET_KEY=build-only \
    JWT_SIGNING_KEY=build-only-not-a-real-signing-key-0000 \
    DB_NAME=x DB_USER=x DB_PASSWORD=x STORAGE_BACKEND=filesystem \
    python manage.py collectstatic --noinput

# Non-root runtime user. /app stays owned by root and read-only to it:
# nothing there is written at runtime. Its home directory holds
# fontconfig's cache (WeasyPrint); beat's schedule goes to /tmp.
RUN useradd --uid 10001 --create-home --home-dir /home/kowe --shell /usr/sbin/nologin kowe
USER kowe

# Dokploy/Traefik route to container port 8000; gunicorn binds $PORT.
EXPOSE 8000

# Liveness for the web role (GET /api/health/); a no-op success for workers.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["./scripts/healthcheck.sh"]

# Short git sha from CI (--build-arg GIT_SHA=...). /api/health/ and PostHog
# report it; the deploy workflow waits until the API serves this release.
# Last, so a new sha never invalidates the dependency layers above.
ARG GIT_SHA=dev
ENV KOWE_RELEASE=$GIT_SHA

# SERVICE_ROLE=web (default): migrate every schema, then gunicorn.
# SERVICE_ROLE=worker: Celery worker (CELERY_QUEUES, CELERY_BEAT).
# SERVICE_ROLE=migrate: migrate every schema and exit.
CMD ["./scripts/start.sh"]
