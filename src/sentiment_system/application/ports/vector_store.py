"""Port for indexing and retrieving embedded document chunks."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Protocol, runtime_checkable

from sentiment_system.application.ports.embeddings import Embedding
from sentiment_system.domain.documents import DocumentChunk


@dataclass(frozen=True, slots=True)
class EmbeddedChunk:
    """A chunk and the metadata required for leakage-safe retrieval."""

    chunk: DocumentChunk
    company: str
    published_at: date
    embedding: Embedding
    excluded: bool = False
    embedding_fingerprint: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.chunk, DocumentChunk):
            raise ValueError("chunk must be a DocumentChunk")
        if not isinstance(self.company, str) or not self.company.strip():
            raise ValueError("company is required")
        if not isinstance(self.published_at, date):
            raise ValueError("published_at must be a date")
        _validate_embedding(self.embedding)
        if not isinstance(self.excluded, bool):
            raise ValueError("excluded must be a boolean")
        if self.embedding_fingerprint is not None and (
            not isinstance(self.embedding_fingerprint, str) or not self.embedding_fingerprint.strip()
        ):
            raise ValueError("embedding_fingerprint must be non-empty when provided")


@dataclass(frozen=True, slots=True)
class IndexedChunk:
    """Stored point identity for compatibility checks without returning its vector."""

    chunk: DocumentChunk
    company: str
    published_at: date
    embedding_fingerprint: str | None
    dimension: int
    excluded: bool


@dataclass(frozen=True, slots=True)
class VectorQuery:
    """Provider-neutral vector search filters."""

    embedding: Embedding
    company: str | None = None
    as_of: date | None = None
    include_excluded: bool = False
    limit: int = 10
    processing_config_version: str | None = None
    chunk_ids: tuple[str, ...] | None = None
    published_before: date | None = None
    published_from: date | None = None

    def __post_init__(self) -> None:
        _validate_embedding(self.embedding)
        if self.company is not None and (not isinstance(self.company, str) or not self.company.strip()):
            raise ValueError("company must be a non-empty string when provided")
        if self.as_of is not None and not isinstance(self.as_of, date):
            raise ValueError("as_of must be a date when provided")
        if not isinstance(self.include_excluded, bool):
            raise ValueError("include_excluded must be a boolean")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.processing_config_version is not None and not self.processing_config_version.strip():
            raise ValueError("processing_config_version must be nonempty when provided")
        if self.chunk_ids is not None and (
            not isinstance(self.chunk_ids, tuple)
            or any(not isinstance(value, str) or not value.strip() for value in self.chunk_ids)
        ):
            raise ValueError("chunk_ids must be a tuple of nonempty identifiers")
        for value in (self.published_before, self.published_from):
            if value is not None and not isinstance(value, date):
                raise ValueError("publication bounds must be dates")
        if self.published_before is not None and self.published_from is not None:
            if self.published_from >= self.published_before:
                raise ValueError("publication bounds must describe a nonempty interval")


@dataclass(frozen=True, slots=True)
class VectorMatch:
    """One retrieved chunk and its similarity score."""

    chunk: DocumentChunk
    company: str
    published_at: date
    score: float
    excluded: bool


@runtime_checkable
class VectorStore(Protocol):
    """Index and search chunks without exposing a vector database client."""

    def upsert(self, chunks: Sequence[EmbeddedChunk]) -> None:
        """Insert or replace embedded chunks by chunk identifier."""

    def search(self, query: VectorQuery) -> tuple[VectorMatch, ...]:
        """Return the highest-scoring matching chunks first."""

    def set_excluded(self, exclusions: Mapping[str, bool]) -> None:
        """Update exclusion payloads by chunk ID without replacing embeddings."""

    def get_indexed(self, chunk_ids: Sequence[str]) -> Mapping[str, IndexedChunk]:
        """Return existing points by chunk ID, including excluded and legacy points."""


def _validate_embedding(embedding: Embedding) -> None:
    if not isinstance(embedding, tuple) or not embedding:
        raise ValueError("embedding must be a non-empty tuple")
    if any(
        not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) for value in embedding
    ):
        raise ValueError("embedding values must be finite numbers")
