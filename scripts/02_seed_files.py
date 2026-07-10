"""Create mock File rows for the demo.

Points them at audio that already exists in the test bucket (test-audio/), tied to
a real AUDIO deployment in the local DB so the lat/lon lookup resolves. Marks them
QUEUED_FOR_BATCH and prints the file_ids plus a curl to fire the job. This is the
fast validation path; the full-stack path uploads through the frontend instead.

Run (from the service dir):
  AUDIO_BUCKET=test-bucket-darukaa \
  DATABASE_URL=postgresql+asyncpg://postgres:admin@localhost:5432/mrv_database_local \
  /path/to/Product_backend/venv/bin/python scripts/02_seed_files.py 20
"""

import asyncio
import json
import sys
import uuid

from google.cloud import storage
from sqlalchemy import text

from app.db import session_scope

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
BUCKET = "test-bucket-darukaa"
PREFIX = "test-audio/"


async def main():
    client = storage.Client()
    blobs = [
        b.name
        for b in client.list_blobs(BUCKET, prefix=PREFIX)
        if b.name.lower().endswith(".wav") and b.size and b.size > 0
    ][:N]
    if not blobs:
        print(f"No usable audio under gs://{BUCKET}/{PREFIX}")
        return

    async with session_scope() as db:
        dep = (
            await db.execute(
                text(
                    "select d.deployment_id from deployments d "
                    "join devices dev on d.device_id = dev.device_id "
                    "where dev.type = 'AUDIO' and d.location_id is not null limit 1"
                )
            )
        ).first()
        usr = (await db.execute(text("select user_id from users limit 1"))).first()
        if not dep or not usr:
            print("Need at least one AUDIO deployment (with a location) and one user in the DB.")
            return
        deployment_id, uploaded_by = dep[0], usr[0]

        ids = []
        for blob in blobs:
            fid = uuid.uuid4()
            await db.execute(
                text(
                    "insert into files "
                    "(file_id, deployment_id, uploaded_by, name, url, status, created_at, updated_at) "
                    "values (:fid, :dep, :usr, :name, :url, 'QUEUED_FOR_BATCH', now(), now())"
                ),
                {
                    "fid": fid,
                    "dep": deployment_id,
                    "usr": uploaded_by,
                    "name": blob.split("/")[-1],
                    "url": blob,
                },
            )
            ids.append(str(fid))
        await db.commit()

    print(f"Seeded {len(ids)} File rows on deployment {deployment_id}.")
    print("\nFire the job:")
    print(
        "  curl -s -X POST http://127.0.0.1:8080/jobs "
        f"-H 'Content-Type: application/json' -d '{json.dumps({'file_ids': ids})}'"
    )


if __name__ == "__main__":
    asyncio.run(main())
