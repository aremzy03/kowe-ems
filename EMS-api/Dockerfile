# CapRover-compatible image. Local compose overrides the command to runserver /
# a local-settings worker; production runs scripts/start.sh.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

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
RUN chmod +x scripts/start.sh

# CapRover routes to container port 80; gunicorn binds $PORT (default 80).
EXPOSE 80

# SERVICE_ROLE=web (default): migrate every schema, collectstatic, gunicorn.
# SERVICE_ROLE=worker: Celery worker with production settings.
# See scripts/start.sh.
CMD ["./scripts/start.sh"]
