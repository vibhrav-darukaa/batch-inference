# Batch Inference Service

An independent Cloud Run service that runs BirdNET batch inference on uploaded audio
and writes the results to the DB. It's the thing the backend calls on the upload
button-press, so the backend doesn't have to wait around for a ~15-minute batch job.

Full rationale and the decision behind it: `../batch-inference-microservice-decision.md`.

## What it does

```
backend  --POST /jobs {file_ids}-->  this service
                                       1. build a JSONL manifest (per-file lat/lon from PostGIS)
                                       2. submit a Vertex Batch Prediction job
                                       3. record the job, mark files RUNNING
                                       4. poll (self-re-enqueuing Cloud Task) until done
                                       5. read output JSONL, write `inference` rows, set File status
frontend --GET File.status (unchanged)-->  backend
```

The model itself is the separate BirdNET container (`bioacoustics-in-stu`), deployed
as a Vertex Model. This service only orchestrates it.

## Endpoints

- `POST /jobs` — body `{"file_ids": [...]}`. Builds a manifest, submits a job, starts polling. Returns `{job_id, submitted, skipped}`.
- `POST /jobs/{job_id}/poll` — the Cloud Tasks callback. Ingests on success, marks failed on failure, else reschedules itself.
- `GET /jobs/{job_id}` — job state and counts.
- `GET /health` — liveness.

## Layout

```
app/
  config.py     settings (env-driven; defaults mirror the proven batch-test-4 job)
  db.py         async engine + session
  models.py     files/deployments/locations/inference (read/write) + batch_inference_job (owned)
  manifest.py   file_ids -> {gcs_uri, lat, lon} JSONL
  submitter.py  model.batch_predict(...)
  poller.py     Vertex job state + Cloud Tasks reschedule
  ingester.py   output JSONL -> parse -> inference rows + File status (idempotent)
  parsing.py    parse_predictions, ported verbatim from the backend (keep in parity)
  main.py       FastAPI wiring
migrations/
  001_create_batch_inference_job.sql   the one new table — DO NOT APPLY without review
tests/          unit tests for the pure logic (no DB, no cloud)
```

## Not done here (needs sign-off / a green light — see the decision doc)

- The backend edit that actually calls `POST /jobs` (a ~10-line addition behind the
  existing `BATCH_INFERENCE_ENABLED` flag in `admin.py`). Left as a proposal because
  it touches live prod code.
- The `batch_inference_job` migration applied anywhere.
- `vertex-ai-birdnet` read on `mrv-data-bucket` (IAM).
- Confirming the Vertex output line shape (`ingester.extract_file_prediction`).
- Deploy.

## Running the tests (once approved)

```
pip install -r requirements.txt
pytest        # unit tests only; no DB or cloud needed
```

Nothing in here has been run yet.
