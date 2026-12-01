"""Context storage, chunk and evidence contracts across memory and real PostgreSQL."""

from dataclasses import replace
from datetime import date

from sentiment_system.adapters.outbound.persistence.in_memory import (
    InMemoryContextRepository,
    InMemorySnapshotRepository,
)
from sentiment_system.adapters.outbound.persistence.postgres import (
    PostgresContextRepository,
    PostgresSnapshotRepository,
)
from sentiment_system.domain.context import ContextArtifact
from sentiment_system.domain.predictions import CompanySentimentSnapshot, PredictionEvidence, SnapshotWindow
from sentiment_system.domain.sentiment import SentimentScore

pytest_plugins = ("tests.contract.ports.test_reviewed_chunking",)


def test_context_survives_restart_first_success_wins_and_failures_are_not_cached(repositories):
    chunks, _, database = repositories
    from sentiment_system.domain.documents import DocumentChunk

    chunks.save(DocumentChunk("plain", "doc", 0, "Revenue.", "base"))
    repository = PostgresContextRepository(database) if database else InMemoryContextRepository()
    failed = ContextArtifact(
        "request", "plain", "doc", "failed", "", "{}", "invalid", "{}", "ParseError", "2026-12-01T00:00:00+00:00"
    )
    repository.save(failed)
    assert repository.get_cached("request") is None
    success = replace(
        failed,
        status="completed",
        description="Revenue in the quarterly results.",
        raw_response='{"description":"Revenue in the quarterly results."}',
        error_type="",
    )
    repository.save(success)
    other = replace(success, description="A different provider response.")
    assert repository.save(other) == success
    if database:
        repository = PostgresContextRepository(database)
    assert repository.get(success.artifact_id) == repository.get_cached("request") == success
    assert set(repository.list_for_chunk("plain")) == {failed, success}
    contextual = replace(
        chunks.get("plain"),
        chunk_id="contextual",
        processing_config_version="contextual",
        context_id=success.artifact_id,
        generated_context=success.description,
    )
    chunks.save(contextual)
    assert chunks.get("contextual") == contextual
    snapshots = PostgresSnapshotRepository(database) if database else InMemorySnapshotRepository()
    if database:
        # Snapshot FKs require a real linked run.
        from datetime import datetime, timezone

        from sentiment_system.adapters.outbound.persistence.postgres import PostgresExperimentRunRepository
        from sentiment_system.domain.predictions import ExperimentRun

        now = datetime.now(timezone.utc)
        PostgresExperimentRunRepository(database).save(ExperimentRun("context-run", "batch", "completed", now, now))
    evidence = PredictionEvidence(
        contextual.chunk_id,
        date(2023, 1, 1),
        SentimentScore(0.7, 0.8),
        0.9,
        contextual.content,
        contextual.context_id,
        contextual.generated_context,
    )
    snapshot = CompanySentimentSnapshot(
        "META", date(2023, 1, 2), SnapshotWindow.THIRTY_DAYS, SentimentScore(0.7, 0.8), (evidence,), "context-run"
    )
    snapshots.save(snapshot)
    assert snapshots.list_for_company("META") == (snapshot,)
    from sentiment_system.adapters.outbound.persistence.in_memory import InMemoryPredictionRepository
    from sentiment_system.adapters.outbound.persistence.postgres import PostgresPredictionRepository
    from sentiment_system.domain.predictions import Prediction

    predictions = PostgresPredictionRepository(database) if database else InMemoryPredictionRepository()
    prediction = Prediction(
        "META",
        date(2023, 1, 2),
        SnapshotWindow.THIRTY_DAYS,
        20,
        SentimentScore(0.7, 0.8),
        SentimentScore(0.7, 0.8),
        0.8,
        (evidence,),
        "context-run",
    )
    predictions.save(prediction)
    stored = predictions.list_for_company("META")[0]
    assert stored.prediction_id == prediction.prediction_id
    assert stored.evidence == prediction.evidence


def test_contextual_payload_roundtrips_with_plain_points_and_variant_filters():
    from qdrant_client import QdrantClient

    from sentiment_system.adapters.outbound.vector.qdrant import QdrantVectorStore
    from sentiment_system.application.ports.vector_store import EmbeddedChunk, VectorQuery
    from sentiment_system.domain.documents import DocumentChunk

    client = QdrantClient(":memory:")
    try:
        store = QdrantVectorStore(client=client, collection_name="context-test")
        plain = DocumentChunk("plain", "doc", 0, "Revenue grew.", "base")
        contextual = replace(
            plain,
            chunk_id="contextual",
            processing_config_version="contextual",
            context_id="artifact",
            generated_context="Quarterly revenue results.",
        )
        store.upsert(
            (
                EmbeddedChunk(plain, "META", date(2023, 1, 1), (1.0, 0.0)),
                EmbeddedChunk(contextual, "META", date(2023, 1, 1), (1.0, 0.0)),
            )
        )
        restored = store.get_indexed((plain.chunk_id, contextual.chunk_id))
        assert restored[contextual.chunk_id].chunk == contextual
        assert restored[plain.chunk_id].chunk == plain
        matches = store.search(VectorQuery((1.0, 0.0), company="META", processing_config_version="contextual"))
        assert tuple(match.chunk for match in matches) == (contextual,)
    finally:
        client.close()
