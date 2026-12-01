"""PostgreSQL persistence for auditable research records."""

from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from sentiment_system.application.ports.repositories import (
    ChunkRepository,
    ChunkScoreRepository,
    DocumentRepository,
    EvaluationReportRepository,
    ExperimentProvenanceRepository,
    ExperimentRunRepository,
    InvestmentThesisRepository,
    PredictionRepository,
    SnapshotRepository,
    UserAccountRepository,
)
from sentiment_system.domain.accounts import UserAccount
from sentiment_system.domain.chunking import ChunkDerivation, ProcessingSpan, fingerprint, provenance_from_dict
from sentiment_system.domain.context import ContextArtifact
from sentiment_system.domain.documents import DocumentChunk, SourceArtifact, SourceDocument, SourceProvenance
from sentiment_system.domain.evaluation import (
    EvaluationExclusion,
    EvaluationMetric,
    EvaluationObservation,
    EvaluationReport,
    EvaluationVariant,
)
from sentiment_system.domain.investment_thesis import (
    InvestmentHorizon,
    InvestmentStyle,
    InvestmentThesis,
    RiskTolerance,
)
from sentiment_system.domain.predictions import (
    CompanySentimentSnapshot,
    ExperimentProvenance,
    ExperimentRun,
    Prediction,
    PredictionEvidence,
    SnapshotWindow,
)
from sentiment_system.domain.scoring import ChunkScoreRecord
from sentiment_system.domain.sentiment import PersonalizedSentiment, SentimentLabel, SentimentScore


class PostgresDatabase:
    """Open PostgreSQL connections and apply repository-owned migrations."""

    def __init__(self, dsn: str, migrations_dir: Path | None = None) -> None:
        if not dsn.strip():
            raise ValueError("dsn is required")
        self._dsn = dsn
        self._migrations_dir = migrations_dir or Path(__file__).resolve().parent / "migrations"

    def connect(self) -> Any:
        """Return a row-dict connection managed by the caller."""
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def migrate(self) -> None:
        """Apply each unapplied SQL migration exactly once."""
        migration_files = sorted(self._migrations_dir.glob("*.sql"))
        if not migration_files:
            raise ValueError(f"no migrations found in {self._migrations_dir}")

        with self.connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version text PRIMARY KEY,
                    applied_at timestamptz NOT NULL DEFAULT now()
                )
                """)
            applied = {row["version"] for row in connection.execute("SELECT version FROM schema_migrations")}
            for migration_file in migration_files:
                version = migration_file.name
                if version in applied:
                    continue
                connection.execute(migration_file.read_text(encoding="utf-8"))
                connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))


class _PostgresRepository:
    """Shared connection access for concrete PostgreSQL repositories."""

    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database


class PostgresUserAccountRepository(_PostgresRepository, UserAccountRepository):
    """Persist accounts without storing raw API keys."""

    def save(self, account: UserAccount) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO user_accounts (user_id, email, username, api_key_digest)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    email = EXCLUDED.email,
                    username = EXCLUDED.username,
                    api_key_digest = EXCLUDED.api_key_digest
                """,
                (account.user_id, account.email, account.username, account.api_key_digest),
            )

    def get_by_email(self, email: str) -> UserAccount | None:
        return self._get_one("email", email)

    def get_by_username(self, username: str) -> UserAccount | None:
        return self._get_one("username", username)

    def get_by_api_key_digest(self, api_key_digest: str) -> UserAccount | None:
        return self._get_one("api_key_digest", api_key_digest)

    def _get_one(self, column: str, value: str) -> UserAccount | None:
        with self._database.connect() as connection:
            row = connection.execute(f"SELECT * FROM user_accounts WHERE {column} = %s", (value,)).fetchone()
        return None if row is None else _account_from_row(row)


class PostgresInvestmentThesisRepository(_PostgresRepository, InvestmentThesisRepository):
    """Persist user-owned structured theses and their company assignments."""

    def save(self, thesis: InvestmentThesis) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO investment_theses (
                    thesis_id, user_id, risk_tolerance, investment_horizon, investment_style, description
                ) VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (thesis_id) DO UPDATE SET
                    risk_tolerance = EXCLUDED.risk_tolerance,
                    investment_horizon = EXCLUDED.investment_horizon,
                    investment_style = EXCLUDED.investment_style,
                    description = EXCLUDED.description,
                    updated_at = now()
                """,
                (
                    thesis.thesis_id,
                    thesis.user_id,
                    thesis.risk_tolerance.value,
                    thesis.investment_horizon.value,
                    thesis.investment_style.value,
                    thesis.description,
                ),
            )
            connection.execute("DELETE FROM investment_thesis_companies WHERE thesis_id = %s", (thesis.thesis_id,))
            for ordinal, company in enumerate(thesis.companies):
                connection.execute(
                    """
                    INSERT INTO investment_thesis_companies (thesis_id, ordinal, company)
                    VALUES (%s, %s, %s)
                    """,
                    (thesis.thesis_id, ordinal, company),
                )

    def get(self, thesis_id: str) -> InvestmentThesis | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT thesis_id::text, user_id::text, risk_tolerance, investment_horizon, investment_style, description "
                "FROM investment_theses WHERE thesis_id = %s",
                (thesis_id,),
            ).fetchone()
            if row is None:
                return None
            company_rows = connection.execute(
                "SELECT company FROM investment_thesis_companies WHERE thesis_id = %s ORDER BY ordinal",
                (thesis_id,),
            ).fetchall()
        return _thesis_from_row(row, company_rows)

    def list_for_user(self, user_id: str) -> tuple[InvestmentThesis, ...]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT thesis_id::text, user_id::text, risk_tolerance, investment_horizon, investment_style, description
                FROM investment_theses WHERE user_id = %s ORDER BY thesis_id
                """,
                (user_id,),
            ).fetchall()
            theses = []
            for row in rows:
                company_rows = connection.execute(
                    "SELECT company FROM investment_thesis_companies WHERE thesis_id = %s ORDER BY ordinal",
                    (row["thesis_id"],),
                ).fetchall()
                theses.append(_thesis_from_row(row, company_rows))
        return tuple(theses)


