"""Deterministic in-memory repositories for local development and tests."""

from collections.abc import Iterable
from datetime import date, datetime, timezone
from uuid import UUID

from sentiment_system.application.ports.repositories import ExperimentRunRepository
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


class InMemoryDocumentRepository:
    """Store documents by stable document identifier."""

    def __init__(self, documents: Iterable[SourceDocument] = ()) -> None:
        self._documents: dict[str, SourceDocument] = {}
        self._derivations: dict[str, str] = {}
        for document in documents:
            self.save(document)

    def save(self, document: SourceDocument) -> SourceDocument:
        stored = self._documents.get(self._derivations.get(document.derivation_id, document.document_id))
        if stored is not None and stored != document:
            fields = (
                "derivation_id",
                "raw_content",
                "published_at",
                "company",
                "source",
                "source_id",
                "document_type",
                "cleaned_content",
            )
            if any(getattr(stored, field) != getattr(document, field) for field in fields):
                raise ValueError("immutable document identity conflict")
            return stored
        self._documents.setdefault(document.document_id, document)
        self._derivations[document.derivation_id] = document.document_id
        return self._documents[document.document_id]

    def get(self, document_id: str) -> SourceDocument | None:
        return self._documents.get(document_id)

    def list_documents(self, *, company: str | None = None) -> tuple[SourceDocument, ...]:
        documents = (
            document for document in self._documents.values() if company is None or document.company == company
        )
        return tuple(sorted(documents, key=lambda item: (item.published_at, item.document_id)))


class InMemoryChunkDerivationRepository:
    """Test/development implementation of immutable processing artifacts."""

    def __init__(self) -> None:
        self._derivations: dict[tuple[str, str], ChunkDerivation] = {}
        self._embeddings: dict[str, tuple[float, ...]] = {}

    def save(self, derivation: "ChunkDerivation") -> None:
        key = (derivation.document_id, derivation.processing_config_version)
        if key in self._derivations and self._derivations[key] != derivation:
            raise ValueError("immutable chunk derivation conflict")
        self._derivations[key] = derivation

    def get(self, document_id: str, processing_config_version: str) -> "ChunkDerivation | None":
        return self._derivations.get((document_id, processing_config_version))

    def get_embedding(self, cache_key: str) -> tuple[float, ...] | None:
        return self._embeddings.get(cache_key)

    def save_embedding(self, cache_key: str, embedding: tuple[float, ...]) -> None:
        if cache_key in self._embeddings and self._embeddings[cache_key] != embedding:
            raise ValueError("immutable boundary embedding conflict")
        self._embeddings[cache_key] = embedding


class InMemoryContextRepository:
    """Keep every failure; publish exactly one successful artifact per request key."""

    def __init__(self) -> None:
        self._artifacts: dict[str, ContextArtifact] = {}
        self._cache: dict[str, str] = {}

    def save(self, artifact: ContextArtifact) -> ContextArtifact:
        if artifact.status == "completed":
            cached = self.get_cached(artifact.cache_key)
            if cached is not None:
                return cached
            self._cache[artifact.cache_key] = artifact.artifact_id
        self._artifacts[artifact.artifact_id] = artifact
        return artifact

    def get(self, artifact_id: str) -> ContextArtifact | None:
        return self._artifacts.get(artifact_id)

    def get_cached(self, cache_key: str) -> ContextArtifact | None:
        return self.get(self._cache.get(cache_key, ""))

    def list_for_chunk(self, chunk_id: str) -> tuple[ContextArtifact, ...]:
        return tuple(
            sorted(
                (a for a in self._artifacts.values() if a.source_chunk_id == chunk_id),
                key=lambda a: (a.created_at, a.artifact_id),
            )
        )


