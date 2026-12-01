-- Historical chunks remain unchanged; new derivations carry typed source metadata.
ALTER TABLE chunks ADD COLUMN provenance jsonb NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE chunk_derivations (
    document_id text NOT NULL REFERENCES source_documents(document_id) ON DELETE RESTRICT,
    processing_config_version text NOT NULL,
    artifact jsonb NOT NULL,
    PRIMARY KEY (document_id, processing_config_version)
);

-- Independent boundary vectors are not retrieval points or scored evidence.
CREATE TABLE boundary_embeddings (
    cache_key char(64) PRIMARY KEY CHECK (cache_key ~ '^[0-9a-f]{64}$'),
    embedding jsonb NOT NULL,
    embedding_sha256 char(64) NOT NULL
);
