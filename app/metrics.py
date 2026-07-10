"""Spectrogram + acoustic indices (Branch B).

The deployed batch model returns detections but not the spectrogram or the five
acoustic indices. The design always said Branch B has to run somewhere for every
file, either in the model container or in the ingester. Until the container that
computes them is deployed, the ingester runs it here.

This is a verbatim port of getMetricsAndSpectrogram / _save_spectrogram from
Product_backend's app/utils/inference_util.py, so the values match what the online
path produces. Keep it in parity. Ported 2026-07-09.
"""

from __future__ import annotations

import logging
import tempfile
import warnings
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import numpy as np  # noqa: E402
from google.cloud import storage  # noqa: E402
from maad import features, sound  # noqa: E402

logger = logging.getLogger("batch.metrics")


def _parse_gs_path(gcs_path: str):
    if gcs_path.startswith("gs://"):
        rest = gcs_path[5:]
        bucket, blob = rest.split("/", 1)
        return bucket, blob
    raise ValueError("Invalid GCS path: must start with gs://")


def _download_from_gcs(bucket: str, blob: str, local_path: str):
    storage.Client().bucket(bucket).blob(blob).download_to_filename(local_path)


def _upload_to_gcs(bucket: str, blob: str, local_path: str, content_type=None) -> str:
    storage.Client().bucket(bucket).blob(blob).upload_from_filename(
        local_path, content_type=content_type
    )
    return blob


def _save_spectrogram(Sxx, fn, tn, out_png: Path, cmap="magma"):
    S_pow = np.abs(Sxx) ** 2
    eps = 1e-12
    S_db = 10.0 * np.log10(S_pow + eps)
    T, F = np.meshgrid(tn, fn)

    from matplotlib.figure import Figure

    fig = Figure(figsize=(10, 4), dpi=150)
    ax = fig.add_subplot(111)
    mesh = ax.pcolormesh(T, F, S_db, shading="auto", cmap=cmap)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Frequency (Hz)")
    ax.set_title("Spectrogram (dB)")
    cbar = fig.colorbar(mesh, ax=ax)
    cbar.set_label("Power (dB)")
    fig.tight_layout()

    from matplotlib.backends.backend_agg import FigureCanvasAgg

    canvas = FigureCanvasAgg(fig)
    canvas.print_png(str(out_png))


def compute_metrics_and_spectrogram(gcs_path: str) -> dict:
    """Download the audio once, build the spectrogram PNG and the five indices,
    upload the PNG, and return {spectrogram_url, acoustic_indices}."""
    bucket, blob = _parse_gs_path(gcs_path)

    with tempfile.TemporaryDirectory() as tmpdir:
        local_wav = Path(tmpdir) / Path(blob).name
        _download_from_gcs(bucket, blob, str(local_wav))

        base_name = Path(blob).stem
        try:
            date_str, time_str = base_name.split("_")
            file_datetime = datetime.strptime(f"{date_str} {time_str}", "%Y%m%d %H%M%S")
        except ValueError:
            file_datetime = datetime.now()

        sig, sr = sound.load(str(local_wav), detrend=False, mono=True)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            Sxx, tn, fn, _ = sound.spectrogram(
                sig, sr, nperseg=1024, noverlap=512, window="hann", db=False
            )

        local_png = Path(tmpdir) / (Path(blob).stem + ".png")
        _save_spectrogram(Sxx, fn, tn, local_png)
        png_blob = blob.rsplit(".", 1)[0] + ".png"
        spectrogram_url = _upload_to_gcs(
            bucket, png_blob, str(local_png), content_type="image/png"
        )

        metrics = {}
        try:
            _, _, aci_val = features.acoustic_complexity_index(Sxx)
            metrics["aci"] = float(aci_val)
            metrics["adi"] = float(
                features.acoustic_diversity_index(Sxx, fn, fmin=500, fmax=12000)
            )
            metrics["aei"] = float(
                features.acoustic_eveness_index(Sxx, fn, fmin=500, fmax=12000)
            )
            ndsi_val, _, _, _ = features.soundscape_index(
                Sxx, fn, flim_bioPh=(500, 2000), flim_antroPh=(2000, 8000)
            )
            metrics["ndsi"] = float(ndsi_val)
            metrics["bi"] = float(
                features.bioacoustics_index(Sxx, fn, flim=(2000, 8000))
            )
        except Exception as e:
            logger.warning(f"Metric computation failed: {e}")
            metrics = {"aci": None, "adi": None, "aei": None, "ndsi": None, "bi": None}

        metrics["file_datetime"] = file_datetime.strftime("%d-%m-%Y %H:%M:%S")

    return {"spectrogram_url": spectrogram_url, "acoustic_indices": metrics}
