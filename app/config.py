"""Service configuration.

Everything the batch service needs to know about GCP, the model, the machine
sizing, and the database. Values come from the environment (.env for local); the
defaults mirror the proven batch-test-4 job so an unset variable still points at
something real rather than nothing.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- GCP / Vertex ---
    gcp_project_id: str = "darukaa-earth-product"
    gcp_region: str = "us-central1"

    # bird-net-batch-model, version 1 (the batch model, not the online endpoint).
    batch_model_resource_name: str = (
        "projects/199716207575/locations/us-central1/models/6303931720353710080"
    )
    vertex_service_account: str = (
        "vertex-ai-birdnet@darukaa-earth-product.iam.gserviceaccount.com"
    )

    # Machine sizing for a job. The proven config was 2x n1-standard-2. Kept as
    # config so we can right-size per batch size without touching code.
    machine_type: str = "n1-standard-2"
    starting_replica_count: int = 2
    max_replica_count: int = 2

    # --- Storage ---
    # Demo/test defaults on purpose so a stray run can't touch prod. Point these
    # at mrv-data-bucket for a real deployment. File.url is a bare blob path here.
    audio_bucket: str = "test-bucket-darukaa"
    # Where manifests and job outputs go. Can be the same bucket, different prefix.
    work_bucket: str = "test-bucket-darukaa"
    work_prefix: str = "batch-inference"

    # Fallback coordinates used only when a file's location can't be resolved from
    # PostGIS (e.g. a local DB without the locations table). None = strict (skip
    # the file). Set for the demo since the local test DB has no geometry tables.
    default_lat: float | None = None
    default_lon: float | None = None

    # --- Database (async SQLAlchemy / asyncpg) ---
    # Same Postgres the backend uses. Kept as one URL so it's obvious this points
    # at a shared DB and must be pointed somewhere safe in local/dev.
    database_url: str = "postgresql+asyncpg://postgres:admin@localhost:5432/mrv_database_test"

    # --- Poller (Cloud Tasks) ---
    # The service re-enqueues its own poll task. These name the queue and the URL
    # Cloud Tasks calls back into. Left blank until the queue is provisioned; the
    # poller falls back to a plain in-process reschedule warning if unset.
    poll_queue: str = ""
    poll_queue_location: str = "us-central1"
    service_base_url: str = ""
    poll_interval_seconds: int = 60

    # --- Statuses (must match what the frontend polls on File.status) ---
    status_queued: str = "QUEUED_FOR_BATCH"
    status_running: str = "RUNNING"
    status_completed: str = "COMPLETED"
    status_failed: str = "FAILED"


settings = Settings()
