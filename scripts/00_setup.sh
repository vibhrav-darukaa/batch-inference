#!/usr/bin/env bash
# Reuse the backend venv. It already has fastapi, sqlalchemy, asyncpg, geoalchemy2,
# google-cloud-aiplatform, google-cloud-storage, scikit-maad, matplotlib and
# soundfile. We only need to add the two libs it's missing.
set -euo pipefail

BACKEND_VENV="/Users/vibhravjha/Code/Darukaa/Product_backend/venv"

if [ ! -x "$BACKEND_VENV/bin/pip" ]; then
  echo "Backend venv not found at $BACKEND_VENV. Bring the backend up first."
  exit 1
fi

"$BACKEND_VENV/bin/pip" install pydantic-settings google-cloud-tasks pytest-asyncio

echo
echo "Setup done. Run everything with: $BACKEND_VENV/bin/python (or the run_service.sh script)."
