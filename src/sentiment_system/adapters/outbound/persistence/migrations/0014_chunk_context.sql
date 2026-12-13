CREATE TABLE chunk_context_artifacts (
    artifact_id text PRIMARY KEY,
    cache_key text NOT NULL,
    source_chunk_id text NOT NULL REFERENCES chunks(chunk_id),
    status text NOT NULL CHECK (status IN ('completed', 'failed')),
    artifact jsonb NOT NULL
);
CREATE UNIQUE INDEX chunk_context_success ON chunk_context_artifacts(cache_key) WHERE status = 'completed';
ALTER TABLE chunks ADD COLUMN context_id text NOT NULL DEFAULT '';
ALTER TABLE chunks ADD COLUMN generated_context text NOT NULL DEFAULT '';
ALTER TABLE company_sentiment_snapshot_evidence ADD COLUMN context_id text NOT NULL DEFAULT '';
ALTER TABLE company_sentiment_snapshot_evidence ADD COLUMN generated_context text NOT NULL DEFAULT '';
ALTER TABLE prediction_evidence ADD COLUMN context_id text NOT NULL DEFAULT '';
ALTER TABLE prediction_evidence ADD COLUMN generated_context text NOT NULL DEFAULT '';