class InMemoryChunkRepository:
    """Store chunks by stable chunk identifier."""

    def __init__(self, chunks: Iterable[DocumentChunk] = ()) -> None:
        self._chunks: dict[str, DocumentChunk] = {}
        self._derivations: dict[tuple[str, str, int], str] = {}
        for chunk in chunks:
            self.save(chunk)

    def save(self, chunk: DocumentChunk) -> DocumentChunk:
        if chunk.chunk_id in self._chunks and self._chunks[chunk.chunk_id] != chunk:
            raise ValueError("immutable chunk identity conflict")
        key = (chunk.document_id, chunk.processing_config_version, chunk.ordinal)
        if key in self._derivations:
            stored = self._chunks[self._derivations[key]]
            if (
                stored.content != chunk.content
                or stored.provenance != chunk.provenance
                or stored.context_id != chunk.context_id
                or stored.generated_context != chunk.generated_context
            ):
                raise ValueError("immutable chunk derivation conflict")
            return stored
        self._chunks.setdefault(chunk.chunk_id, chunk)
        self._derivations[key] = chunk.chunk_id
        return self._chunks[chunk.chunk_id]

    def get(self, chunk_id: str) -> DocumentChunk | None:
        return self._chunks.get(chunk_id)

    def list_for_document(self, document_id: str) -> tuple[DocumentChunk, ...]:
        chunks = (chunk for chunk in self._chunks.values() if chunk.document_id == document_id)
        return tuple(sorted(chunks, key=lambda item: (item.ordinal, item.chunk_id)))


class InMemoryChunkScoreRepository:
    """Store append-only chunk scores by chunk and run identity."""

    def __init__(self, scores: Iterable[ChunkScoreRecord] = (), *, runs: ExperimentRunRepository | None = None) -> None:
        self._runs = runs
        self._by_chunk: dict[str, dict[str, ChunkScoreRecord]] = {}
        for score in scores:
            self.save(score)

    def save(self, score: ChunkScoreRecord) -> None:
        self._by_chunk.setdefault(score.chunk_id, {}).setdefault(score.run_id, score)

    def list_for_chunk(self, chunk_id: str) -> tuple[ChunkScoreRecord, ...]:
        scores = self._by_chunk.get(chunk_id, {}).values()

        def chronology(score: ChunkScoreRecord) -> tuple[datetime, str]:
            run = self._runs.get(score.run_id) if self._runs is not None else None
            return (run.started_at if run else datetime.min.replace(tzinfo=timezone.utc), score.run_id)

        return tuple(sorted(scores, key=chronology))


class InMemoryInvestmentThesisRepository:
    """Store structured theses by stable thesis identifier."""

    def __init__(self, theses: Iterable[InvestmentThesis] = ()) -> None:
        self._theses: dict[str, InvestmentThesis] = {}
        for thesis in theses:
            self.save(thesis)

    def save(self, thesis: InvestmentThesis) -> None:
        self._theses[thesis.thesis_id] = thesis

    def get(self, thesis_id: str) -> InvestmentThesis | None:
        return self._theses.get(thesis_id)

    def list_for_user(self, user_id: str) -> tuple[InvestmentThesis, ...]:
        theses = (thesis for thesis in self._theses.values() if thesis.user_id == user_id)
        return tuple(sorted(theses, key=lambda item: item.thesis_id))


class InMemoryUserAccountRepository:
    """Store investor accounts by immutable server-generated identifier."""

    def __init__(self, accounts: Iterable[UserAccount] = ()) -> None:
        self._accounts: dict[UUID, UserAccount] = {}
        for account in accounts:
            self.save(account)

    def save(self, account: UserAccount) -> None:
        self._accounts[account.user_id] = account

    def get_by_email(self, email: str) -> UserAccount | None:
        return next((account for account in self._accounts.values() if account.email == email), None)

    def get_by_username(self, username: str) -> UserAccount | None:
        return next((account for account in self._accounts.values() if account.username == username), None)

    def get_by_api_key_digest(self, api_key_digest: str) -> UserAccount | None:
        return next(
            (account for account in self._accounts.values() if account.api_key_digest == api_key_digest),
            None,
        )


