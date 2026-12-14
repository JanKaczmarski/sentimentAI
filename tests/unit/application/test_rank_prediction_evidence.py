"""Display ranking cannot change same-run financial calculations or trust vector payloads."""

from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from sentiment_system.adapters.outbound.embeddings.mock import DeterministicEmbeddings
from sentiment_system.adapters.outbound.persistence.in_memory import (
    InMemoryChunkRepository,
    InMemoryChunkScoreRepository,
    InMemoryDocumentRepository,
    InMemoryExperimentRunRepository,
)
from sentiment_system.adapters.outbound.vector.in_memory import InMemoryVectorStore
from sentiment_system.application.ports.evidence_reranker import RerankerResult
from sentiment_system.application.ports.vector_store import VectorMatch
from sentiment_system.application.use_cases.index_chunks import IndexChunks
from sentiment_system.application.use_cases.rank_prediction_evidence import RankPredictionEvidence
from sentiment_system.domain.documents import DocumentChunk, SourceDocument
from sentiment_system.domain.predictions import ExperimentRun, Prediction, PredictionEvidence
from sentiment_system.domain.scoring import ChunkScoreRecord
from sentiment_system.domain.sentiment import SentimentScore


class Reranker:
    configuration = {"model": "test-local", "revision": "pinned", "tokenizer": "test-tokenizer", "pair_limit": 512}

    def __init__(self):
        self.calls = []

    def rerank(self, objective, passages):
        self.calls.append((objective, passages))
        return RerankerResult(tuple(9.0 if "margin" in p else 2.0 for p in passages), tuple(20 for p in passages))


@pytest.fixture
def case():
    passages = ("Revenue grew 10%.", "Higher spending may reduce margins.", "Revenue grew 10%.")
    document = SourceDocument(
        "doc", "source", "META", "fixture", date(2023, 1, 1), "release", "\n".join(passages), "\n".join(passages)
    )
    documents = InMemoryDocumentRepository((document,))
    chunks = InMemoryChunkRepository()
    values = tuple(chunks.save(DocumentChunk(str(i), "doc", i, p, "base")) for i, p in enumerate(passages))
    embedding_config = {"backend": "mock", "model": "deterministic-sha256-v1", "encoding_version": "embedding-v1"}
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    run = ExperimentRun(
        "run",
        "batch",
        "completed",
        now,
        now,
        {
            "company": "META",
            "as_of": "2023-01-02",
            "embedding": embedding_config,
            "source_scope": "frozen",
            "source_manifest_sha256": "a" * 64,
            "processing_config_version": "base",
            "source_lineage": [{"document_id": "doc", "source_id": "source", "chunk_ids": ["0", "1", "2"]}],
        },
    )
    runs = InMemoryExperimentRunRepository((run,))
    scores = InMemoryChunkScoreRepository(runs=runs)
    evidence = []
    for i, chunk in enumerate(values):
        score = ChunkScoreRecord(
            chunk.chunk_id, run.run_id, SentimentScore(0.7, 0.8), 0.9 - i * 0.1, False, "score", "{}", {}, {}
        )
        scores.save(score)
        evidence.append(
            PredictionEvidence(
                chunk.chunk_id, document.published_at, score.sentiment, score.importance_score, chunk.content
            )
        )
    prediction = Prediction(
        "META",
        date(2023, 1, 2),
        365,
        20,
        SentimentScore(0.7, 0.8),
        SentimentScore(0.65, 0.8),
        0.8,
        tuple(evidence),
        run.run_id,
        thesis_parameters={"investment_horizon": "long_term"},
    )
    vectors, embeddings, reranker = InMemoryVectorStore(), DeterministicEmbeddings(), Reranker()
    index = IndexChunks(documents, embeddings, vectors, embedding_configuration=embedding_config)
    index.execute(values)
    ranker = RankPredictionEvidence(
        documents,
        chunks,
        scores,
        embeddings,
        vectors,
        reranker,
        embedding_configuration=embedding_config,
        fingerprint=index.chunk_fingerprint,
    )
    return ranker, prediction, run, vectors, reranker, values, index, scores


