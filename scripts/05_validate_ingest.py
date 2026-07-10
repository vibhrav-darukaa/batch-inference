"""Fast validation of the write half: seed a few File rows for real test-audio,
then ingest the EXISTING July-2 batch output for them. Proves ingest + Branch B
(spectrogram/metrics) + the DB write of all three outputs, without waiting on a
fresh Vertex job. Real model detections, real audio.
"""

import asyncio
import sys
import uuid

from google.cloud import storage
from sqlalchemy import text

from app.db import session_scope
from app.ingester import ingest_results

OUTPUT_PREFIX = (
    "gs://test-bucket-darukaa/test-batch-inferencing/output/"
    "prediction-bird-net-batch-model-2026_07_02T08_11_24_044Z/"
)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5


async def main():
    sc = storage.Client()
    blobs = [
        b.name
        for b in sc.list_blobs("test-bucket-darukaa", prefix="test-audio/")
        if b.name.lower().endswith(".wav") and b.size
    ][:N]

    async with session_scope() as db:
        dep = (
            await db.execute(
                text(
                    "select d.deployment_id from deployments d "
                    "join devices dev on d.device_id=dev.device_id "
                    "where dev.type='AUDIO' and d.location_id is not null limit 1"
                )
            )
        ).first()
        usr = (await db.execute(text("select user_id from users limit 1"))).first()
        ids = []
        for blob in blobs:
            fid = uuid.uuid4()
            await db.execute(
                text(
                    "insert into files (file_id,deployment_id,uploaded_by,name,url,"
                    "status,created_at,updated_at) values "
                    "(:f,:d,:u,:n,:url,'QUEUED_FOR_BATCH',now(),now())"
                ),
                {"f": fid, "d": dep[0], "u": usr[0], "n": blob.split("/")[-1], "url": blob},
            )
            ids.append(str(fid))
        await db.commit()
    print(f"seeded {len(ids)} File rows")

    async with session_scope() as db:
        succeeded, failed = await ingest_results(db, ids, OUTPUT_PREFIX, storage.Client())
    print(f"ingested: {succeeded} ok, {failed} failed")


if __name__ == "__main__":
    asyncio.run(main())
