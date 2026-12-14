"""Composition root that wires ports to concrete adapters."""

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sentiment_system.adapters.outbound.persistence.in_memory import (
    InMemoryChunkDerivationRepository,
    InMemoryChunkRepository,
    InMemoryChunkScoreRepository,
    InMemoryContextRepository,
    InMemoryDocumentRepository,
    InMemoryEvaluationReportRepository,
    InMemoryExperimentRunRepository,
    InMemoryInvestmentThesisRepository,
    InMemoryPredictionRepository,
    InMemoryProvenanceRepository,
    InMemorySnapshotRepository,
    InMemoryUserAccountRepository,
)
from sentiment_system.adapters.outbound.persistence.postgres import (
    PostgresChunkDerivationRepository,
    PostgresChunkRepository,
    PostgresChunkScoreRepository,
    PostgresContextRepository,
    PostgresDatabase,
    PostgresDocumentRepository,
    PostgresEvaluationReportRepository,
    PostgresExperimentRunRepository,
    PostgresInvestmentThesisRepository,
    PostgresPredictionRepository,
    PostgresProvenanceRepository,
    PostgresSnapshotRepository,
    PostgresUserAccountRepository,
)
from sentiment_system.adapters.outbound.reranking import LocalEvidenceReranker
from sentiment_system.adapters.outbound.sources.cached import CachedCorpusDocumentSource
from sentiment_system.adapters.outbound.sources.fixtures import FixtureDocumentSource
from sentiment_system.adapters.outbound.vector.in_memory import InMemoryVectorStore
from sentiment_system.adapters.outbound.vector.qdrant import QdrantVectorStore
from sentiment_system.application.ports.document_sources import DocumentSource
from sentiment_system.application.ports.embeddings import EmbeddingProvider
from sentiment_system.application.ports.repositories import (
    ChunkDerivationRepository,
    ChunkRepository,
    ChunkScoreRepository,
    ContextRepository,
    DocumentRepository,
    EvaluationReportRepository,
    ExperimentProvenanceRepository,
    ExperimentRunRepository,
    InvestmentThesisRepository,
    PredictionRepository,
    SnapshotRepository,
    UserAccountRepository,
)
from sentiment_system.application.ports.vector_store import VectorStore
from sentiment_system.application.use_cases.aggregate_snapshots import AggregateSnapshots
from sentiment_system.application.use_cases.create_account import CreateAccount
from sentiment_system.application.use_cases.evaluate_predictions import GetEvaluationReport
from sentiment_system.application.use_cases.generate_prediction import GeneratePrediction, ListPredictionHistory
from sentiment_system.application.use_cases.index_chunks import IndexChunks
from sentiment_system.application.use_cases.ingest_company_documents import IngestCompanyDocuments
from sentiment_system.application.use_cases.ingest_documents import IngestDocuments
from sentiment_system.application.use_cases.ingest_fixture_communication import IngestFixtureCommunication
from sentiment_system.application.use_cases.manage_investment_theses import ManageInvestmentTheses
from sentiment_system.application.use_cases.rank_prediction_evidence import RankPredictionEvidence
from sentiment_system.application.use_cases.run_batch import RunBatch
from sentiment_system.application.use_cases.score_chunks import ScoreChunks
from sentiment_system.application.use_cases.synchronize_chunk_exclusions import SynchronizeChunkExclusions
from sentiment_system.bootstrap.chunking import build_chunker
from sentiment_system.bootstrap.config import (
    EmbeddingConfig,
    LLMConfig,
    RuntimeConfig,
    RuntimeConfigurationError,
    build_embedding_provider,
    build_llm_scorer,
)
from sentiment_system.bootstrap.context import budget_factory, build_contextualizer
from sentiment_system.bootstrap.evidence_ranking import EvidenceRankingConfig
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


@dataclass(frozen=True, slots=True)
class ApplicationContainer:
    """Runtime services supplied to inbound adapters by the composition root."""

    account_repository: UserAccountRepository | None = None
    create_account: CreateAccount | None = None
    investment_thesis_repository: InvestmentThesisRepository | None = None
    manage_investment_theses: ManageInvestmentTheses | None = None
    embedding_provider: EmbeddingProvider | None = None
    vector_store: VectorStore | None = None
    index_chunks: IndexChunks | None = None
    research_database: PostgresDatabase | None = None
    document_repository: DocumentRepository | None = None
    chunk_repository: ChunkRepository | None = None
    chunk_score_repository: ChunkScoreRepository | None = None
    snapshot_repository: SnapshotRepository | None = None
    experiment_run_repository: ExperimentRunRepository | None = None
    provenance_repository: ExperimentProvenanceRepository | None = None
    prediction_repository: PredictionRepository | None = None
    evaluation_report_repository: EvaluationReportRepository | None = None
    get_evaluation_report: GetEvaluationReport | None = None
    generate_prediction: GeneratePrediction | None = None
    list_prediction_history: ListPredictionHistory | None = None
    ingest_fixture_communication: IngestFixtureCommunication | None = None
    run_batch: RunBatch | None = None
    ingest_company_documents: IngestCompanyDocuments | None = None
    chunk_derivation_repository: ChunkDerivationRepository | None = None
    context_repository: ContextRepository | None = None
    rank_prediction_evidence: RankPredictionEvidence | None = None


