"""Shared runtime selection, immutable variant replay and source-linked evidence."""

from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from sentiment_system.bootstrap.container import build_container
from sentiment_system.bootstrap.main import create_app

pytest_plugins = ("tests.integration.test_company_ingestion",)


@pytest.fixture(autouse=True)
def select_explicit_candidate(monkeypatch):
    monkeypatch.setenv("CHUNKING_VARIANT", "native")


def test_selected_candidate_is_shared_with_batch_and_baseline_remains_independent(container, monkeypatch):
    client = TestClient(create_app(container=container))
    first = client.post("/companies/AAPL/ingest", json={"as_of": "2025-01-02"})
    assert first.status_code == 200, first.text
    document = container.document_repository.list_documents()[0]
    chunks = container.chunk_repository.list_for_document(document.document_id)
    assert chunks[0].provenance is not None
    version = chunks[0].processing_config_version
    assert ":native:" in version
    ledger = container.chunk_derivation_repository.get(document.document_id, version)
    assert ledger.spans[-1].end == len(document.cleaned_content)
    batch = client.post("/batch/run", json={"company": "AAPL", "as_of": "2025-01-02"})
    assert batch.status_code == 200, batch.text
    run = container.experiment_run_repository.get(batch.json()["run_id"])
    assert run.configuration["processing_config_version"] == version
    assert run.configuration["chunking"]["variant"] == "native"
    assert container.chunk_repository.list_for_document(document.document_id) == chunks
    assert set(e.chunk_id for s in container.snapshot_repository.list_for_company("AAPL") for e in s.evidence) <= {
        c.chunk_id for c in chunks
    }
    monkeypatch.setenv("CHUNKING_VARIANT", "baseline")
    baseline = build_container()
    baseline.run_batch.execute(company="AAPL", as_of=date(2025, 1, 2))
    old_chunks = baseline.chunk_repository.list_for_document(document.document_id)
    assert all(c.processing_config_version == "processing-v2" and c.provenance is None for c in old_chunks)
    assert {c.chunk_id for c in old_chunks}.isdisjoint(c.chunk_id for c in chunks)


def test_model_metadata_failure_is_an_audited_ingestion_failure(container, monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "ollama")
    monkeypatch.setattr(
        "sentiment_system.bootstrap.chunking.ollama_tokenizer",
        lambda *a: (_ for _ in ()).throw(ValueError("bad tokenizer")),
    )
    services = build_container()
    response = TestClient(create_app(container=services)).post("/companies/AAPL/ingest", json={"as_of": "2025-01-02"})
    assert response.status_code == 500
    runs = services.experiment_run_repository.list_runs()
    assert len(runs) == 1 and runs[0].status == "failed"
    assert runs[0].configuration["error_type"] == "ValueError"
    assert "bad tokenizer" not in str(runs[0].configuration)


def test_native_is_default_under_author_approved_best_effort_acceptance(container, monkeypatch):
    monkeypatch.delenv("CHUNKING_VARIANT")
    services = build_container()
    result = services.run_batch.execute(company="AAPL", as_of=date(2025, 1, 2))
    run = services.experiment_run_repository.get(result.run_id)
    assert run.configuration["processing_config_version"].startswith("structure-native-v2:native:")
    assert run.configuration["chunking"]["variant"] == "native"
    source = services.document_repository.list_documents()[0]
    chunks = services.chunk_repository.list_for_document(source.document_id)
    assert all(chunk.provenance is not None for chunk in chunks)


def test_unsplittable_row_keeps_safe_source_diagnostics_in_failed_run(container, monkeypatch):
    from sentiment_system.application.use_cases.reviewed_chunking import ChunkingError

    def fail(_):
        raise ChunkingError("unsplittable_table_row", "verified-source", 12, 45)

    monkeypatch.setattr(container.ingest_company_documents._ingestion._chunker, "chunk", fail)
    response = TestClient(create_app(container=container)).post("/companies/AAPL/ingest", json={"as_of": "2025-01-02"})
    assert response.status_code == 500
    run = container.experiment_run_repository.list_runs()[0]
    assert run.status == "failed"
    assert run.configuration["processing_failure"] == {
        "reason": "unsplittable_table_row",
        "document_id": "verified-source",
        "start": 12,
        "end": 45,
    }


def test_batch_rejects_mixed_processing_variants_in_a_single_run(container):
    result = container.run_batch.execute(company="AAPL", as_of=date(2025, 1, 2))
    source = container.document_repository.list_documents()[0]
    chunk = container.chunk_repository.list_for_document(source.document_id)[0]
    mixed = replace(chunk, chunk_id="unexpected-baseline", processing_config_version="processing-v2")
    container.chunk_repository.save(mixed)
    score = container.chunk_score_repository.list_for_chunk(chunk.chunk_id)[0]
    container.chunk_score_repository.save(replace(score, chunk_id=mixed.chunk_id))
    aggregation = container.run_batch._aggregation
    with pytest.raises(ValueError, match="mixed processing variants"):
        aggregation.execute(
            company="AAPL",
            as_of=date(2025, 1, 2),
            run_id=result.run_id,
            processing_config_version=chunk.processing_config_version,
        )