class PostgresDocumentRepository(_PostgresRepository, DocumentRepository):
    """Persist normalized source documents and their content hashes."""

    def save(self, document: SourceDocument) -> SourceDocument:
        with self._database.connect() as connection:
            revision = document.source_revision_id
            if revision is not None:
                # Serialize one source revision, including first-time inserts, so
                # concurrent ingestion cannot publish duplicate derivations.
                connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (revision,))
                connection.execute(
                    "INSERT INTO source_revisions VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (revision, document.company, document.source, document.source_id, document.original_byte_sha256),
                )
                existing = connection.execute(
                    "SELECT d.* FROM source_documents d JOIN document_derivations a USING (document_id) "
                    "WHERE a.derivation_id = %s",
                    (document.derivation_id,),
                ).fetchone()
                if existing is not None:
                    stored = _document_from_row(existing)
                    _require_same_document_content(stored, document)
                    self._record_membership(connection, stored.document_id, document)
                    return stored
            connection.execute(
                """
                INSERT INTO source_documents (
                    document_id, source_id, company, source, published_at,
                    document_type, raw_content, cleaned_content,
                    raw_content_sha256, source_raw_sha256, cleaned_content_sha256,
                    manifest_version, manifest_provenance, source_artifact, cleaning_version, source_revision_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (document_id) DO NOTHING
                """,
                _document_values(document),
            )
            stored = _document_from_row(
                connection.execute(
                    "SELECT * FROM source_documents WHERE document_id = %s",
                    (document.document_id,),
                ).fetchone()
            )
            _require_same_document_content(stored, document)
            if revision is not None:
                connection.execute(
                    "INSERT INTO document_derivations VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (document.derivation_id, stored.document_id),
                )
            self._record_membership(connection, stored.document_id, document)
            return stored

    @staticmethod
    def _record_membership(connection: Any, document_id: str, document: SourceDocument) -> None:
        provenance = _source_provenance_json(document.provenance)
        connection.execute(
            "INSERT INTO document_manifest_memberships VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (document_id, document.manifest_version, Jsonb(provenance)),
        )
        existing = connection.execute(
            "SELECT provenance FROM document_manifest_memberships WHERE document_id = %s AND manifest_version = %s",
            (document_id, document.manifest_version),
        ).fetchone()
        if existing["provenance"] != provenance:
            raise ValueError("immutable manifest membership conflict")

    def get(self, document_id: str) -> SourceDocument | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM source_documents WHERE document_id = %s", (document_id,)).fetchone()
        return None if row is None else _document_from_row(row)

    def list_documents(self, *, company: str | None = None) -> tuple[SourceDocument, ...]:
        query = "SELECT * FROM source_documents"
        parameters: tuple[object, ...] = ()
        if company is not None:
            query += " WHERE company = %s"
            parameters = (company,)
        query += " ORDER BY published_at, document_id"
        with self._database.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(_document_from_row(row) for row in rows)


class PostgresChunkRepository(_PostgresRepository, ChunkRepository):
    """Persist stable document chunks and their processing configuration."""

    def save(self, chunk: DocumentChunk) -> DocumentChunk:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO chunks (
                    chunk_id, document_id, ordinal, content, content_sha256,
                    processing_config_version, provenance, context_id, generated_context
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    chunk.chunk_id,
                    chunk.document_id,
                    chunk.ordinal,
                    chunk.content,
                    _content_hash(chunk.content),
                    chunk.processing_config_version,
                    Jsonb(asdict(chunk.provenance) if chunk.provenance else {}),
                    chunk.context_id,
                    chunk.generated_context,
                ),
            )
            stored = connection.execute(
                "SELECT * FROM chunks WHERE chunk_id = %s OR "
                "(document_id = %s AND processing_config_version = %s AND ordinal = %s) ORDER BY chunk_id",
                (chunk.chunk_id, chunk.document_id, chunk.processing_config_version, chunk.ordinal),
            ).fetchall()
            if len(stored) != 1:
                raise ValueError("immutable chunk identity conflict")
            canonical = _chunk_from_row(stored[0])
            if (canonical.document_id, canonical.ordinal, canonical.content, canonical.processing_config_version) != (
                chunk.document_id,
                chunk.ordinal,
                chunk.content,
                chunk.processing_config_version,
            ):
                raise ValueError("immutable chunk identity conflict")
            if (
                canonical.provenance != chunk.provenance
                or canonical.context_id != chunk.context_id
                or canonical.generated_context != chunk.generated_context
            ):
                raise ValueError("immutable chunk provenance conflict")
            return canonical

    def get(self, chunk_id: str) -> DocumentChunk | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM chunks WHERE chunk_id = %s", (chunk_id,)).fetchone()
        return None if row is None else _chunk_from_row(row)

    def list_for_document(self, document_id: str) -> tuple[DocumentChunk, ...]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM chunks WHERE document_id = %s ORDER BY ordinal, chunk_id", (document_id,)
            ).fetchall()
        return tuple(_chunk_from_row(row) for row in rows)


