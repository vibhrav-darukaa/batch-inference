#!/usr/bin/env bash
# Start the batch service on :8080, pointed at the test bucket and the local DB.
set -euo pipefail

cd "$(dirname "$0")/.."
VENV="/Users/vibhravjha/Code/Darukaa/Product_backend/venv"

export AUDIO_BUCKET="${AUDIO_BUCKET:-test-bucket-darukaa}"
export WORK_BUCKET="${WORK_BUCKET:-test-bucket-darukaa}"
export WORK_PREFIX="${WORK_PREFIX:-batch-inference}"
export DATABASE_URL="${DATABASE_URL:-postgresql+asyncpg://postgres:admin@localhost:5432/mrv_database_local}"

echo "audio/work bucket: $AUDIO_BUCKET"
echo "db:               $DATABASE_URL"
PYTHONPATH=. "$VENV/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8080
