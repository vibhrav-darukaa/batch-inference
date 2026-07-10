"""Turning raw model predictions into our inference records.

This is a verbatim port of `parse_predictions` from Product_backend's
app/utils/inference_util.py. The online path and this batch ingester receive the
*same* per-file prediction shape, so they must parse it identically — a bird
detected online and the same bird detected in batch have to produce the same
row. Keep this in parity with the backend copy; if one changes, change both.

Ported 2026-07-09.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("batch.parsing")


def parse_predictions(predictions: list, gcs_path: str) -> dict:
    """Turn raw model predictions into our inference records.

    `gcs_path` is used only to derive the clip date/time from the filename.
    Transport metadata (deployed_model_id etc.) is added by the caller, not here.
    """
    inference_data = {"predictions": []}

    for pred in predictions:
        src = pred.get("source", {}) or {}
        inference_data["predictions"].append(
            {
                "source": {
                    "lat": src.get("lat"),
                    "long": src.get("long", src.get("lon")),
                    "url": src.get("url"),
                },
                "status": pred.get("status"),
                "data": pred.get("data", []),
            }
        )
        if "clips" in pred:
            clips = pred["clips"]
            detections = pred.get("data", [])

            # gcs_path format: gs://bucket/.../YYYYMMDD_HHMMSS...wav
            file_datetime_obj = datetime.now()
            try:
                base_name = Path(gcs_path).stem
                parts = base_name.split("_")
                if len(parts) >= 2:
                    date_str = parts[0]
                    time_str = parts[1]
                    file_datetime_obj = datetime.strptime(
                        f"{date_str} {time_str}", "%Y%m%d %H%M%S"
                    )
            except Exception as e:
                logger.warning(f"Could not parse datetime from filename for clip metadata: {e}")

            date_val = file_datetime_obj.strftime("%d-%m-%Y")
            time_val = file_datetime_obj.strftime("%H:%M:%S")

            enriched_clips = []
            detection_map = {
                str(d.get("sequence")): d
                for d in detections
                if d.get("sequence") is not None
            }

            for clip in clips:
                seq_num = str(clip.get("seq")) if clip.get("seq") is not None else None
                detection = detection_map.get(seq_num, {})

                raw_conf = detection.get("confidence")
                if isinstance(raw_conf, list) and not raw_conf:
                    raw_conf = None
                if raw_conf is None:
                    raw_conf = clip.get("confidence")
                if isinstance(raw_conf, list):
                    raw_conf = raw_conf[0] if raw_conf else None

                normalized_conf = None
                if raw_conf is not None:
                    try:
                        normalized_conf = float(raw_conf)
                    except (ValueError, TypeError):
                        normalized_conf = None

                if normalized_conf is None:
                    logger.info(f"Skipping clip seq={seq_num} — no valid confidence score")
                    continue

                common_name = detection.get("common_name", "Unknown")
                if isinstance(common_name, list):
                    common_name = common_name[0] if common_name else "Unknown"
                clip["common_name"] = str(common_name)

                scientific_name = detection.get("scientific_name", "Unknown")
                if isinstance(scientific_name, list):
                    scientific_name = scientific_name[0] if scientific_name else "Unknown"
                clip["scientific_name"] = str(scientific_name)

                clip["date"] = date_val
                clip["time"] = time_val
                clip["confidence"] = normalized_conf

                if not clip.get("url") and clip.get("filePath"):
                    clip["url"] = clip.get("filePath")

                enriched_clips.append(clip)

            logger.info(f"Extracted {len(enriched_clips)} clips from prediction")
            inference_data.setdefault("high_value_clip_audios", []).extend(enriched_clips)
        else:
            logger.info("No clips found in prediction")

    return inference_data