class PostgresContextRepository(_PostgresRepository):
    """Immutable attempts and atomic first-success publication across workers."""

    def save(self, artifact: ContextArtifact) -> ContextArtifact:
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO chunk_context_artifacts VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (
                    artifact.artifact_id,
                    artifact.cache_key,
                    artifact.source_chunk_id,
                    artifact.status,
                    Jsonb(asdict(artifact)),
                ),
            )
            row = connection.execute(
                "SELECT artifact_id, artifact FROM chunk_context_artifacts WHERE artifact_id = %s OR "
                "(cache_key = %s AND status = 'completed') ORDER BY artifact_id LIMIT 1",
                (artifact.artifact_id, artifact.cache_key if artifact.status == "completed" else ""),
            ).fetchone()
        return self._decode(row)

    @staticmethod
    def _decode(row: Mapping[str, Any]) -> ContextArtifact:
        artifact = ContextArtifact(**row["artifact"])
        if artifact.artifact_id != row["artifact_id"]:
            raise ValueError("corrupt context artifact")
        return artifact

    def get(self, artifact_id: str) -> ContextArtifact | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM chunk_context_artifacts WHERE artifact_id = %s", (artifact_id,)
            ).fetchone()
        return self._decode(row) if row else None

    def get_cached(self, cache_key: str) -> ContextArtifact | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM chunk_context_artifacts WHERE cache_key = %s AND status = 'completed'", (cache_key,)
            ).fetchone()
        return self._decode(row) if row else None

    def list_for_chunk(self, chunk_id: str) -> tuple[ContextArtifact, ...]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM chunk_context_artifacts WHERE source_chunk_id = %s ORDER BY artifact_id", (chunk_id,)
            ).fetchall()
        return tuple(sorted((self._decode(row) for row in rows), key=lambda a: (a.created_at, a.artifact_id)))


class PostgresChunkDerivationRepository(_PostgresRepository):
    """Append-only ledgers and checksum-verified boundary embeddings."""

    def save(self, derivation: ChunkDerivation) -> None:
        artifact = derivation.to_dict()
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO chunk_derivations VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (derivation.document_id, derivation.processing_config_version, Jsonb(artifact)),
            )
            stored = connection.execute(
                "SELECT artifact FROM chunk_derivations WHERE document_id = %s AND processing_config_version = %s",
                (derivation.document_id, derivation.processing_config_version),
            ).fetchone()
            if fingerprint(stored["artifact"]) != fingerprint(artifact):
                raise ValueError("immutable chunk derivation conflict")

    def get(self, document_id: str, processing_config_version: str) -> ChunkDerivation | None:
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT artifact FROM chunk_derivations WHERE document_id = %s AND processing_config_version = %s",
                (document_id, processing_config_version),
            ).fetchone()
        if row is None:
            return None
        payload = row["artifact"]
        return ChunkDerivation(
            **{key: value for key, value in payload.items() if key != "spans"},
            spans=tuple(ProcessingSpan(**value) for value in payload["spans"]),
        )

    def get_embedding(self, cache_key: str) -> tuple[float, ...] | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM boundary_embeddings WHERE cache_key = %s", (cache_key,)).fetchone()
        if row is None:
            return None
        if fingerprint(row["embedding"]) != row["embedding_sha256"]:
            raise ValueError("corrupt boundary embedding")
        return tuple(float(value) for value in row["embedding"])

    def save_embedding(self, cache_key: str, embedding: tuple[float, ...]) -> None:
        checksum = fingerprint(embedding)
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO boundary_embeddings VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (cache_key, Jsonb(embedding), checksum),
            )
            row = connection.execute(
                "SELECT embedding_sha256 FROM boundary_embeddings WHERE cache_key = %s", (cache_key,)
            ).fetchone()
            if row["embedding_sha256"] != checksum:
                raise ValueError("immutable boundary embedding conflict")


