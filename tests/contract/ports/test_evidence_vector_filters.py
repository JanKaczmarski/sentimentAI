"""Candidate membership and strict publication bounds apply before top-k in both adapters."""

from dataclasses import replace
from datetime import date

import pytest
from qdrant_client import QdrantClient

from sentiment_system.adapters.outbound.vector.in_memory import InMemoryVectorStore
from sentiment_system.adapters.outbound.vector.qdrant import QdrantVectorStore
from sentiment_system.application.ports.vector_store import EmbeddedChunk, VectorQuery
from sentiment_system.domain.documents import DocumentChunk


@pytest.mark.parametrize("backend", ("memory", "qdrant"))
def test_membership_and_strict_dates_filter_before_candidate_limit(backend):
    client = QdrantClient(":memory:") if backend == "qdrant" else None
    try:
        store = QdrantVectorStore(client=client) if client else InMemoryVectorStore()
        assert store.search(VectorQuery((1.0, 0.0))) == ()
        if client:
            assert not client.collection_exists("sentiment_chunks")
        eligible = DocumentChunk("eligible", "doc", 0, "Revenue grew.", "base")
        store.upsert(
            tuple(
                EmbeddedChunk(replace(eligible, chunk_id=identifier), "META", published, embedding)
                for identifier, published, embedding in (
                    ("eligible", date(2023, 1, 1), (0.9, 0.1)),
                    ("other-run", date(2023, 1, 1), (1.0, 0.0)),
                    ("same-day", date(2023, 1, 2), (1.0, 0.0)),
                    ("too-old", date(2022, 1, 1), (1.0, 0.0)),
                )
            )
        )
        query = VectorQuery(
            (1.0, 0.0),
            company="META",
            limit=1,
            processing_config_version="base",
            chunk_ids=("eligible", "same-day", "too-old"),
            published_from=date(2023, 1, 1),
            published_before=date(2023, 1, 2),
        )
        assert [match.chunk.chunk_id for match in store.search(query)] == ["eligible"]
        assert store.search(replace(query, chunk_ids=())) == ()
    finally:
        if client:
            client.close()