def test_ranking_selects_original_quotes_deduplicates_and_preserves_every_calculated_value(case):
    ranker, original, run, _, reranker, _, _, _ = case
    result = ranker.execute(original, run=run)
    assert result.evidence[0].chunk_id == "1"
    assert len(result.evidence) == 2
    assert (
        replace(
            result, evidence=original.evidence, run_metadata=original.run_metadata, prediction_id=original.prediction_id
        )
        == original
    )
    assert result.prediction_id != original.prediction_id
    audit = result.run_metadata["evidence_ranking"]
    assert audit["fallback_reason"] is None
    assert audit["original_ids"] == ("0", "1", "2")
    assert audit["selected_ids"] == tuple(e.chunk_id for e in result.evidence)
    assert len(audit["suppressed"]) == 1
    assert audit["suppressed"][0]["reason"] == "identical_quotation_same_date"
    assert "META" in reranker.calls[0][0]
    assert set(reranker.calls[0][1]) == {e.excerpt for e in original.evidence}
    assert ranker.execute(original, run=run) == result


@pytest.mark.parametrize("stage", ("embedding", "vector", "reranker"))
def test_provider_failures_preserve_order_and_record_safe_distinct_history(case, monkeypatch, stage):
    ranker, original, run, vectors, reranker, _, _, _ = case
    target, method = {
        "embedding": (ranker._embeddings, "embed"),
        "vector": (vectors, "search"),
        "reranker": (reranker, "rerank"),
    }[stage]

    def fail(*args, **kwargs):
        raise RuntimeError("credentials must never enter saved failure text")

    monkeypatch.setattr(target, method, fail)
    result = ranker.execute(original, run=run)
    assert result.evidence == original.evidence
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] == f"{stage}_failure"
    assert "credentials" not in str(result.run_metadata)
    assert result.prediction_id != original.prediction_id


@pytest.mark.parametrize("bad", ("company", "future", "run", "variant", "content", "context", "score"))
def test_untrusted_vector_results_never_become_displayed_evidence(case, monkeypatch, bad):
    ranker, original, run, vectors, reranker, values, _, _ = case
    chunk, company, published, score = values[0], "META", date(2023, 1, 1), 0.99
    if bad == "company":
        company = "CRM"
    elif bad == "future":
        published = original.as_of
    elif bad == "run":
        chunk = replace(chunk, chunk_id="not-in-selected-run")
    elif bad == "variant":
        chunk = replace(chunk, processing_config_version="another")
    elif bad == "content":
        chunk = replace(chunk, content="Invented revenue.")
    elif bad == "context":
        chunk = replace(chunk, context_id="wrong-context", generated_context="Invented background.")
    else:
        score = float("nan")
    monkeypatch.setattr(vectors, "search", lambda query: (VectorMatch(chunk, company, published, score, False),))
    result = ranker.execute(original, run=run)
    assert result.evidence == original.evidence
    assert not reranker.calls
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] == "no_compatible_candidates"


def test_search_is_restricted_before_top_k_and_does_not_use_mutable_exclusions(case, monkeypatch):
    ranker, original, run, vectors, _, _, _, _ = case
    vectors.set_excluded({"0": True, "1": True, "2": True})
    original_search, queries = vectors.search, []
    monkeypatch.setattr(vectors, "search", lambda q: (queries.append(q), original_search(q))[1])
    result = ranker.execute(original, run=run)
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] is None
    query = queries[0]
    assert query.chunk_ids == ("0", "1", "2")
    assert query.published_before == original.as_of
    assert query.published_from == date(2022, 1, 2)
    assert query.processing_config_version == "base"
    assert query.include_excluded is True


def test_incompatible_encoding_or_legacy_scope_falls_back_without_model_calls(case, monkeypatch):
    ranker, original, run, vectors, reranker, _, _, _ = case
    for key in ("embedding", "source_lineage", "processing_config_version", "source_scope"):
        config = {k: v for k, v in run.configuration.items() if k != key}
        result = ranker.execute(original, run=replace(run, configuration=config))
        assert result.evidence == original.evidence
        assert result.run_metadata["evidence_ranking"]["fallback_reason"] == "unverifiable_run"
    monkeypatch.setattr(vectors, "get_indexed", lambda ids: {})
    assert (
        ranker.execute(original, run=run).run_metadata["evidence_ranking"]["fallback_reason"]
        == "no_compatible_candidates"
    )
    assert not reranker.calls