class PostgresExperimentRunRepository(_PostgresRepository, ExperimentRunRepository):
    """Persist mutable run state while retaining its configuration."""

    def save(self, run: ExperimentRun) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO experiment_runs (
                    run_id, run_type, status, started_at, completed_at, configuration
                ) VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id) DO UPDATE SET
                    run_type = EXCLUDED.run_type,
                    status = EXCLUDED.status,
                    started_at = EXCLUDED.started_at,
                    completed_at = EXCLUDED.completed_at,
                    configuration = EXCLUDED.configuration
                """,
                (
                    run.run_id,
                    run.run_type,
                    run.status,
                    run.started_at,
                    run.completed_at,
                    _jsonb(run.configuration),
                ),
            )

    def get(self, run_id: str) -> ExperimentRun | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM experiment_runs WHERE run_id = %s", (run_id,)).fetchone()
        return None if row is None else _run_from_row(row)

    def list_runs(self) -> tuple[ExperimentRun, ...]:
        with self._database.connect() as connection:
            rows = connection.execute("SELECT * FROM experiment_runs ORDER BY started_at, run_id").fetchall()
        return tuple(_run_from_row(row) for row in rows)


class PostgresProvenanceRepository(_PostgresRepository, ExperimentProvenanceRepository):
    """Persist secret-free provider and processing artifacts by run."""

    def save(self, provenance: ExperimentProvenance) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO experiment_provenance (
                    run_id, input_source, input_version, processing_config,
                    model_provider, model_name, prompt, raw_response,
                    parsed_output, thesis_parameters, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id) DO UPDATE SET
                    input_source = EXCLUDED.input_source,
                    input_version = EXCLUDED.input_version,
                    processing_config = EXCLUDED.processing_config,
                    model_provider = EXCLUDED.model_provider,
                    model_name = EXCLUDED.model_name,
                    prompt = EXCLUDED.prompt,
                    raw_response = EXCLUDED.raw_response,
                    parsed_output = EXCLUDED.parsed_output,
                    thesis_parameters = EXCLUDED.thesis_parameters,
                    created_at = EXCLUDED.created_at
                WHERE experiment_provenance.processing_config->>'status' = 'started'
                """,
                (
                    provenance.run_id,
                    provenance.input_source,
                    provenance.input_version,
                    _jsonb(provenance.processing_config),
                    provenance.model_provider,
                    provenance.model_name,
                    provenance.prompt,
                    provenance.raw_response,
                    _jsonb(provenance.parsed_output),
                    _jsonb(provenance.thesis_parameters),
                    provenance.created_at,
                ),
            )

    def get(self, run_id: str) -> ExperimentProvenance | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM experiment_provenance WHERE run_id = %s", (run_id,)).fetchone()
        return None if row is None else _provenance_from_row(row)


class PostgresChunkScoreRepository(_PostgresRepository, ChunkScoreRepository):
    """Persist chunk scores append-only by chunk and experiment run."""

    def save(self, score: ChunkScoreRecord) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO chunk_scores (
                    chunk_id, run_id, sentiment_score, sentiment_label,
                    importance_score, confidence, excluded, prompt,
                    raw_response, parsed_output, token_usage
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (chunk_id, run_id) DO NOTHING
                """,
                (
                    score.chunk_id,
                    score.run_id,
                    score.sentiment.score,
                    score.sentiment.label.value,
                    score.importance_score,
                    score.sentiment.confidence,
                    score.excluded,
                    score.prompt,
                    score.raw_response,
                    _jsonb(score.parsed_output),
                    _jsonb(score.token_usage),
                ),
            )

    def list_for_chunk(self, chunk_id: str) -> tuple[ChunkScoreRecord, ...]:
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT scores.* FROM chunk_scores AS scores
                LEFT JOIN experiment_runs AS runs ON runs.run_id = scores.run_id
                WHERE scores.chunk_id = %s
                ORDER BY runs.started_at NULLS FIRST, scores.run_id
                """,
                (chunk_id,),
            ).fetchall()
        return tuple(_score_from_row(row) for row in rows)


class PostgresSnapshotRepository(_PostgresRepository, SnapshotRepository):
    """Persist append-only company sentiment snapshots and evidence lineage."""

    def save(self, snapshot: CompanySentimentSnapshot) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO company_sentiment_snapshots (
                    company, as_of, window_days, sentiment_score,
                    sentiment_label, confidence, run_id, rule_version
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (company, as_of, window_days, run_id) DO NOTHING
                """,
                (
                    snapshot.company,
                    snapshot.as_of,
                    int(snapshot.window_days),
                    snapshot.sentiment.score,
                    snapshot.sentiment.label.value,
                    snapshot.sentiment.confidence,
                    snapshot.run_id,
                    snapshot.rule_version,
                ),
            )
            for rank, evidence in enumerate(snapshot.evidence, start=1):
                connection.execute(
                    """
                    INSERT INTO company_sentiment_snapshot_evidence (
                        company, as_of, window_days, run_id, evidence_rank,
                        chunk_id, published_at, sentiment_score, sentiment_label,
                        sentiment_confidence, importance_score, excerpt, context_id, generated_context
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        snapshot.company,
                        snapshot.as_of,
                        int(snapshot.window_days),
                        snapshot.run_id,
                        rank,
                        evidence.chunk_id,
                        evidence.published_at,
                        evidence.sentiment.score,
                        evidence.sentiment.label.value,
                        evidence.sentiment.confidence,
                        evidence.importance_score,
                        evidence.excerpt,
                        evidence.context_id,
                        evidence.generated_context,
                    ),
                )

    def list_for_company(
        self,
        company: str,
        *,
        as_of: date | None = None,
    ) -> tuple[CompanySentimentSnapshot, ...]:
        query = "SELECT * FROM company_sentiment_snapshots WHERE company = %s"
        parameters: tuple[object, ...] = (company,)
        if as_of is not None:
            query += " AND as_of <= %s"
            parameters += (as_of,)
        query += " ORDER BY as_of, window_days, run_id"
        with self._database.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
            snapshots = []
            for row in rows:
                evidence_rows = connection.execute(
                    """
                    SELECT chunk_id, published_at, sentiment_score, sentiment_label,
                           sentiment_confidence, importance_score, excerpt, context_id, generated_context
                    FROM company_sentiment_snapshot_evidence
                    WHERE company = %s AND as_of = %s AND window_days = %s AND run_id = %s
                    ORDER BY evidence_rank
                    """,
                    (row["company"], row["as_of"], row["window_days"], row["run_id"]),
                ).fetchall()
                snapshots.append(_snapshot_from_row(row, evidence_rows))
        return tuple(snapshots)


