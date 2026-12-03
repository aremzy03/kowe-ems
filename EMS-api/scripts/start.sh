#!/usr/bin/env sh
# Container entrypoint for the EMS API image.
#
# One image, two processes. SERVICE_ROLE picks which one runs:
#
#   web     (default) migrate every schema, collect static files, then gunicorn
#   worker  Celery worker for notifications (no migrations, no static files)
#
# Any other arguments run as a plain command, e.g.
#   docker run IMAGE ./scripts/start.sh python manage.py createsuperuser
#
# Settings default to config.settings.production for both roles. Override
# DJANGO_SETTINGS_MODULE only for local testing of the image.
set -eu

export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings.production}"

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

role="${SERVICE_ROLE:-web}"

case "$role" in
  web)
    # Run migrations from one place only. With more than one web replica,
    # set RUN_MIGRATIONS=false on all but one (or run them as a release step).
    if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
      echo "start.sh: migrating public and tenant schemas"
      python manage.py migrate_schemas --noinput
    else
      echo "start.sh: RUN_MIGRATIONS=false, skipping migrations"
    fi

    echo "start.sh: collecting static files"
    python manage.py collectstatic --noinput

    echo "start.sh: starting gunicorn on port ${PORT:-80}"
    exec gunicorn config.wsgi:application \
      --bind "0.0.0.0:${PORT:-80}" \
      --workers "${WEB_CONCURRENCY:-2}" \
      --timeout "${GUNICORN_TIMEOUT:-60}" \
      --access-logfile - \
      --error-logfile -
    ;;
  worker)
    echo "start.sh: starting Celery worker (${DJANGO_SETTINGS_MODULE})"
    # CELERY_BEAT=true also runs the periodic jobs (CELERY_BEAT_SCHEDULE).
    # Turn it on for exactly one worker container.
    beat_args=""
    if [ "${CELERY_BEAT:-false}" = "true" ]; then
      beat_args="--beat --schedule /tmp/celerybeat-schedule"
    fi
    # shellcheck disable=SC2086
    exec celery -A config worker \
      --loglevel "${CELERY_LOG_LEVEL:-info}" \
      --concurrency "${CELERY_CONCURRENCY:-2}" $beat_args
    ;;
  *)
    echo "start.sh: unknown SERVICE_ROLE '$role' (use web or worker)" >&2
    exit 64
    ;;
esac
