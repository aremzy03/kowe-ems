#!/usr/bin/env sh
# Container entrypoint for the Kowe API image (Dokploy).
#
# One image, three roles. SERVICE_ROLE picks which one runs:
#
#   web      (default) migrate every schema (unless RUN_MIGRATIONS=false),
#            then gunicorn on $PORT. Static files are collected at build time.
#   worker   Celery worker. CELERY_QUEUES picks the queues (default
#            'default,pdf'; production splits them: 'default' with beat and
#            'pdf' with CELERY_MAX_TASKS_PER_CHILD).
#   migrate  migrate_schemas --noinput, then exit 0 (one-off release step).
#
# Environment:
#   web      PORT (8000), WEB_CONCURRENCY (2), GUNICORN_TIMEOUT (60),
#            RUN_MIGRATIONS (true)
#   worker   CELERY_QUEUES (default,pdf), CELERY_CONCURRENCY (2),
#            CELERY_BEAT (false; true on exactly one container),
#            CELERY_MAX_TASKS_PER_CHILD (0 = off), CELERY_LOG_LEVEL (info)
#
# Any other arguments run as a plain command, e.g.
#   docker run IMAGE ./scripts/start.sh python manage.py createsuperuser
#
# Settings default to config.settings.production for every role. Override
# DJANGO_SETTINGS_MODULE only for local testing of the image.
set -eu

export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings.production}"

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

role="${SERVICE_ROLE:-web}"

migrate() {
  echo "start.sh: migrating public and tenant schemas"
  python manage.py migrate_schemas --noinput
}

case "$role" in
  web)
    # Run migrations from one place only. With more than one web replica,
    # set RUN_MIGRATIONS=false on all of them and use the migrate role.
    if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
      migrate
    else
      echo "start.sh: RUN_MIGRATIONS=false, skipping migrations"
    fi

    port="${PORT:-8000}"
    echo "start.sh: starting gunicorn on port $port"
    # --max-requests recycles workers to cap slow leaks (WeasyPrint);
    # /dev/shm keeps the worker heartbeat file off the overlay filesystem.
    exec gunicorn config.wsgi:application \
      --bind "0.0.0.0:$port" \
      --workers "${WEB_CONCURRENCY:-2}" \
      --timeout "${GUNICORN_TIMEOUT:-60}" \
      --max-requests 1000 \
      --max-requests-jitter 100 \
      --worker-tmp-dir /dev/shm \
      --access-logfile - \
      --error-logfile -
    ;;
  worker)
    queues="${CELERY_QUEUES:-default,pdf}"
    echo "start.sh: starting Celery worker on queues $queues (${DJANGO_SETTINGS_MODULE})"
    extra_args=""
    # CELERY_BEAT=true also runs the periodic jobs (CELERY_BEAT_SCHEDULE).
    # Turn it on for exactly one worker container.
    if [ "${CELERY_BEAT:-false}" = "true" ]; then
      extra_args="--beat --schedule /tmp/celerybeat-schedule"
    fi
    # Recycle a child process after N tasks (the pdf worker: WeasyPrint memory).
    max_tasks="${CELERY_MAX_TASKS_PER_CHILD:-0}"
    if [ "$max_tasks" -gt 0 ]; then
      extra_args="$extra_args --max-tasks-per-child $max_tasks"
    fi
    # Always pass -Q: the default queue is 'default', not Celery's 'celery'.
    # shellcheck disable=SC2086
    exec celery -A config worker \
      -Q "$queues" \
      --loglevel "${CELERY_LOG_LEVEL:-info}" \
      --concurrency "${CELERY_CONCURRENCY:-2}" $extra_args
    ;;
  migrate)
    migrate
    exit 0
    ;;
  *)
    echo "start.sh: unknown SERVICE_ROLE '$role' (use web, worker or migrate)" >&2
    exit 64
    ;;
esac