class InMemorySnapshotRepository:
    """Store snapshots by company, as-of date, window, and run."""

    def __init__(self, snapshots: Iterable[CompanySentimentSnapshot] = ()) -> None:
        self._snapshots: dict[tuple[str, date, int, str], CompanySentimentSnapshot] = {}
        for snapshot in snapshots:
            self.save(snapshot)

    def save(self, snapshot: CompanySentimentSnapshot) -> None:
        key = (snapshot.company, snapshot.as_of, int(snapshot.window_days), snapshot.run_id)
        self._snapshots[key] = snapshot

    def list_for_company(
        self,
        company: str,
        *,
        as_of: date | None = None,
    ) -> tuple[CompanySentimentSnapshot, ...]:
        snapshots = (
            snapshot
            for snapshot in self._snapshots.values()
            if snapshot.company == company and (as_of is None or snapshot.as_of <= as_of)
        )
        return tuple(
            sorted(
                snapshots,
                key=lambda item: (item.as_of, int(item.window_days), item.run_id),
            )
        )


class InMemoryPredictionRepository:
    """Store predictions by their deterministic prediction key."""

    def __init__(self, predictions: Iterable[Prediction] = ()) -> None:
        self._predictions: dict[str, Prediction] = {}
        for prediction in predictions:
            self.save(prediction)

    def save(self, prediction: Prediction) -> None:
        self._predictions[prediction.prediction_id] = prediction

    def list_for_company(
        self,
        company: str,
        *,
        as_of: date | None = None,
    ) -> tuple[Prediction, ...]:
        predictions = (
            prediction
            for prediction in self._predictions.values()
            if prediction.company == company and (as_of is None or prediction.as_of <= as_of)
        )
        return tuple(
            sorted(
                predictions,
                key=lambda item: (
                    item.as_of,
                    int(item.lookback_days),
                    item.forecast_horizon_days,
                    item.run_id,
                    item.prediction_id,
                ),
            )
        )

    def list_for_user(self, user_id: str) -> tuple[Prediction, ...]:
        predictions = (prediction for prediction in self._predictions.values() if prediction.user_id == user_id)
        return tuple(
            sorted(
                predictions,
                key=lambda item: (
                    item.as_of,
                    item.company,
                    int(item.lookback_days),
                    item.forecast_horizon_days,
                    item.run_id,
                    item.prediction_id,
                ),
            )
        )


class InMemoryEvaluationReportRepository:
    """Store append-only evaluation reports by their generated identifier."""

    def __init__(self, reports: Iterable[EvaluationReport] = ()) -> None:
        self._reports: dict[str, EvaluationReport] = {}
        for report in reports:
            self.save(report)

    def save(self, report: EvaluationReport) -> None:
        self._reports.setdefault(report.report_id, report)

    def get(self, report_id: str) -> EvaluationReport | None:
        return self._reports.get(report_id)


class InMemoryProvenanceRepository:
    """Store secret-free provenance by run identifier."""

    def __init__(self, provenance: Iterable[ExperimentProvenance] = ()) -> None:
        self._provenance: dict[str, ExperimentProvenance] = {}
        for item in provenance:
            self.save(item)

    def save(self, provenance: ExperimentProvenance) -> None:
        existing = self._provenance.get(provenance.run_id)
        if existing is not None and existing.processing_config.get("status") != "started":
            return
        self._provenance[provenance.run_id] = provenance

    def get(self, run_id: str) -> ExperimentProvenance | None:
        return self._provenance.get(run_id)


class InMemoryExperimentRunRepository:
    """Store experiment runs by stable identifier."""

    def __init__(self, runs: Iterable[ExperimentRun] = ()) -> None:
        self._runs: dict[str, ExperimentRun] = {}
        for run in runs:
            self.save(run)

    def save(self, run: ExperimentRun) -> None:
        self._runs[run.run_id] = run

    def get(self, run_id: str) -> ExperimentRun | None:
        return self._runs.get(run_id)

    def list_runs(self) -> tuple[ExperimentRun, ...]:
        return tuple(sorted(self._runs.values(), key=lambda run: (run.started_at, run.run_id)))
