"""Database models.

The service reads `files`, `deployments`, `locations` and writes `inference`,
so it needs those tables mapped. It also owns one new table, `batch_inference_job`.

These are deliberately a *copy* of the backend's definitions, not an import — the
service stays independent. The tradeoff: if the backend changes any of these
shared tables, this file has to change too. Only the columns the service actually
touches are mapped; the definitions match app/models in Product_backend and the
db_export.sql schema. Confirmed against that schema on 2026-07-09.
"""

from __future__ import annotations

import uuid as uuid_pkg

from geoalchemy2 import Geometry
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


class Location(Base):
    __tablename__ = "locations"

    location_id = Column(UUID(as_uuid=True), primary_key=True)
    location = Column(Geometry(geometry_type="POINT", srid=4326), nullable=False)


class Deployment(Base):
    __tablename__ = "deployments"

    deployment_id = Column(UUID(as_uuid=True), primary_key=True)
    location_id = Column(
        UUID(as_uuid=True), ForeignKey("locations.location_id"), nullable=False
    )


class File(Base):
    __tablename__ = "files"

    file_id = Column(UUID(as_uuid=True), primary_key=True)
    deployment_id = Column(
        UUID(as_uuid=True), ForeignKey("deployments.deployment_id"), nullable=False
    )
    url = Column(String, nullable=False)
    status = Column(String, nullable=False, server_default="PENDING")


class Inference(Base):
    __tablename__ = "inference"

    inference_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid_pkg.uuid4)
    file_id = Column(UUID(as_uuid=True), ForeignKey("files.file_id"), nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
    data = Column(JSONB, nullable=True)
    acoustic_indices = Column(JSONB, nullable=True)
    spectrogram_url = Column(String, nullable=True)
    high_value_clip_audios = Column(JSONB, nullable=True)


class BatchInferenceJob(Base):
    """One row per Vertex batch job we submit. The service's memory of work in flight.

    `file_ids` is stored as JSONB rather than a join table — for v1 a job covers a
    known, bounded set of files and we never query "which jobs cover file X". If that
    query shows up later, promote it to a join table.
    """

    __tablename__ = "batch_inference_job"

    job_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid_pkg.uuid4)
    run_id = Column(String, nullable=False)

    vertex_job_resource_name = Column(String, nullable=True)
    vertex_job_name = Column(String, nullable=True)

    # Our lifecycle: SUBMITTED -> RUNNING -> (INGESTING) -> INGESTED | FAILED.
    state = Column(String, nullable=False, server_default="SUBMITTED")

    manifest_uri = Column(String, nullable=True)
    output_prefix = Column(String, nullable=True)
    file_ids = Column(JSONB, nullable=False)

    total_files = Column(Integer, nullable=False, server_default="0")
    succeeded_files = Column(Integer, nullable=False, server_default="0")
    failed_files = Column(Integer, nullable=False, server_default="0")

    error = Column(String, nullable=True)

    created_at = Column(DateTime, default=func.now(), nullable=False)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
    submitted_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