_POC_DOCUMENTS = (
    {
        "document_id": "poc-document-aapl-2025-01-15",
        "source_id": "poc-source-aapl-2025-01-15",
        "company": "AAPL",
        "source": "poc_fixture",
        "published_at": date(2025, 1, 15),
        "document_type": "company_communication",
        "raw_content": "Revenue increased. Operating costs remained controlled.",
    },
)


def build_container() -> ApplicationContainer:
    """Build the runtime service container.

    Services are added here as their application use cases are implemented.
    """
    runtime = RuntimeConfig.from_env()
    account_repository: UserAccountRepository = InMemoryUserAccountRepository()
    investment_thesis_repository: InvestmentThesisRepository = InMemoryInvestmentThesisRepository()
    document_repository: DocumentRepository = InMemoryDocumentRepository()
    chunk_repository: ChunkRepository = InMemoryChunkRepository()
    context_repository: ContextRepository = InMemoryContextRepository()
    chunk_derivation_repository: ChunkDerivationRepository = InMemoryChunkDerivationRepository()
    experiment_run_repository: ExperimentRunRepository = InMemoryExperimentRunRepository()
    chunk_score_repository: ChunkScoreRepository = InMemoryChunkScoreRepository(runs=experiment_run_repository)
    snapshot_repository: SnapshotRepository = InMemorySnapshotRepository()
    provenance_repository: ExperimentProvenanceRepository = InMemoryProvenanceRepository()
    prediction_repository: PredictionRepository = InMemoryPredictionRepository()
    evaluation_report_repository: EvaluationReportRepository = InMemoryEvaluationReportRepository()
    embedding_config = EmbeddingConfig.from_env()
    embedding_provider = build_embedding_provider(embedding_config)
    embedding_configuration: dict[str, object] = {
        "backend": embedding_config.backend,
        "model": "deterministic-sha256-v1" if embedding_config.backend == "mock" else embedding_config.model_name,
        "encoding_version": "embedding-v1",
    }
    data_root = runtime.data_root
    document_source: DocumentSource
    document_source = (
        CachedCorpusDocumentSource(Path(data_root)) if data_root else FixtureDocumentSource(_POC_DOCUMENTS)
    )
    if runtime.research_mode:
        has_documents = (
            document_source.has_documents
            if isinstance(document_source, CachedCorpusDocumentSource)
            else bool(document_source.fetch_documents())
        )
        if not has_documents:
            raise RuntimeConfigurationError("SENTIMENT_DATA_ROOT contains no supported cached source documents")
    llm_config = LLMConfig.from_env()
    llm_scorer = build_llm_scorer(
        llm_config,
        budget=(budget_factory(llm_config) if llm_config.backend != "deterministic" else None),
    )
    scoring_model = "deterministic-sha256-v1" if llm_config.backend == "deterministic" else llm_config.model_name
    database_url = runtime.database_url
    qdrant_url = runtime.qdrant_url
    research_database = None
    if database_url:
        research_database = PostgresDatabase(database_url)
        research_database.migrate()
        account_repository = PostgresUserAccountRepository(research_database)
        investment_thesis_repository = PostgresInvestmentThesisRepository(research_database)
        document_repository = PostgresDocumentRepository(research_database)
        chunk_repository = PostgresChunkRepository(research_database)
        context_repository = PostgresContextRepository(research_database)
        chunk_derivation_repository = PostgresChunkDerivationRepository(research_database)
        chunk_score_repository = PostgresChunkScoreRepository(research_database)
        snapshot_repository = PostgresSnapshotRepository(research_database)
        experiment_run_repository = PostgresExperimentRunRepository(research_database)
        provenance_repository = PostgresProvenanceRepository(research_database)
        prediction_repository = PostgresPredictionRepository(research_database)
        evaluation_report_repository = PostgresEvaluationReportRepository(research_database)
    chunker = build_chunker(embedding_config, llm_config, embedding_provider, chunk_derivation_repository)
    contextualizer = build_contextualizer(embedding_config, llm_config, llm_scorer, context_repository)
    if contextualizer:
        embedding_configuration["rag_variant"] = "contextual"
    if chunker:
        embedding_configuration.update(
            encoding_version="source-structure-verbatim-v1",
        )
    vector_store: VectorStore = InMemoryVectorStore()
    index_chunks = IndexChunks(
        document_repository,
        embedding_provider,
        vector_store,
        scores=chunk_score_repository,
        runs=experiment_run_repository,
        embedding_configuration=embedding_configuration,
        processing_configuration=(lambda: chunker.configuration) if chunker else None,
    )
    if qdrant_url:
        vector_store = QdrantVectorStore(
            url=qdrant_url,
            collection_name=os.getenv("QDRANT_COLLECTION") or "sentiment_chunks",
        )
        index_chunks = IndexChunks(
            document_repository,
            embedding_provider,
            vector_store,
            scores=chunk_score_repository,
            runs=experiment_run_repository,
            embedding_configuration=embedding_configuration,
            processing_configuration=(lambda: chunker.configuration) if chunker else None,
        )
    ingest_documents = IngestDocuments(
        document_source,
        document_repository,
        chunk_repository,
        processing_config_version="processing-v2",
        token_counter=lambda value: len(value.split()),
        chunker=chunker,
        contextualizer=contextualizer,
    )
    frozen_ingestion = None
    frozen_manifest: dict[str, object] = {}
    if isinstance(document_source, CachedCorpusDocumentSource) and document_source.manifest_sha256:
        frozen_source = document_source.frozen_view()
        frozen_ingestion = IngestDocuments(
            frozen_source,
            document_repository,
            chunk_repository,
            processing_config_version="processing-v2",
            token_counter=lambda value: len(value.split()),
            chunker=chunker,
            contextualizer=contextualizer,
        )
        frozen_manifest = {
            "source_manifest_version": FINAL_CORPUS_VERSION,
            "source_manifest_sha256": frozen_source.manifest_sha256,
        }
    score_chunks = ScoreChunks(
        llm_scorer,
        chunk_score_repository,
        provenance_repository,
        experiment_run_repository,
        provider=llm_config.backend,
        model_name=scoring_model,
        input_version="selected-processing-variant" if chunker else "processing-v2",
    )
    aggregate_snapshots = AggregateSnapshots(
        document_repository,
        chunk_repository,
        chunk_score_repository,
        snapshot_repository,
    )
    ranking = EvidenceRankingConfig.from_env()
    rank_prediction_evidence = (
        RankPredictionEvidence(
            document_repository,
            chunk_repository,
            chunk_score_repository,
            embedding_provider,
            vector_store,
            LocalEvidenceReranker(ranking.model_path),
            embedding_configuration=embedding_configuration,
            fingerprint=index_chunks.chunk_fingerprint,
            candidate_limit=ranking.candidate_limit,
            display_limit=ranking.display_limit,
        )
        if ranking.enabled
        else None
    )
    return ApplicationContainer(
        account_repository=account_repository,
        create_account=CreateAccount(account_repository),
        investment_thesis_repository=investment_thesis_repository,
        manage_investment_theses=ManageInvestmentTheses(account_repository, investment_thesis_repository),
        embedding_provider=embedding_provider,
        vector_store=vector_store,
        index_chunks=index_chunks,
        research_database=research_database,
        document_repository=document_repository,
        chunk_repository=chunk_repository,
        context_repository=context_repository,
        rank_prediction_evidence=rank_prediction_evidence,
        chunk_derivation_repository=chunk_derivation_repository,
        chunk_score_repository=chunk_score_repository,
        snapshot_repository=snapshot_repository,
        experiment_run_repository=experiment_run_repository,
        provenance_repository=provenance_repository,
        prediction_repository=prediction_repository,
        evaluation_report_repository=evaluation_report_repository,
        get_evaluation_report=GetEvaluationReport(evaluation_report_repository),
        generate_prediction=GeneratePrediction(
            account_repository,
            investment_thesis_repository,
            snapshot_repository,
            prediction_repository,
            experiment_run_repository,
            evidence_ranker=rank_prediction_evidence,
        ),
        list_prediction_history=ListPredictionHistory(account_repository, prediction_repository),
        ingest_fixture_communication=IngestFixtureCommunication(document_repository, chunk_repository),
        ingest_company_documents=IngestCompanyDocuments(
            ingest_documents,
            index_chunks,
            experiment_run_repository,
            provenance=provenance_repository,
            embedding_configuration=embedding_configuration,
            frozen_ingestion=frozen_ingestion,
            frozen_manifest=frozen_manifest,
            input_source="cached_corpus" if data_root else "development_fixture",
        ),
        run_batch=RunBatch(
            ingest_documents,
            index_chunks,
            score_chunks,
            aggregate_snapshots,
            experiment_run_repository,
            provenance=provenance_repository,
            exclusion_sync=SynchronizeChunkExclusions(chunk_score_repository, vector_store),
            frozen_ingestion=frozen_ingestion,
            frozen_manifest=frozen_manifest,
            embedding_configuration=embedding_configuration,
            input_source="cached_corpus" if data_root else "development_fixture",
            scoring_prompt=getattr(llm_scorer, "prompt", None),
            scoring_provider=llm_config.backend,
            scoring_model=scoring_model,
        ),
    )