def test_model_config_limits_and_failed_results_have_different_presentation_identities(case):
    ranker, original, run, _, reranker, _, _, _ = case
    first = ranker.execute(original, run=run)
    reranker.configuration = {**reranker.configuration, "revision": "new"}
    second = ranker.execute(original, run=run)
    ranker._display_limit = 1
    third = ranker.execute(original, run=run)
    assert len({p.prediction_id for p in (original, first, second, third)}) == 4
    assert len(third.evidence) == 1


@pytest.mark.parametrize("scores", ((1.0,), (float("inf"), 1.0, 2.0)))
def test_malformed_reranker_results_fall_back(case, monkeypatch, scores):
    ranker, original, run, _, reranker, _, _, _ = case
    monkeypatch.setattr(reranker, "rerank", lambda q, p: RerankerResult(scores, tuple(20 for _ in scores)))
    result = ranker.execute(original, run=run)
    assert result.evidence == original.evidence
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] == "reranker_failure"


def test_overflow_is_recorded_without_truncating_passages(case, monkeypatch):
    ranker, original, run, _, reranker, _, _, _ = case
    monkeypatch.setattr(reranker, "rerank", lambda q, p: RerankerResult((1.0, 2.0, 3.0), (600, 20, 20)))
    result = ranker.execute(original, run=run)
    assert result.evidence == original.evidence
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] == "reranker_input_overflow"
    assert result.run_metadata["evidence_ranking"]["overflow_pair_tokens"] == (600, 20, 20)


def test_saved_ranking_artifact_and_presentation_identity_are_verified_on_reload(case):
    ranker, original, run, *_ = case
    ranked = ranker.execute(original, run=run)
    corrupt = {**ranked.run_metadata["evidence_ranking"], "objective": "changed"}
    with pytest.raises(ValueError, match="identity"):
        replace(ranked, run_metadata={**ranked.run_metadata, "evidence_ranking": corrupt})
    with pytest.raises(ValueError, match="identity"):
        replace(ranked, prediction_id=original.prediction_id)


def test_identical_quotations_with_different_source_headers_are_not_duplicates(case, monkeypatch):
    from sentiment_system.domain.chunking import ChunkProvenance, SourceReference

    ranker, original, run, vectors, _, values, _, _ = case
    distinct = replace(
        values[2],
        provenance=ChunkProvenance(
            0, len(values[2].content), "table_row", (SourceReference(0, 9, "heading", "Segment B"),)
        ),
    )
    canonical_get = ranker._chunks.get
    monkeypatch.setattr(
        ranker._chunks,
        "get",
        lambda identifier: distinct if identifier == distinct.chunk_id else canonical_get(identifier),
    )
    vectors.upsert(
        (
            replace(
                vectors._chunks[distinct.chunk_id],
                chunk=distinct,
                embedding=ranker._embeddings.embed(distinct.model_input),
            ),
        )
    )
    result = ranker.execute(original, run=run)
    assert len(result.evidence) == 3
    assert result.run_metadata["evidence_ranking"]["suppressed"] == ()


def test_partially_incompatible_results_fall_back_instead_of_silently_displaying_a_partial_ranking(case, monkeypatch):
    ranker, original, run, vectors, reranker, values, _, _ = case
    monkeypatch.setattr(
        vectors,
        "search",
        lambda q: (
            VectorMatch(values[0], "META", date(2023, 1, 1), 0.9, False),
            VectorMatch(
                replace(values[1], context_id="wrong", generated_context="Wrong."), "META", date(2023, 1, 1), 0.8, False
            ),
        ),
    )
    result = ranker.execute(original, run=run)
    assert result.evidence == original.evidence
    assert result.run_metadata["evidence_ranking"]["fallback_reason"] == "incompatible_points"
    assert len(result.run_metadata["evidence_ranking"]["candidates"]) == 1
    assert not reranker.calls
