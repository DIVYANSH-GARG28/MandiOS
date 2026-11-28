#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:-demo}" # demo | pilot

echo "======================================================================"
echo " MandiFlow OS — macOS Setup & Startup (mode: ${MODE})"
echo "======================================================================"

if [ ! -d "${ROOT_DIR}/backend/.venv" ]; then
  echo "[1/4] Creating Python virtual environment..."
  python3 -m venv "${ROOT_DIR}/backend/.venv"
  "${ROOT_DIR}/backend/.venv/bin/pip" install --upgrade pip
  "${ROOT_DIR}/backend/.venv/bin/pip" install -r "${ROOT_DIR}/backend/requirements.txt"
fi

if [ ! -d "${ROOT_DIR}/frontend/node_modules" ]; then
  echo "[2/4] Installing frontend dependencies..."
  npm --prefix "${ROOT_DIR}/frontend" install
fi

echo "[3/4] Running database migrations (${MODE} mode)..."
"${ROOT_DIR}/backend/.venv/bin/python" "${ROOT_DIR}/scripts/mandiflow_cli.py" init-db --mode "${MODE}"

echo "[4/4] Starting FastAPI (127.0.0.1:8000) and Vite (127.0.0.1:5173)..."
if [ "${MODE}" = "pilot" ]; then
  export APP_ENV="development"
  export ALLOW_DEMO_SEED="false"
else
  export APP_ENV="development"
  export ALLOW_DEMO_SEED="true"
fi

(
  cd "${ROOT_DIR}/backend"
  exec "${ROOT_DIR}/backend/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000 --reload
) &
BACK_PID=$!

cleanup() {
  kill "${BACK_PID}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

cd "${ROOT_DIR}/frontend"
npm run dev -- --host 127.0.0.1 --port 5173
