#!/usr/bin/env bash
# Onboarding playbook (EMS-Onboarding-Playbook.md): setup checklist, class
# preset, parent invites and signup with codes. Logs the admin in (Auth/01-02)
# and runs the Onboarding folder against an existing school.
#
# Requires Django on {{baseUrl}} with config.settings.local (console WhatsApp
# backend, DEBUG on so parent signup echoes confirm_url).
# Safe to run more than once: the preset adds nothing the second time, and
# Send / slips accept 400 once every parent has been reached.
# Does not start Celery. Without a worker, invites stay queued.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

: "${ADMIN_EMAIL:?Set ADMIN_EMAIL in bruno/.env}"
: "${ADMIN_PASSWORD:?Set ADMIN_PASSWORD in bruno/.env}"
: "${ADMIN_TOTP_SECRET:?Set ADMIN_TOTP_SECRET in bruno/.env (enrolled admin TOTP)}"

echo "Running admin login + Onboarding folder against Local…"
bru run \
  "Auth/01 Login Admin.bru" \
  "Auth/02 2FA Verify Admin.bru" \
  "Onboarding" \
  -r \
  --env Local \
  --sandbox=developer \
  --bail \
  "$@"

echo "Onboarding Bruno sequence complete."
echo "Not exercised here: WhatsApp template approval in Meta, a Celery worker, and redeeming real codes"
echo "(signup uses ZZZZZZZZ, which always lands in not_linked; real codes are covered by the API tests)."
