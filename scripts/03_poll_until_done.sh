#!/usr/bin/env bash
# Poll a job until it finishes. Locally the auto-reschedule Cloud Task isn't set up,
# so we drive the poll by hand. Pass the job_id that POST /jobs returned.
set -euo pipefail

JOB_ID="${1:?usage: 03_poll_until_done.sh <job_id>}"
URL="http://127.0.0.1:8080/jobs/$JOB_ID/poll"

while true; do
  RESP="$(curl -s -X POST "$URL")"
  echo "$(date '+%H:%M:%S')  $RESP"
  echo "$RESP" | grep -q '"done":true' && break
  echo "$RESP" | grep -q '"done": true' && break
  sleep 60
done
echo "Job finished."
