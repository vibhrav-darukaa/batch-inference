#!/usr/bin/env bash
# Create the batch_inference_job table on the LOCAL DB only. Never point this at
# dev/staging/prod. The prod version is Harsh-reviewed, applied separately.
set -euo pipefail

export PATH="/usr/local/opt/postgresql@17/bin:$PATH"
export PGPASSWORD="${PGPASSWORD:-admin}"

DB="${1:-mrv_database_local}"
SQL="$(cd "$(dirname "$0")/.." && pwd)/migrations/001_create_batch_inference_job.sql"

case "$DB" in
  *prod*|*staging*|*dev*)
    echo "Refusing to run against '$DB'. This script is local-only."
    exit 1 ;;
esac

echo "Applying $SQL to $DB (local) ..."
psql -h localhost -U postgres -d "$DB" -f "$SQL"
echo "Done. Verify: psql -h localhost -U postgres -d $DB -c '\\d batch_inference_job'"
