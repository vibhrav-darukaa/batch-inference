"""Reading a finished job's output and writing results to the DB.

When a Vertex batch job succeeds it writes prediction.results-*.jsonl shards under
the output prefix. This module reads those lines, maps each back to a File, parses
it with the shared parser, writes one inference row, and sets the File's status.

Two things to know:
 - Output line shape is UNCONFIRMED. See extract_file_prediction() — settle it with
   one `gsutil cat` before trusting this in prod.
 - Ingestion is idempotent at the File-status level: a file already COMPLETED is
   skipped, so re-running a poll that already ingested doesn't double-write.
"""

from __future__ import annotations

import asyncio
import json
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.metrics import compute_metrics_and_spectrogram
from app.models import File, Inference
from app.parsing import parse_predictions

logger = logging.getLogger("batch.ingester")


def extract_file_prediction(line: dict) -> dict:
    """Pull the per-file prediction out of one output JSONL line.

    NOT YET CONFIRMED against a real prediction.results-*.jsonl. Vertex usually
    wraps each line as {"instance": {...}, "prediction": {...}}, but some custom
    containers emit the prediction dict directly. This handles both; a `gsutil cat`
    of one real output line tells us which and lets us drop the guesswork.
    """
    if "prediction" in line and isinstance(line["prediction"], dict):
        return line["prediction"]
    return line


def read_output_lines(output_prefix: str, storage_client) -> list[dict]:
    """Read every prediction.results-* shard under the output prefix into dicts."""
    bucket_name, prefix = output_prefix.replace("gs://", "").split("/", 1)
    lines: list[dict] = []
    for blob in storage_client.list_blobs(bucket_name, prefix=prefix):
        if "prediction.results" not in blob.name:
            continue
        text = blob.download_as_text()
        for raw in text.splitlines():
            raw = raw.strip()
            if raw:
                lines.append(json.loads(raw))
    return lines


def _blob_from_gcs_uri(gcs_uri: str | None) -> str | None:
    """gs://bucket/blob -> blob (matches how File.url is stored)."""
    if not gcs_uri or not gcs_uri.startswith("gs://"):
        return gcs_uri
    _, _, blob = gcs_uri[len("gs://"):].partition("/")
    return blob


async def ingest_results(
    db: AsyncSession, file_ids: list[str], output_prefix: str, storage_client
) -> tuple[int, int]:
    """Write results for the job's files. Returns (succeeded, failed).

    Files are matched to output lines by their audio URL (source.url in the
    prediction maps to File.url). A file with no matching output line, or one the
    model marked status=False, is set FAILED.
    """
    lines = read_output_lines(output_prefix, storage_client)

    # Index predictions by the audio blob they came from.
    pred_by_blob: dict[str, dict] = {}
    for line in lines:
        pred = extract_file_prediction(line)
        src = pred.get("source", {}) or {}
        blob = _blob_from_gcs_uri(src.get("url"))
        if blob:
            pred_by_blob[blob] = pred

    files = (
        (await db.execute(select(File).where(File.file_id.in_(file_ids)))).scalars().all()
    )

    succeeded = 0
    failed = 0
    for file in files:
        # Idempotency: if a previous ingest already finished this file, leave it.
        if file.status in (settings.status_completed, settings.status_failed):
            continue

        pred = pred_by_blob.get(file.url)
        if pred is None or pred.get("status") is False:
            file.status = settings.status_failed
            failed += 1
            continue

        gcs_uri = f"gs://{settings.audio_bucket}/{file.url}"
        parsed = parse_predictions([pred], gcs_uri)
        high_value = parsed.pop("high_value_clip_audios", None)

        # Use the spectrogram/metrics from the model response if it computed them.
        # The batch model that's deployed today does not, so fall back to computing
        # Branch B here (same code and same result as the online path's fallback).
        spectrogram_url = pred.get("spectrogram_url")
        acoustic_indices = pred.get("acoustic_indices")
        if spectrogram_url is None and acoustic_indices is None:
            metrics_result = await asyncio.to_thread(
                compute_metrics_and_spectrogram, gcs_uri
            )
            spectrogram_url = metrics_result.get("spectrogram_url")
            acoustic_indices = metrics_result.get("acoustic_indices")

        db.add(
            Inference(
                file_id=file.file_id,
                data=parsed,
                acoustic_indices=acoustic_indices,
                spectrogram_url=spectrogram_url,
                high_value_clip_audios=high_value,
            )
        )
        file.status = settings.status_completed
        succeeded += 1

    await db.commit()
    logger.info(
        "ingest: %d succeeded, %d failed (of %d files) from %s",
        succeeded,
        failed,
        len(files),
        output_prefix,
    )
    return succeeded, failed

