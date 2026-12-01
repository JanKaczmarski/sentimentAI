"""Composed contextual ingestion/index/scoring keeps source and plain history intact."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from sentiment_system.application.use_cases.llm_requests import contextual_embedding_input
from sentiment_system.bootstrap.container import build_container
from sentiment_system.bootstrap.main import create_app

pytest_plugins = ("tests.integration.test_company_ingestion", "tests.contract.ports.test_reviewed_chunking")


def test_contextual_pipeline_uses_same_saved_description_and_exposes_separate_evidence(container, monkeypatch):
    monkeypatch.setenv("RAG_VARIANT", "contextual")
    services = build_container()
    embedding_inputs, scoring_inputs = [], []
    original_embed = services.embedding_provider.embed
    original_score = services.run_batch._scoring._scorer.score_chunk
    monkeypatch.setattr(
        services.embedding_provider, "embed", lambda text: (embedding_inputs.append(text), original_embed(text))[1]
    )
    monkeypatch.setattr(
        services.run_batch._scoring._scorer,
        "score_chunk",
        lambda chunk, **kwargs: (scoring_inputs.append((chunk, kwargs)), original_score(chunk, **kwargs))[1],
    )
    client = TestClient(create_app(container=services))
    first = client.post("/companies/AAPL/ingest", json={"as_of": "2025-01-02"})
    assert first.status_code == 200, first.text
    second = client.post("/companies/AAPL/ingest", json={"as_of": "2025-01-02"})
    assert second.json()["reused_chunk_count"] == 1
    result = client.post("/batch/run", json={"company": "AAPL", "as_of": "2025-01-02"})
    assert result.status_code == 200, result.text
    doc = services.document_repository.list_documents()[0]
    all_chunks = services.chunk_repository.list_for_document(doc.document_id)
    plain = next(c for c in all_chunks if not c.context_id)
    contextual = next(c for c in all_chunks if c.context_id)
    assert plain.content == contextual.content and plain.chunk_id != contextual.chunk_id
    assert scoring_inputs == [(contextual, {"context": contextual.generated_context})]
    assert contextual_embedding_input(contextual.model_input, contextual.generated_context) in embedding_inputs
    artifacts = services.context_repository.list_for_chunk(plain.chunk_id)
    assert len(artifacts) == 1 and artifacts[0].artifact_id == contextual.context_id
    snapshots = services.snapshot_repository.list_for_company("AAPL")
    assert all(e.chunk_id == contextual.chunk_id for s in snapshots for e in s.evidence)
    account = client.post("/user/account", json={"email": "context@example.com", "username": "context"}).json()
    params = {"api_key": account["api_key"]}
    thesis = client.post(
        "/user/strategy",
        params=params,
        json={
            "companies": ["AAPL"],
            "risk_tolerance": "medium",
            "investment_horizon": "long_term",
            "investment_style": "passive",
        },
    )
    assert thesis.status_code == 201, thesis.text
    response = client.get(
        "/companies/AAPL/prediction", params={**params, "as_of": "2025-01-02", "forecast_horizon_days": 20}
    )
    assert response.status_code == 200, response.text
    evidence = response.json()["evidence"][0]
    assert evidence["excerpt"] == plain.content
    assert evidence["generated_context"] == contextual.generated_context
    assert evidence["context_id"] == contextual.context_id
    # Plain re-indexing retains both points instead of overwriting contextual vectors.
    services.index_chunks.execute((plain,))
    assert set(services.vector_store.get_indexed((plain.chunk_id, contextual.chunk_id))) == {
        plain.chunk_id,
        contextual.chunk_id,
    }


def test_context_generation_failure_leaves_explicit_failed_run_and_auditable_attempt(container, monkeypatch):
    monkeypatch.setenv("RAG_VARIANT", "contextual")
    services = build_container()
    contextualizer = services.run_batch._ingestion._contextualizer.resolved
    monkeypatch.setattr(contextualizer._generator, "generate", lambda *a, **k: ("bad json", {}))
    client = TestClient(create_app(container=services))
    response = client.post("/batch/run", json={"company": "AAPL", "as_of": "2025-01-02"})
    assert response.status_code == 500
    run = services.experiment_run_repository.list_runs()[0]
    assert run.status == "failed" and run.configuration["failed_stage"] == "ingestion"
    assert services.context_repository.get(run.configuration["context_failure"]["artifact_id"]).status == "failed"
    document = services.document_repository.list_documents()[0]
    plain = services.chunk_repository.list_for_document(document.document_id)[0]
    assert services.context_repository.list_for_chunk(plain.chunk_id)[0].raw_response == "bad json"
    assert services.snapshot_repository.list_for_company("AAPL") == ()


def test_durable_contextual_pipeline_reuses_generation_after_repository_reconstruction(
    container, repositories, monkeypatch
):
    _, _, database = repositories
    if database is None:
        pytest.skip("durable composition is exercised with PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", database._dsn)
    monkeypatch.setenv("RAG_VARIANT", "contextual")
    first = build_container()
    first.run_batch.execute(company="AAPL", as_of=date(2025, 1, 2))
    document = first.document_repository.list_documents(company="AAPL")[0]
    chunks = first.chunk_repository.list_for_document(document.document_id)
    plain = next(c for c in chunks if not c.context_id)
    contextual = next(c for c in chunks if c.context_id)
    second = build_container()

    def forbidden(*args, **kwargs):
        raise AssertionError("cached generation must not call provider")

    monkeypatch.setattr(second.run_batch._ingestion._contextualizer.resolved._generator, "generate", forbidden)
    second.run_batch.execute(company="AAPL", as_of=date(2025, 1, 2))
    assert second.chunk_repository.list_for_document(document.document_id) == chunks
    assert len(second.context_repository.list_for_chunk(plain.chunk_id)) == 1
    assert all(
        e.generated_context == contextual.generated_context
        for snapshot in second.snapshot_repository.list_for_company("AAPL")
        for e in snapshot.evidence
    )
