"""Unit tests for the ingester's pure logic: output-line shape handling and the
gs:// -> blob mapping used to match predictions back to files.

The async ingest_results path (DB + GCS) is exercised by the integration harness,
not here — these cover the parts that decide correctness without any I/O.
"""

from app.ingester import _blob_from_gcs_uri, extract_file_prediction


def test_extract_handles_vertex_wrapper():
    line = {"instance": {"gcs_uri": "gs://b/x.wav"}, "prediction": {"status": True, "source": {}}}
    assert extract_file_prediction(line) == {"status": True, "source": {}}


def test_extract_handles_bare_prediction():
    line = {"status": True, "source": {"url": "gs://b/x.wav"}}
    assert extract_file_prediction(line) == line


def test_blob_stripped_from_gcs_uri():
    # File.url is stored as the bare blob path, so predictions must map onto that.
    assert _blob_from_gcs_uri("gs://mrv-data-bucket/site-data/p/s/l/d/x.wav") == "site-data/p/s/l/d/x.wav"


def test_blob_passthrough_when_not_gcs_uri():
    assert _blob_from_gcs_uri("site-data/p/s/l/d/x.wav") == "site-data/p/s/l/d/x.wav"
    assert _blob_from_gcs_uri(None) is None