class PostgresPredictionRepository(_PostgresRepository, PredictionRepository):
    """Persist predictions and their source evidence."""

    def save(self, prediction: Prediction) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO predictions (
                    company, as_of, lookback_days, forecast_horizon_days, user_id,
                    base_score, base_label, personalized_score, personalized_label,
                    base_confidence, personalized_confidence, confidence, reasoning, run_id,
                    prediction_id, rule_version, run_metadata, thesis_parameters
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (prediction_id) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    base_score = EXCLUDED.base_score,
                    base_label = EXCLUDED.base_label,
                    base_confidence = EXCLUDED.base_confidence,
                    personalized_score = EXCLUDED.personalized_score,
                    personalized_label = EXCLUDED.personalized_label,
                    personalized_confidence = EXCLUDED.personalized_confidence,
                    confidence = EXCLUDED.confidence,
                    reasoning = EXCLUDED.reasoning,
                    rule_version = EXCLUDED.rule_version,
                    run_metadata = EXCLUDED.run_metadata,
                    thesis_parameters = EXCLUDED.thesis_parameters
                """,
                (
                    prediction.company,
                    prediction.as_of,
                    int(prediction.lookback_days),
                    prediction.forecast_horizon_days,
                    prediction.user_id,
                    prediction.base_sentiment.score,
                    prediction.base_sentiment.label.value,
                    prediction.personalized_sentiment.score,
                    prediction.personalized_sentiment.label.value,
                    prediction.base_sentiment.confidence,
                    prediction.personalized_sentiment.confidence,
                    prediction.confidence,
                    prediction.reasoning,
                    prediction.run_id,
                    prediction.prediction_id,
                    prediction.rule_version,
                    _jsonb(prediction.run_metadata),
                    _jsonb(prediction.thesis_parameters),
                ),
            )
            for rank, evidence in enumerate(prediction.evidence, start=1):
                connection.execute(
                    """
                    INSERT INTO prediction_evidence (
                        company, as_of, lookback_days, forecast_horizon_days, run_id,
                        evidence_rank, chunk_id, published_at, sentiment_score,
                        sentiment_label, sentiment_confidence, importance_score, excerpt, prediction_id,
                        context_id, generated_context
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        prediction.company,
                        prediction.as_of,
                        int(prediction.lookback_days),
                        prediction.forecast_horizon_days,
                        prediction.run_id,
                        rank,
                        evidence.chunk_id,
                        evidence.published_at,
                        evidence.sentiment.score,
                        evidence.sentiment.label.value,
                        evidence.sentiment.confidence,
                        evidence.importance_score,
                        evidence.excerpt,
                        prediction.prediction_id,
                        evidence.context_id,
                        evidence.generated_context,
                    ),
                )

    def list_for_company(self, company: str, *, as_of: date | None = None) -> tuple[Prediction, ...]:
        return self._list("company = %s", (company,), as_of=as_of)

    def list_for_user(self, user_id: str) -> tuple[Prediction, ...]:
        return self._list("user_id = %s", (user_id,), as_of=None)

    def _list(self, condition: str, values: tuple[object, ...], *, as_of: date | None) -> tuple[Prediction, ...]:
        query = f"SELECT * FROM predictions WHERE {condition}"
        parameters = values
        if as_of is not None:
            query += " AND as_of <= %s"
            parameters += (as_of,)
        query += " ORDER BY as_of, company, lookback_days, forecast_horizon_days, run_id, prediction_id"
        with self._database.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
            predictions = []
            for row in rows:
                evidence_rows = connection.execute(
                    """
                    SELECT chunk_id, published_at, sentiment_score, sentiment_label,
                           sentiment_confidence, importance_score, excerpt, context_id, generated_context
                    FROM prediction_evidence
                    WHERE prediction_id = %s
                    ORDER BY evidence_rank
                    """,
                    (row["prediction_id"],),
                ).fetchall()
                predictions.append(_prediction_from_row(row, evidence_rows))
        return tuple(predictions)


