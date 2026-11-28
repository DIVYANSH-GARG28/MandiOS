#!/usr/bin/env bash
set -euo pipefail

mkdir -p /app/data "${WHISPER_CACHE_DIR:-/home/user/.cache/mandiflow/whisper}" "${SEMANTIC_CACHE_DIR:-/home/user/.cache/mandiflow/semantic}"

# Generate a persistent random SECRET_KEY inside container data dir if none provided via environment
if [ -z "${SECRET_KEY:-}" ]; then
  if [ "${APP_ENV:-development}" = "production" ]; then
    echo "ERROR: APP_ENV=production requires SECRET_KEY (>= 32 chars) in environment secrets." >&2
    exit 1
  fi
  SECRET_FILE="/app/data/.secret_key"
  if [ ! -f "${SECRET_FILE}" ]; then
    python -c "import secrets; print(secrets.token_hex(32), end='')" > "${SECRET_FILE}"
  fi
  SECRET_KEY="$(cat "${SECRET_FILE}")"
  export SECRET_KEY
fi

cd /app/backend
echo "[entrypoint] Applying database migrations..."
alembic upgrade head

echo "[entrypoint] Launching MandiFlow OS on 0.0.0.0:${PORT:-7860}..."
exec uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-7860}" --workers 1
