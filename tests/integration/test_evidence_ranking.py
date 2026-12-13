"""Composed API ranking is additive, replayable, and independent of scoring providers."""

import os
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sentiment_system.adapters.outbound.reranking import LocalEvidenceReranker
from sentiment_system.adapters.outbound.sources.fixtures import FixtureDocumentSource
from sentiment_system.application.ports.evidence_reranker import RerankerResult
from sentiment_system.application.ports.llm import ChunkScoringResult
from sentiment_system.bootstrap.container import build_container
from sentiment_system.bootstrap.main import create_app
from sentiment_system.domain.sentiment import SentimentScore

pytest_plugins = ("tests.integration.test_company_ingestion", "tests.contract.ports.test_reviewed_chunking")


class FinancialReranker:
    configuration = {"model": "controlled-test", "revision": "1", "tokenizer": "test", "pair_limit": 512}

    def __init__(self):
        self.fail = False
        self.inputs = []

    def rerank(self, query, passages):
        self.inputs.append((query, passages))
        if self.fail:
            raise RuntimeError("provider failure text is not public provenance")
        return RerankerResult(tuple(3.0 if "margins" in p else 1.0 for p in passages), tuple(40 for p in passages))


def prepare_services(monkeypatch, database=None, *, variant="standard"):
    monkeypatch.setenv("CHUNKING_VARIANT", "baseline")
    monkeypatch.setenv("RAG_VARIANT", variant)
    monkeypatch.setenv("EVIDENCE_RANKING", "enabled")
    if database:
        monkeypatch.setenv("DATABASE_URL", database._dsn)
    services = build_container()
    services.run_batch._ingestion._source = FixtureDocumentSource(
        tuple(
            {
                "document_id": f"ranking-doc-{i}",
                "source_id": f"ranking-source-{i}",
                "company": "AAPL",
                "source": "fixture",
                "published_at": date(2023, 1, 1),
                "document_type": "release",
                "raw_content": text,
            }
            for i, text in enumerate(("Revenue grew 10%.", "Higher spending may reduce margins.", "Revenue grew 10%."))
        )
    )
    services.run_batch._scoring._scorer.score_chunk = lambda *a, **k: ChunkScoringResult(
        SentimentScore(0.65, 0.8), 0.9, "{}", {"sentiment_score": 0.65, "importance_score": 0.9, "confidence": 0.8}
    )
    return services


def client_with_account(services):
    client = TestClient(create_app(container=services))
    account = client.post("/user/account", json={"email": "ranking@example.com", "username": "ranking"}).json()
    params = {"api_key": account["api_key"]}
    response = client.post(
        "/user/strategy",
        params=params,
        json={
            "companies": ["AAPL"],
            "risk_tolerance": "medium",
            "investment_horizon": "long_term",
            "investment_style": "passive",
            "description": "This free text must never construct the financial query.",
        },
    )
    assert response.status_code == 201, response.text
    return client, account, {**params, "as_of": "2023-01-02", "forecast_horizon_days": 20}


