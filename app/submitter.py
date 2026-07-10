"""Submitting a Vertex batch job.

`model.batch_predict(...)` args are the ones proven in batch-test-4 (checked
against google-cloud-aiplatform's signature). The aiplatform import is inside the
function so the pure helpers here stay importable without GCP creds present.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import uuid4

from app.config import settings

logger = logging.getLogger("batch.submitter")


def make_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid4().hex[:8]}"


def manifest_uri_for(run_id: str) -> str:
    return f"gs://{settings.work_bucket}/{settings.work_prefix}/{run_id}/manifest.jsonl"


def output_prefix_for(run_id: str) -> str:
    return f"gs://{settings.work_bucket}/{settings.work_prefix}/{run_id}/output/"


def submit_batch_job(*, manifest_uri: str, output_prefix: str, display_name: str):
    """Submit the job (async) and return the aiplatform job handle."""
    from google.cloud import aiplatform

    aiplatform.init(project=settings.gcp_project_id, location=settings.gcp_region)
    model = aiplatform.Model(settings.batch_model_resource_name)
    job = model.batch_predict(
        job_display_name=display_name,
        gcs_source=[manifest_uri],
        instances_format="jsonl",
        gcs_destination_prefix=output_prefix,
        predictions_format="jsonl",
        machine_type=settings.machine_type,
        starting_replica_count=settings.starting_replica_count,
        max_replica_count=settings.max_replica_count,
        service_account=settings.vertex_service_account,
        sync=False,
    )
    job.wait_for_resource_creation()
    logger.info("submitted batch job %s", job.resource_name)
    return job
