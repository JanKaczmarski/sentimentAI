"""Deterministic in-memory vector store for unit and contract tests."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from math import sqrt

from sentiment_system.application.ports.vector_store import EmbeddedChunk, IndexedChunk, VectorMatch, VectorQuery


class InMemoryVectorStore:
    """Perform deterministic cosine-similarity search over embedded chunks."""

    def __init__(self, chunks: Iterable[EmbeddedChunk] = ()) -> None:
        self._chunks: dict[str, EmbeddedChunk] = {}
        self._dimension: int | None = None
        self.upsert(tuple(chunks))

    def upsert(self, chunks: Sequence[EmbeddedChunk]) -> None:
        """Insert or replace chunks and enforce one vector dimension."""
        for embedded in chunks:
            dimension = len(embedded.embedding)
            if self._dimension is None:
                self._dimension = dimension
            elif self._dimension != dimension:
                raise ValueError("all embeddings must have the same dimension")
            self._chunks[embedded.chunk.chunk_id] = embedded

    def search(self, query: VectorQuery) -> tuple[VectorMatch, ...]:
        """Filter candidates before returning stable descending similarity."""
        if self._dimension is not None and len(query.embedding) != self._dimension:
            raise ValueError("query embedding has a different dimension")

        matches = []
        eligible_ids = set(query.chunk_ids) if query.chunk_ids is not None else None
        for embedded in self._chunks.values():
            if eligible_ids is not None and embedded.chunk.chunk_id not in eligible_ids:
                continue
            if query.published_before is not None and embedded.published_at >= query.published_before:
                continue
            if query.published_from is not None and embedded.published_at < query.published_from:
                continue
            if (
                query.processing_config_version is not None
                and embedded.chunk.processing_config_version != query.processing_config_version
            ):
                continue
            if query.company is not None and embedded.company != query.company:
                continue
            if query.as_of is not None and embedded.published_at > query.as_of:
                continue
            if embedded.excluded and not query.include_excluded:
                continue
            matches.append(
                VectorMatch(
                    chunk=embedded.chunk,
                    company=embedded.company,
                    published_at=embedded.published_at,
                    score=_cosine_similarity(query.embedding, embedded.embedding),
                    excluded=embedded.excluded,
                )
            )

        matches.sort(key=lambda match: (-match.score, match.chunk.chunk_id))
        return tuple(matches[: query.limit])

    def set_excluded(self, exclusions: Mapping[str, bool]) -> None:
        """Change only exclusion state; unknown chunk identifiers are errors."""
        for chunk_id in exclusions:
            if chunk_id not in self._chunks:
                raise ValueError(f"indexed chunk unavailable: {chunk_id}")
        for chunk_id, excluded in exclusions.items():
            self._chunks[chunk_id] = replace(self._chunks[chunk_id], excluded=excluded)

    def get_indexed(self, chunk_ids: Sequence[str]) -> Mapping[str, IndexedChunk]:
        """Inspect point identity without generating a query embedding."""
        return {
            chunk_id: IndexedChunk(
                chunk=embedded.chunk,
                company=embedded.company,
                published_at=embedded.published_at,
                embedding_fingerprint=embedded.embedding_fingerprint,
                dimension=len(embedded.embedding),
                excluded=embedded.excluded,
            )
            for chunk_id in chunk_ids
            if (embedded := self._chunks.get(chunk_id)) is not None
        }


def _cosine_similarity(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    if len(left) != len(right):
        raise ValueError("vectors must have the same dimension")
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return sum(left_value * right_value for left_value, right_value in zip(left, right, strict=True)) / (
        left_norm * right_norm
    )
