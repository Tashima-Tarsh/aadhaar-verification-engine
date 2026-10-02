#!/usr/bin/env sh
set -eu

python scripts/init_demo_db.py
python scripts/create_demo_tenant.py

celery -A src.workers.tasks worker   --loglevel=info   -Q aadhaar_verification   --concurrency=1 &
CELERY_PID=$!

cleanup() {
  kill -TERM "$CELERY_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

exec uvicorn src.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1
