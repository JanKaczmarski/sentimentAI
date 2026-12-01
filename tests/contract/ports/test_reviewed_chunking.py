"""Historical and reviewed derivations coexist across concrete storage adapters."""

import os
from dataclasses import replace
from datetime import date
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from qdrant_client import QdrantClient

from sentiment_system.adapters.outbound.persistence.in_memory import (
    InMemoryChunkDerivationRepository,
    InMemoryChunkRepository,
)
from sentiment_system.adapters.outbound.persistence.postgres import (
    PostgresChunkDerivationRepository,
    PostgresChunkRepository,
    PostgresDatabase,
    PostgresDocumentRepository,
)
from sentiment_system.adapters.outbound.vector.in_memory import InMemoryVectorStore
from sentiment_system.adapters.outbound.vector.qdrant import QdrantVectorStore
from sentiment_system.application.ports.vector_store import EmbeddedChunk, VectorQuery
from sentiment_system.domain.chunking import (
    ChunkDerivation,
    ChunkProvenance,
    ProcessingSpan,
    SourceReference,
    fingerprint,
)
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


@pytest.fixture(params=("memory", "postgres"))
def repositories(request):
    if request.param == "memory":
        yield InMemoryChunkRepository(), InMemoryChunkDerivationRepository(), None
        return
    dsn = os.getenv("POSTGRES_TEST_DSN")
    if not dsn:
        pytest.skip("POSTGRES_TEST_DSN is not configured")
    schema = "chunking_" + uuid4().hex
    with psycopg.connect(dsn) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    database = PostgresDatabase(make_conninfo(dsn, options=f"-csearch_path={schema}"))
    try:
        database.migrate()
        source = SourceDocument(
            "doc", "source", "META", "fixture", date(2023, 1, 1), "release", "Title\nRevenue.", "Title\nRevenue."
        )
        PostgresDocumentRepository(database).save(source)
        yield PostgresChunkRepository(database), PostgresChunkDerivationRepository(database), database
    finally:
        with psycopg.connect(dsn) as connection:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def reviewed_chunk():
    return DocumentChunk(
        "reviewed",
        "doc",
        0,
        "Revenue.",
        "native-v1",
        ChunkProvenance(
            6,
            14,
            "narrative",
            (SourceReference(0, 5, "section", "Title"),),
            embedding_tokens=20,
            scoring_tokens=22,
            embedding_tokenizer="bert-pinned",
            scoring_tokenizer="llama-pinned",
        ),
    )


def test_chunk_metadata_is_immutable_and_old_ordinals_remain_addressable(repositories):
    chunks, _, _ = repositories
    historical = DocumentChunk("historical", "doc", 0, "Title Revenue.", "processing-v2")
    chunks.save(historical)
    new = reviewed_chunk()
    assert chunks.save(new) == chunks.get("reviewed") == new
    assert chunks.get("historical") == historical
    assert chunks.save(replace(new, chunk_id="canonical-alias")) == new
    with pytest.raises(ValueError, match="immutable"):
        chunks.save(replace(new, provenance=replace(new.provenance, speaker="Invented speaker")))


def test_ledger_and_boundary_cache_are_immutable_and_survive_adapter_reconstruction(repositories):
    _, repository, database = repositories
    artifact = ChunkDerivation(
        "doc",
        "native-v1",
        "a" * 64,
        '{"variant":"native"}',
        (
            ProcessingSpan(0, 6, "heading", reason="whitespace"),
            ProcessingSpan(6, 14, "narrative", "reviewed"),
        ),
    )
    repository.save(artifact)
    key = fingerprint(["pinned-model", "exact input"])
    repository.save_embedding(key, (0.25, 0.75))
    if database:
        repository = PostgresChunkDerivationRepository(database)
    assert repository.get("doc", "native-v1") == artifact
    assert repository.get_embedding(key) == (0.25, 0.75)
    repository.save(artifact)
    with pytest.raises(ValueError, match="immutable"):
        repository.save(replace(artifact, source_sha256="b" * 64))
    with pytest.raises(ValueError, match="immutable"):
        repository.save_embedding(key, (0.5, 0.5))
    if database:
        with database.connect() as connection:
            connection.execute("UPDATE boundary_embeddings SET embedding = '[1, 0]' WHERE cache_key = %s", (key,))
        with pytest.raises(ValueError, match="corrupt"):
            repository.get_embedding(key)


@pytest.mark.parametrize("backend", ("memory", "qdrant"))
def test_variant_filter_applies_before_top_k_and_vector_payload_roundtrips_provenance(backend):
    client = QdrantClient(location=":memory:") if backend == "qdrant" else None
    try:
        store = QdrantVectorStore(client=client) if client else InMemoryVectorStore()
        new = reviewed_chunk()
        historical = DocumentChunk("old", "doc", 0, "Title Revenue.", "processing-v2")
        store.upsert(
            (
                EmbeddedChunk(historical, "META", date(2023, 1, 1), (1.0, 0.0)),
                EmbeddedChunk(new, "META", date(2023, 1, 1), (0.8, 0.2)),
            )
        )
        result = store.search(VectorQuery((1.0, 0.0), limit=1, processing_config_version="native-v1"))
        assert len(result) == 1 and result[0].chunk == new
        assert store.get_indexed((new.chunk_id,))[new.chunk_id].chunk == new
        assert store.search(VectorQuery((1.0, 0.0), processing_config_version="unknown")) == ()
    finally:
        if client:
            client.close()