@pytest.mark.parametrize("variant", ("standard", "contextual"))
def test_ranked_predictions_and_fallbacks_preserve_same_run_values_and_immutable_history(
    container, repositories, monkeypatch, variant
):
    _, _, database = repositories
    services = prepare_services(monkeypatch, database, variant=variant)
    reranker = FinancialReranker()
    services.rank_prediction_evidence._reranker = reranker
    batch = services.run_batch.execute(company="AAPL", as_of=date(2023, 1, 2))
    client, account, params = client_with_account(services)
    before = services.snapshot_repository.list_for_company("AAPL")

    def forbidden(*args, **kwargs):
        raise AssertionError("predictions/history cannot score or generate context")

    monkeypatch.setattr(services.run_batch._scoring._scorer, "score_chunk", forbidden)
    response = client.get("/companies/AAPL/prediction", params=params)
    assert response.status_code == 200, response.text
    ranked = response.json()
    audit = ranked["run_metadata"]["evidence_ranking"]
    assert audit["fallback_reason"] is None
    assert len(audit["original_ids"]) == 3 and len(ranked["evidence"]) == 2
    assert "margins" in ranked["evidence"][0]["excerpt"]
    assert "free text" not in reranker.inputs[0][0]
    assert ranked["run_id"] == batch.run_id
    assert services.snapshot_repository.list_for_company("AAPL") == before
    assert bool(ranked["evidence"][0]["context_id"]) == (variant == "contextual")
    assert client.get("/companies/AAPL/prediction", params=params).json() == ranked

    reranker.fail = True
    failed = client.get("/companies/AAPL/prediction", params=params).json()
    assert failed["run_metadata"]["evidence_ranking"]["fallback_reason"] == "reranker_failure"
    assert len(failed["evidence"]) == 3
    assert failed["prediction_id"] != ranked["prediction_id"]
    assert "provider failure text" not in str(failed)
    for key in ("base_sentiment", "personalized_sentiment", "confidence", "reasoning", "run_id", "thesis_parameters"):
        assert ranked[key] == failed[key]

    # A new service container cannot alter saved history by searching/reranking again.
    restored = build_container() if database else services
    monkeypatch.setattr(restored.embedding_provider, "embed", forbidden)
    history = TestClient(create_app(container=restored)).get(
        f"/user/history/{account['user_id']}", params={"api_key": account["api_key"]}
    )
    assert history.status_code == 200, history.text
    stored = {p["prediction_id"]: p for p in history.json()["predictions"]}
    expected = {
        ranked["prediction_id"]: ranked,
        failed["prediction_id"]: failed,
    }
    assert stored.keys() == expected.keys()
    for identifier, item in stored.items():
        # Existing SQL numeric columns may normalize the final binary-float ULP.
        # Ranking artifacts, quotations and their order must round-trip exactly.
        for field in ("base_sentiment", "personalized_sentiment"):
            for value in ("score", "confidence"):
                assert item[field][value] == pytest.approx(expected[identifier][field][value], abs=1e-15)
                item[field][value] = expected[identifier][field][value]
        assert item["confidence"] == pytest.approx(expected[identifier]["confidence"], abs=1e-15)
        item["confidence"] = expected[identifier]["confidence"]
        assert item == expected[identifier]


def test_real_local_cosine_search_and_reranker_work_together_without_an_llm_call(container, monkeypatch):
    directory = os.getenv("RERANKER_TEST_MODEL_PATH")
    if not directory or os.getenv("RUN_LOCAL_RETRIEVAL_SMOKE") != "1":
        pytest.skip("explicit local retrieval smoke and pinned model path are required")
    from sentiment_system.adapters.outbound.embeddings.ollama import OllamaEmbeddingProvider

    services = prepare_services(monkeypatch)
    embeddings = OllamaEmbeddingProvider(
        model_name="nomic-embed-text", base_url="http://localhost:11434/v1", api_key="ollama"
    )
    services.index_chunks._embeddings = embeddings
    services.rank_prediction_evidence._embeddings = embeddings
    # The synthetic engineering fixture must declare the actual encoding on both sides.
    config = {"backend": "ollama", "model": "nomic-embed-text", "encoding_version": "embedding-v1"}
    services.index_chunks._embedding_configuration = config
    services.run_batch._embedding_configuration = config
    services.rank_prediction_evidence._embedding_configuration = config
    services.rank_prediction_evidence._reranker = LocalEvidenceReranker(Path(directory))
    services.run_batch.execute(company="AAPL", as_of=date(2023, 1, 2))
    client, _, params = client_with_account(services)
    response = client.get("/companies/AAPL/prediction", params=params)
    assert response.status_code == 200, response.text
    audit = response.json()["run_metadata"]["evidence_ranking"]
    assert audit["fallback_reason"] is None
    assert len(audit["candidates"]) == 3
    assert len(audit["selected_ids"]) == 2
    assert embeddings.dimension == 768
    print({"dimension": embeddings.dimension, "candidates": audit["candidates"], "selected_ids": audit["selected_ids"]})
