"""Watching a running job and driving ingestion when it finishes.

Vertex batch is async: we submit, then come back and check. The check runs as a
Cloud Task that re-enqueues itself until the job reaches a terminal state, so a
service restart never loses a job (the job row in the DB is the source of truth,
not anything in memory).

`check_job` is the single step. main.py exposes it at POST /jobs/{job_id}/poll,
which is the URL Cloud Tasks calls back into.
"""

from __future__ import annotations

import json
import logging

from app.config import settings

logger = logging.getLogger("batch.poller")

# Vertex JobState names that mean "no longer running".
TERMINAL_SUCCESS = "JOB_STATE_SUCCEEDED"
TERMINAL_FAILURE = {"JOB_STATE_FAILED", "JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED"}


def get_job_state(vertex_job_resource_name: str) -> str:
    """Return the Vertex JobState name, e.g. 'JOB_STATE_RUNNING'."""
    from google.cloud import aiplatform

    aiplatform.init(project=settings.gcp_project_id, location=settings.gcp_region)
    job = aiplatform.BatchPredictionJob(vertex_job_resource_name)
    return job.state.name


def enqueue_poll(job_id: str) -> None:
    """Schedule the next poll via Cloud Tasks.

    If the queue isn't configured yet (local/dev), log and skip rather than fail —
    the caller can poll manually against the /poll endpoint in that case.
    """
    if not settings.poll_queue or not settings.service_base_url:
        logger.warning(
            "poll queue not configured; skipping auto-reschedule for job %s "
            "(poll manually via POST /jobs/%s/poll)",
            job_id,
            job_id,
        )
        return

    from google.cloud import tasks_v2

    client = tasks_v2.CloudTasksClient()
    parent = client.queue_path(
        settings.gcp_project_id, settings.poll_queue_location, settings.poll_queue
    )
    task = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": f"{settings.service_base_url}/jobs/{job_id}/poll",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"job_id": job_id}).encode(),
        }
    }
    client.create_task(request={"parent": parent, "task": task})
    logger.info("enqueued next poll for job %s", job_id)
