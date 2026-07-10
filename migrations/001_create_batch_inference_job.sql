-- New table: batch_inference_job
--
--  This lands on the SHARED PRODUCTION DB.
--
-- This is the only schema change the batch pipeline needs. Everything else reuses
-- the existing files / deployments / locations / inference tables. It's written as
-- plain SQL (not Alembic) because this service is independent of the backend's
-- migration chain; if the team prefers it live in the backend's Alembic history
-- instead, move it there and drop this file.
--
-- The table records one Vertex batch job so the poller can find it after a restart
-- and the ingester can map its output back to the right files.

CREATE TABLE IF NOT EXISTS public.batch_inference_job (
    job_id                    uuid PRIMARY KEY,
    run_id                    varchar NOT NULL,
    vertex_job_resource_name  varchar,
    vertex_job_name           varchar,
    state                     varchar NOT NULL DEFAULT 'SUBMITTED',
    manifest_uri              varchar,
    output_prefix             varchar,
    file_ids                  jsonb   NOT NULL,
    total_files               integer NOT NULL DEFAULT 0,
    succeeded_files           integer NOT NULL DEFAULT 0,
    failed_files              integer NOT NULL DEFAULT 0,
    error                     varchar,
    created_at                timestamp without time zone NOT NULL DEFAULT now(),
    updated_at                timestamp without time zone NOT NULL DEFAULT now(),
    submitted_at              timestamp without time zone,
    completed_at              timestamp without time zone
);

-- The poller looks up running jobs; index the state it filters on.
CREATE INDEX IF NOT EXISTS ix_batch_inference_job_state
    ON public.batch_inference_job (state);

-- Rollback:
--   DROP TABLE IF EXISTS public.batch_inference_job;
