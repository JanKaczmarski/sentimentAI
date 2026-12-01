"""Ports for persistence of auditable domain values."""

from datetime import date
from typing import Protocol, runtime_checkable

from sentiment_system.application.ports.embeddings import Embedding
from sentiment_system.domain.accounts import UserAccount
from sentiment_system.domain.chunking import ChunkDerivation
from sentiment_system.domain.context import ContextArtifact
from sentiment_system.domain.documents import DocumentChunk, SourceDocument
from sentiment_system.domain.evaluation import EvaluationReport
from sentiment_system.domain.investment_thesis import InvestmentThesis
from sentiment_system.domain.predictions import (
    CompanySentimentSnapshot,
    ExperimentProvenance,
    ExperimentRun,
    Prediction,
)
from sentiment_system.domain.scoring import ChunkScoreRecord


@runtime_checkable
class DocumentRepository(Protocol):
    """Persist and query normalized source documents."""

    def save(self, document: SourceDocument) -> SourceDocument:
        """Persist immutably and return its canonical stored derivation/legacy identity."""

    def get(self, document_id: str) -> SourceDocument | None:
        """Return one document by identifier."""

    def list_documents(self, *, company: str | None = None) -> tuple[SourceDocument, ...]:
        """Return documents in deterministic publication order."""


@runtime_checkable
class ChunkRepository(Protocol):
    """Persist and query document chunks."""

    def save(self, chunk: DocumentChunk) -> DocumentChunk:
        """Insert an immutable chunk; identical writes are idempotent, conflicts fail."""

    def get(self, chunk_id: str) -> DocumentChunk | None:
        """Return one chunk by identifier."""

    def list_for_document(self, document_id: str) -> tuple[DocumentChunk, ...]:
        """Return chunks in ordinal order."""


class ChunkDerivationRepository(Protocol):
    """Immutable processing ledgers and content-addressed real boundary vectors."""

    def save(self, derivation: ChunkDerivation) -> None: ...

    def get(self, document_id: str, processing_config_version: str) -> ChunkDerivation | None: ...

    def get_embedding(self, cache_key: str) -> Embedding | None: ...

    def save_embedding(self, cache_key: str, embedding: Embedding) -> None: ...


class ContextRepository(Protocol):
    """Append-only attempts; first completed result per cache key is canonical."""

    def save(self, artifact: ContextArtifact) -> ContextArtifact: ...

    def get(self, artifact_id: str) -> ContextArtifact | None: ...

    def get_cached(self, cache_key: str) -> ContextArtifact | None: ...

    def list_for_chunk(self, chunk_id: str) -> tuple[ContextArtifact, ...]: ...


@runtime_checkable
class ChunkScoreRepository(Protocol):
    """Persist append-only investor-independent chunk scores."""

    def save(self, score: ChunkScoreRecord) -> None:
        """Insert one score for a chunk and experiment run."""

    def list_for_chunk(self, chunk_id: str) -> tuple[ChunkScoreRecord, ...]:
        """Return scores by (run started_at, run_id); unlinked records sort first."""


@runtime_checkable
class InvestmentThesisRepository(Protocol):
    """Persist structured Investment Theses."""

    def save(self, thesis: InvestmentThesis) -> None:
        """Insert or replace a thesis by its stable identifier."""

    def get(self, thesis_id: str) -> InvestmentThesis | None:
        """Return one thesis by identifier."""

    def list_for_user(self, user_id: str) -> tuple[InvestmentThesis, ...]:
        """Return a user's theses in deterministic identifier order."""


@runtime_checkable
class UserAccountRepository(Protocol):
    """Persist and query investor accounts without exposing API keys."""

    def save(self, account: UserAccount) -> None:
        """Persist an account with its one-way API-key digest."""

    def get_by_email(self, email: str) -> UserAccount | None:
        """Return an account by its normalized email address."""

    def get_by_username(self, username: str) -> UserAccount | None:
        """Return an account by its normalized username."""

    def get_by_api_key_digest(self, api_key_digest: str) -> UserAccount | None:
        """Return an account by its one-way API-key digest."""


@runtime_checkable
class SnapshotRepository(Protocol):
    """Persist investor-independent company snapshots."""

    def save(self, snapshot: CompanySentimentSnapshot) -> None:
        """Insert or replace a snapshot by company, date, window, and run."""

    def list_for_company(
        self,
        company: str,
        *,
        as_of: date | None = None,
    ) -> tuple[CompanySentimentSnapshot, ...]:
        """Return snapshots optionally limited to an as-of date."""


@runtime_checkable
class PredictionRepository(Protocol):
    """Persist auditable predictions."""

    def save(self, prediction: Prediction) -> None:
        """Insert or replace a prediction by its stable prediction key."""

    def list_for_company(
        self,
        company: str,
        *,
        as_of: date | None = None,
    ) -> tuple[Prediction, ...]:
        """Return predictions optionally limited to an as-of date."""

    def list_for_user(self, user_id: str) -> tuple[Prediction, ...]:
        """Return predictions owned by one user in deterministic order."""


@runtime_checkable
class EvaluationReportRepository(Protocol):
    """Persist append-only reproducible market-outcome reports."""

    def save(self, report: EvaluationReport) -> None:
        """Store an evaluation report without replacing historical evidence."""

    def get(self, report_id: str) -> EvaluationReport | None:
        """Return one report by its stable identifier."""


@runtime_checkable
class ExperimentProvenanceRepository(Protocol):
    """Persist secret-free experiment provenance by run identifier."""

    def save(self, provenance: ExperimentProvenance) -> None:
        """Insert/update explicitly started artifacts; retain finalized and legacy provenance."""

    def get(self, run_id: str) -> ExperimentProvenance | None:
        """Return provenance for one run."""


@runtime_checkable
class ExperimentRunRepository(Protocol):
    """Persist experiment run state and configuration."""

    def save(self, run: ExperimentRun) -> None:
        """Insert or update the state of one run."""

    def get(self, run_id: str) -> ExperimentRun | None:
        """Return one run by identifier."""

    def list_runs(self) -> tuple[ExperimentRun, ...]:
        """Return runs by (started_at, run_id), including failed/unfinished runs."""
