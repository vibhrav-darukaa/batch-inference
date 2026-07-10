"""The service's HTTP surface.

Three endpoints:
 - POST /jobs             the backend calls this on the upload button-press
 - POST /jobs/{id}/poll   Cloud Tasks calls this back until the job is done
 - GET  /jobs/{id}        status, for the backend/frontend to read

The heavy lifting lives in manifest/submitter/poller/ingester; this file is the
orchestration glue and the DB bookkeeping around each step.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update

from app import ingester, manifest, poller, submitter
from app.config import settings
from app.db import session_scope
from app.models import BatchInferenceJob, File

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("batch.main")

app = FastAPI(title="Batch Inference Service")


def _storage_client():
    from google.cloud import storage

    return storage.Client(project=settings.gcp_project_id)


class RunJobRequest(BaseModel):
    file_ids: list[str]


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/jobs")
async def create_job(req: RunJobRequest) -> dict:
    """Build a manifest for the given files, submit a batch job, start polling."""
    if not req.file_ids:
        raise HTTPException(status_code=400, detail="file_ids is required")

    run_id = submitter.make_run_id()
    storage_client = _storage_client()

    async with session_scope() as db:
        entries, skipped = await manifest.build_entries(
            db, req.file_ids, settings.audio_bucket
        )
        if not entries:
            raise HTTPException(
                status_code=422,
                detail="no files could be resolved to a location; nothing to submit",
            )

        manifest_uri = submitter.manifest_uri_for(run_id)
        output_prefix = submitter.output_prefix_for(run_id)
        manifest.write_manifest_jsonl(entries, manifest_uri, storage_client)

        job = submitter.submit_batch_job(
            manifest_uri=manifest_uri,
            output_prefix=output_prefix,
            display_name=f"birdnet-batch-{run_id}",
        )

        resolved_ids = [e.file_id for e in entries]
        job_row = BatchInferenceJob(
            run_id=run_id,
            vertex_job_resource_name=job.resource_name,
            vertex_job_name=job.name,
            state="SUBMITTED",
            manifest_uri=manifest_uri,
            output_prefix=output_prefix,
            file_ids=resolved_ids,
            total_files=len(resolved_ids),
            submitted_at=func.now(),
        )
        db.add(job_row)

        # Resolved files are in flight; unresolved ones can never be processed.
        await db.execute(
            update(File).where(File.file_id.in_(resolved_ids)).values(
                status=settings.status_running
            )
        )
        if skipped:
            await db.execute(
                update(File).where(File.file_id.in_(skipped)).values(
                    status=settings.status_failed
                )
            )
        await db.commit()
        job_id = str(job_row.job_id)

    poller.enqueue_poll(job_id)
    return {"job_id": job_id, "submitted": len(resolved_ids), "skipped": len(skipped)}


@app.post("/jobs/{job_id}/poll")
async def poll_job(job_id: str) -> dict:
    """One poll step. Ingest on success, mark failed on failure, else reschedule."""
    async with session_scope() as db:
        job_row = (
            await db.execute(
                select(BatchInferenceJob).where(BatchInferenceJob.job_id == job_id)
            )
        ).scalar_one_or_none()
        if job_row is None:
            raise HTTPException(status_code=404, detail="job not found")

        if job_row.state in ("INGESTED", "FAILED"):
            return {"job_id": job_id, "state": job_row.state, "done": True}

        state = poller.get_job_state(job_row.vertex_job_resource_name)

        if state == poller.TERMINAL_SUCCESS:
            succeeded, failed = await ingester.ingest_results(
                db, job_row.file_ids, job_row.output_prefix, _storage_client()
            )
            job_row.state = "INGESTED"
            job_row.succeeded_files = succeeded
            job_row.failed_files = failed
            job_row.completed_at = func.now()
            await db.commit()
            return {"job_id": job_id, "state": "INGESTED", "done": True}

        if state in poller.TERMINAL_FAILURE:
            await db.execute(
                update(File).where(File.file_id.in_(job_row.file_ids)).values(
                    status=settings.status_failed
                )
            )
            job_row.state = "FAILED"
            job_row.error = f"vertex job {state}"
            job_row.completed_at = func.now()
            await db.commit()
            return {"job_id": job_id, "state": "FAILED", "done": True}

        # Still running.
        job_row.state = "RUNNING"
        await db.commit()

    poller.enqueue_poll(job_id)
    return {"job_id": job_id, "state": "RUNNING", "done": False}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    async with session_scope() as db:
        job_row = (
            await db.execute(
                select(BatchInferenceJob).where(BatchInferenceJob.job_id == job_id)
            )
        ).scalar_one_or_none()
        if job_row is None:
            raise HTTPException(status_code=404, detail="job not found")
        return {
            "job_id": str(job_row.job_id),
            "state": job_row.state,
            "total_files": job_row.total_files,
            "succeeded_files": job_row.succeeded_files,
            "failed_files": job_row.failed_files,
            "vertex_job_name": job_row.vertex_job_name,
            "error": job_row.error,
        }
