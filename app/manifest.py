"""Building the batch input from a set of queued files.

Turns file_ids into one manifest line per file: {gcs_uri, lat, lon}. The audio
lives in GCS but carries no coordinates, so lat/lon come from the DB
(File -> Deployment.location_id -> Location point), exactly like the online path
in Product_backend's app/services/inferencing.py. The old manual flow stamped one
hardcoded coordinate on every file; this doesn't.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Deployment, File, Location

logger = logging.getLogger("batch.manifest")


@dataclass(frozen=True)
class ManifestEntry:
    file_id: str
    gcs_uri: str
    lat: float
    lon: float

    def to_instance(self) -> dict:
        # Matches the container's Instance model (gcs_uri / lat / lon).
        return {"gcs_uri": self.gcs_uri, "lat": self.lat, "lon": self.lon}


async def build_entries(
    db: AsyncSession, file_ids: list[str], audio_bucket: str
) -> tuple[list[ManifestEntry], list[str]]:
    """Resolve files into manifest entries. Returns (entries, skipped_file_ids).

    A file is skipped, not silently dropped, when its location point can't be
    resolved — the online path treats that as a per-file error too. One JOIN, not
    a query per file, so this stays cheap at a few thousand files.
    ST_Y = latitude, ST_X = longitude for a geometry(Point,4326) stored (lon lat).
    """
    if not file_ids:
        return [], []

    # Load the files first. This never depends on PostGIS.
    file_rows = (
        await db.execute(
            select(File.file_id, File.url, File.deployment_id).where(
                File.file_id.in_(file_ids)
            )
        )
    ).all()

    # Resolve each deployment's lat/lon from its PostGIS point. If the locations
    # table isn't present (a local DB without PostGIS), skip the join and let the
    # configured default fill in, so one missing table doesn't sink the batch.
    coords: dict[str, tuple] = {}
    has_locations = (
        await db.execute(text("select to_regclass('public.locations')"))
    ).scalar() is not None
    if has_locations:
        dep_ids = list({r[2] for r in file_rows})
        coord_rows = (
            await db.execute(
                select(
                    Deployment.deployment_id,
                    func.ST_Y(Location.location).label("lat"),
                    func.ST_X(Location.location).label("lon"),
                )
                .join(Location, Deployment.location_id == Location.location_id)
                .where(Deployment.deployment_id.in_(dep_ids))
            )
        ).all()
        coords = {str(dep): (lat, lon) for dep, lat, lon in coord_rows}
    else:
        logger.warning("manifest: no locations table; using default coordinates")

    entries: list[ManifestEntry] = []
    skipped: list[str] = []
    for file_id, url, deployment_id in file_rows:
        lat, lon = coords.get(
            str(deployment_id), (settings.default_lat, settings.default_lon)
        )
        if lat is None or lon is None:
            skipped.append(str(file_id))
            continue
        entries.append(
            ManifestEntry(
                file_id=str(file_id),
                gcs_uri=f"gs://{audio_bucket}/{url}",
                lat=float(lat),
                lon=float(lon),
            )
        )

    found = {str(r[0]) for r in file_rows}
    skipped += [str(fid) for fid in file_ids if str(fid) not in found]
    if skipped:
        logger.warning(
            "manifest: %d/%d files skipped (unresolved location or not found): %s",
            len(skipped),
            len(file_ids),
            skipped,
        )
    return entries, skipped


def write_manifest_jsonl(entries: list[ManifestEntry], manifest_uri: str, storage_client) -> str:
    """Serialize entries to JSONL and upload to manifest_uri (gs://...)."""
    bucket_name, blob_path = manifest_uri.replace("gs://", "").split("/", 1)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
    ) as fh:
        for entry in entries:
            fh.write(json.dumps(entry.to_instance()) + "\n")
        local_path = fh.name
    try:
        storage_client.bucket(bucket_name).blob(blob_path).upload_from_filename(local_path)
    finally:
        os.remove(local_path)
    logger.info("manifest: wrote %d instances to %s", len(entries), manifest_uri)
    return manifest_uri