class PostgresEvaluationReportRepository(_PostgresRepository, EvaluationReportRepository):
    """Persist append-only evaluation reports as immutable JSON audit records."""

    def save(self, report: EvaluationReport) -> None:
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO evaluation_reports (
                    report_id, created_at, corpus_manifest_version, market_snapshot_version,
                    observations, exclusions, metrics
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (report_id) DO NOTHING
                """,
                (
                    report.report_id,
                    report.created_at,
                    report.corpus_manifest_version,
                    report.market_snapshot_version,
                    Jsonb([_observation_json(item) for item in report.observations]),
                    Jsonb([_exclusion_json(item) for item in report.exclusions]),
                    Jsonb([_metric_json(item) for item in report.metrics]),
                ),
            )

    def get(self, report_id: str) -> EvaluationReport | None:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM evaluation_reports WHERE report_id = %s", (report_id,)).fetchone()
        return None if row is None else _evaluation_report_from_row(row)


def _document_values(document: SourceDocument) -> tuple[object, ...]:
    return (
        document.document_id,
        document.source_id,
        document.company,
        document.source,
        document.published_at,
        document.document_type,
        document.raw_content,
        document.cleaned_content,
        _content_hash(document.raw_content),
        _source_raw_hash(document),
        _content_hash(document.cleaned_content),
        document.manifest_version,
        Jsonb(_source_provenance_json(document.provenance)),
        Jsonb(_artifact_json(document.artifact)),
        document.provenance.parser_version if document.provenance else document.cleaning_version,
        document.source_revision_id,
    )


def _account_from_row(row: Mapping[str, Any]) -> UserAccount:
    return UserAccount(
        user_id=row["user_id"],
        email=row["email"],
        username=row["username"],
        api_key_digest=row["api_key_digest"],
    )


def _thesis_from_row(row: Mapping[str, Any], company_rows: list[Mapping[str, Any]]) -> InvestmentThesis:
    return InvestmentThesis(
        thesis_id=row["thesis_id"],
        user_id=row["user_id"],
        companies=tuple(company_row["company"] for company_row in company_rows),
        risk_tolerance=RiskTolerance(row["risk_tolerance"]),
        investment_horizon=InvestmentHorizon(row["investment_horizon"]),
        investment_style=InvestmentStyle(row["investment_style"]),
        description=row["description"],
    )


def _content_hash(content: str) -> str:
    return sha256(content.encode("utf-8")).hexdigest()


def _source_raw_hash(document: SourceDocument) -> str | None:
    return document.original_byte_sha256


def _require_same_document_content(stored: SourceDocument, incoming: SourceDocument) -> None:
    fields = ("company", "source", "source_id", "published_at", "document_type", "raw_content", "cleaned_content")
    if any(getattr(stored, field) != getattr(incoming, field) for field in fields):
        raise ValueError("immutable document identity/content conflict")
    if stored.original_byte_sha256 != incoming.original_byte_sha256:
        raise ValueError("immutable document original-byte identity conflict")


def _artifact_json(artifact: SourceArtifact | None) -> dict[str, object]:
    if artifact is None:
        return {}
    return {
        "sha256": artifact.sha256,
        "path": artifact.path,
        "source_url": artifact.source_url,
        "retrieved_at": artifact.retrieved_at.isoformat() if artifact.retrieved_at else None,
        "form": artifact.form,
        "form_items": list(artifact.form_items),
    }


def _artifact_from_json(value: Any) -> SourceArtifact | None:
    if value == {}:
        return None
    return SourceArtifact(
        sha256=value["sha256"],
        path=value["path"],
        source_url=value["source_url"],
        retrieved_at=datetime.fromisoformat(value["retrieved_at"]) if value["retrieved_at"] else None,
        form=value["form"],
        form_items=tuple(value["form_items"]),
    )


def _document_from_row(row: Mapping[str, Any]) -> SourceDocument:
    return SourceDocument(
        document_id=row["document_id"],
        source_id=row["source_id"],
        company=row["company"],
        source=row["source"],
        published_at=row["published_at"],
        document_type=row["document_type"],
        raw_content=row["raw_content"],
        cleaned_content=row["cleaned_content"],
        manifest_version=row["manifest_version"],
        provenance=_source_provenance_from_json(row["manifest_provenance"]),
        artifact=_artifact_from_json(row["source_artifact"]),
        cleaning_version=row["cleaning_version"],
    )


def _source_provenance_json(provenance: SourceProvenance | None) -> dict[str, object]:
    if provenance is None:
        return {}
    return {
        "manifest_record_id": provenance.manifest_record_id,
        "source_url": provenance.source_url,
        "retrieved_at": provenance.retrieved_at.isoformat(),
        "raw_path": provenance.raw_path,
        "raw_sha256": provenance.raw_sha256,
        "cleaned_path": provenance.cleaned_path,
        "cleaned_sha256": provenance.cleaned_sha256,
        "parser_version": provenance.parser_version,
        "source_type": provenance.source_type,
        "form": provenance.form,
        "form_items": list(provenance.form_items),
        "content_group_id": provenance.content_group_id,
        "canonical_for_scoring": provenance.canonical_for_scoring,
        "evaluation_member": provenance.evaluation_member,
        "sector": provenance.sector,
        "sector_source_url": provenance.sector_source_url,
        "sector_retrieved_at": provenance.sector_retrieved_at.isoformat(),
    }


def _source_provenance_from_json(value: object) -> SourceProvenance | None:
    if value == {}:
        return None
    if not isinstance(value, dict):
        raise ValueError("stored document provenance must be an object")
    return SourceProvenance(
        manifest_record_id=_provenance_string(value, "manifest_record_id"),
        source_url=_provenance_string(value, "source_url"),
        retrieved_at=_provenance_timestamp(value, "retrieved_at"),
        raw_path=_provenance_string(value, "raw_path"),
        raw_sha256=_provenance_string(value, "raw_sha256"),
        cleaned_path=_provenance_string(value, "cleaned_path"),
        cleaned_sha256=_provenance_string(value, "cleaned_sha256"),
        parser_version=_provenance_string(value, "parser_version"),
        source_type=_provenance_string(value, "source_type"),
        form=_provenance_optional_string(value, "form"),
        form_items=_provenance_string_list(value, "form_items"),
        content_group_id=_provenance_string(value, "content_group_id"),
        canonical_for_scoring=_provenance_boolean(value, "canonical_for_scoring"),
        evaluation_member=_provenance_boolean(value, "evaluation_member"),
        sector=_provenance_string(value, "sector"),
        sector_source_url=_provenance_string(value, "sector_source_url"),
        sector_retrieved_at=_provenance_timestamp(value, "sector_retrieved_at"),
    )


def _provenance_string(value: dict[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item.strip():
        raise ValueError(f"stored document provenance field {key} is required")
    return item


def _provenance_optional_string(value: dict[str, object], key: str) -> str | None:
    item = value.get(key)
    if item is None:
        return None
    if not isinstance(item, str) or not item.strip():
        raise ValueError(f"stored document provenance field {key} must be a non-empty string or null")
    return item


def _provenance_string_list(value: dict[str, object], key: str) -> tuple[str, ...]:
    item = value.get(key)
    if not isinstance(item, list) or any(not isinstance(part, str) or not part.strip() for part in item):
        raise ValueError(f"stored document provenance field {key} must be a string list")
    return tuple(item)


def _provenance_boolean(value: dict[str, object], key: str) -> bool:
    item = value.get(key)
    if not isinstance(item, bool):
        raise ValueError(f"stored document provenance field {key} must be a boolean")
    return item


def _provenance_timestamp(value: dict[str, object], key: str) -> datetime:
    try:
        return datetime.fromisoformat(_provenance_string(value, key))
    except ValueError as error:
        raise ValueError(f"stored document provenance field {key} must be an ISO timestamp") from error


def _chunk_from_row(row: Mapping[str, Any]) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=row["chunk_id"],
        document_id=row["document_id"],
        ordinal=row["ordinal"],
        content=row["content"],
        processing_config_version=row["processing_config_version"],
        provenance=provenance_from_dict(row.get("provenance")),
        context_id=row.get("context_id", ""),
        generated_context=row.get("generated_context", ""),
    )


def _run_from_row(row: Mapping[str, Any]) -> ExperimentRun:
    return ExperimentRun(
        run_id=row["run_id"],
        run_type=row["run_type"],
        status=row["status"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        configuration=row["configuration"],
    )


def _provenance_from_row(row: Mapping[str, Any]) -> ExperimentProvenance:
    return ExperimentProvenance(
        run_id=row["run_id"],
        input_source=row["input_source"],
        input_version=row["input_version"],
        processing_config=row["processing_config"],
        model_provider=row["model_provider"],
        model_name=row["model_name"],
        prompt=row["prompt"],
        raw_response=row["raw_response"],
        parsed_output=row["parsed_output"],
        thesis_parameters=row["thesis_parameters"],
        created_at=row["created_at"],
    )


def _score_from_row(row: Mapping[str, Any]) -> ChunkScoreRecord:
    return ChunkScoreRecord(
        chunk_id=row["chunk_id"],
        run_id=row["run_id"],
        sentiment=SentimentScore(score=float(row["sentiment_score"]), confidence=float(row["confidence"])),
        importance_score=float(row["importance_score"]),
        excluded=row["excluded"],
        prompt=row["prompt"],
        raw_response=row["raw_response"],
        parsed_output=row["parsed_output"],
        token_usage=row["token_usage"],
    )


def _snapshot_from_row(row: Mapping[str, Any], evidence_rows: list[Mapping[str, Any]]) -> CompanySentimentSnapshot:
    return CompanySentimentSnapshot(
        company=row["company"],
        as_of=row["as_of"],
        window_days=SnapshotWindow(row["window_days"]),
        sentiment=SentimentScore(score=float(row["sentiment_score"]), confidence=float(row["confidence"])),
        evidence=tuple(
            PredictionEvidence(
                chunk_id=evidence["chunk_id"],
                published_at=evidence["published_at"],
                sentiment=SentimentScore(
                    score=float(evidence["sentiment_score"]),
                    confidence=float(evidence["sentiment_confidence"]),
                ),
                importance_score=float(evidence["importance_score"]),
                excerpt=evidence["excerpt"],
                context_id=evidence.get("context_id", ""),
                generated_context=evidence.get("generated_context", ""),
            )
            for evidence in evidence_rows
        ),
        run_id=row["run_id"],
        rule_version=row["rule_version"],
    )


def _prediction_from_row(row: Mapping[str, Any], evidence_rows: list[Mapping[str, Any]]) -> Prediction:
    return Prediction(
        company=row["company"],
        as_of=row["as_of"],
        lookback_days=SnapshotWindow(row["lookback_days"]),
        forecast_horizon_days=row["forecast_horizon_days"],
        base_sentiment=SentimentScore(score=float(row["base_score"]), confidence=float(row["base_confidence"])),
        personalized_sentiment=PersonalizedSentiment(
            score=float(row["personalized_score"]),
            confidence=float(row["personalized_confidence"]),
            label=SentimentLabel(row["personalized_label"]),
        ),
        confidence=float(row["confidence"]),
        evidence=tuple(
            PredictionEvidence(
                chunk_id=evidence["chunk_id"],
                published_at=evidence["published_at"],
                sentiment=SentimentScore(
                    score=float(evidence["sentiment_score"]),
                    confidence=float(evidence["sentiment_confidence"]),
                ),
                importance_score=float(evidence["importance_score"]),
                excerpt=evidence["excerpt"],
                context_id=evidence.get("context_id", ""),
                generated_context=evidence.get("generated_context", ""),
            )
            for evidence in evidence_rows
        ),
        run_id=row["run_id"],
        reasoning=row["reasoning"],
        user_id=None if row["user_id"] is None else str(row["user_id"]),
        prediction_id=row["prediction_id"],
        rule_version=row["rule_version"],
        run_metadata=row["run_metadata"],
        thesis_parameters=row["thesis_parameters"],
    )


def _observation_json(observation: EvaluationObservation) -> dict[str, object]:
    return {
        "company": observation.company,
        "prediction_as_of": observation.prediction_as_of.isoformat(),
        "entry_date": observation.entry_date.isoformat(),
        "exit_date": observation.exit_date.isoformat(),
        "forecast_horizon_days": observation.forecast_horizon_days,
        "variant": observation.variant.value,
        "benchmark_mode": observation.benchmark_mode,
        "benchmark_symbol": observation.benchmark_symbol,
        "used_spy_fallback": observation.used_spy_fallback,
        "predicted_score": observation.predicted_score,
        "subject_return": observation.subject_return,
        "benchmark_return": observation.benchmark_return,
        "excess_return": observation.excess_return,
    }


def _exclusion_json(exclusion: EvaluationExclusion) -> dict[str, object]:
    return {
        "company": exclusion.company,
        "prediction_as_of": exclusion.prediction_as_of.isoformat(),
        "forecast_horizon_days": exclusion.forecast_horizon_days,
        "reason": exclusion.reason,
    }


def _metric_json(metric: EvaluationMetric) -> dict[str, object]:
    return {
        "variant": metric.variant.value,
        "benchmark_mode": metric.benchmark_mode,
        "forecast_horizon_days": metric.forecast_horizon_days,
        "observation_count": metric.observation_count,
        "directional_sample_size": metric.directional_sample_size,
        "directional_hit_rate": metric.directional_hit_rate,
        "spearman_correlation": metric.spearman_correlation,
    }


def _evaluation_report_from_row(row: Mapping[str, Any]) -> EvaluationReport:
    return EvaluationReport(
        report_id=row["report_id"],
        created_at=row["created_at"],
        corpus_manifest_version=row["corpus_manifest_version"],
        market_snapshot_version=row["market_snapshot_version"],
        observations=tuple(
            EvaluationObservation(
                company=item["company"],
                prediction_as_of=date.fromisoformat(item["prediction_as_of"]),
                entry_date=date.fromisoformat(item["entry_date"]),
                exit_date=date.fromisoformat(item["exit_date"]),
                forecast_horizon_days=item["forecast_horizon_days"],
                variant=EvaluationVariant(item["variant"]),
                benchmark_mode=item["benchmark_mode"],
                benchmark_symbol=item["benchmark_symbol"],
                used_spy_fallback=item["used_spy_fallback"],
                predicted_score=float(item["predicted_score"]),
                subject_return=float(item["subject_return"]),
                benchmark_return=float(item["benchmark_return"]),
                excess_return=float(item["excess_return"]),
            )
            for item in row["observations"]
        ),
        exclusions=tuple(
            EvaluationExclusion(
                company=item["company"],
                prediction_as_of=date.fromisoformat(item["prediction_as_of"]),
                forecast_horizon_days=item["forecast_horizon_days"],
                reason=item["reason"],
            )
            for item in row["exclusions"]
        ),
        metrics=tuple(
            EvaluationMetric(
                variant=EvaluationVariant(item["variant"]),
                benchmark_mode=item["benchmark_mode"],
                forecast_horizon_days=item["forecast_horizon_days"],
                observation_count=item["observation_count"],
                directional_sample_size=item["directional_sample_size"],
                directional_hit_rate=(
                    None if item["directional_hit_rate"] is None else float(item["directional_hit_rate"])
                ),
                spearman_correlation=(
                    None if item["spearman_correlation"] is None else float(item["spearman_correlation"])
                ),
            )
            for item in row["metrics"]
        ),
    )


def _jsonb(value: Mapping[str, object]) -> Jsonb:
    return Jsonb(_jsonable(value))


def _jsonable(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value
