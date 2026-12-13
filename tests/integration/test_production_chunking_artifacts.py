"""Offline verification of actual FEAT-041 source-linked regression/confirmation exports."""

import json
import os
from hashlib import sha256
from pathlib import Path

import pytest
from tokenizers import Tokenizer  # type: ignore[import-untyped]

from scripts.review_production_chunking import verify_artifact
from sentiment_system.adapters.outbound.sources.cached import _parse_final_companies, _parse_final_record
from sentiment_system.application.use_cases.ingest_documents import _normalize_document
from sentiment_system.application.use_cases.reviewed_chunking import ChunkingConfig
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


@pytest.mark.integration
def test_actual_production_chunking_artifacts_have_exact_sources_tokens_and_frozen_confirmation(monkeypatch):
    location = os.getenv("CHUNKING_PRODUCTION_BUNDLE")
    if not location:
        pytest.skip("CHUNKING_PRODUCTION_BUNDLE is not configured")
    import httpx

    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("verification is offline"))
    bundle = Path(location)
    selection_bytes = (bundle / "selection.json").read_bytes()
    selection = json.loads(selection_bytes)
    old = Path(selection["previous_bundle"])
    origin = json.loads((old / "selection.json").read_text())
    while "data_root" not in origin:
        origin = json.loads((Path(origin["previous_bundle"]) / "selection.json").read_text())
    root = Path(origin["data_root"])
    corpus = root / "data/corpora" / FINAL_CORPUS_VERSION
    manifest = json.loads((corpus / "manifest.json").read_text())
    assert sha256((corpus / "manifest.json").read_bytes()).hexdigest() == selection["source_manifest_sha256"]
    regression_ids = {r["record_id"] for r in selection["samples"]["regression"]}
    confirmation_ids = {r["record_id"] for r in selection["samples"]["confirmation"]}
    assert len(regression_ids) == 60 and len(confirmation_ids) == 12
    assert not regression_ids & confirmation_ids
    previous = json.loads((old / "selection.json").read_text())["samples"]
    assert regression_ids == {r["record_id"] for values in previous.values() for r in values}
    frozen = (bundle / "release-verification/config.json").read_bytes()
    assert (bundle / "confirmation/config.json").read_bytes() == frozen
    config = json.loads(frozen)
    assert config["selection_sha256"] == sha256(selection_bytes).hexdigest()
    application = Path(__file__).resolve().parents[2]
    for relative, checksum in config["implementation_sha256"].items():
        assert sha256((application / relative).read_bytes()).hexdigest() == checksum
    companies = _parse_final_companies(manifest["companies"])
    for phase, folder in (("regression", "release-verification"), ("confirmation", "confirmation")):
        directory = bundle / folder
        summary = json.loads((directory / "summary.json").read_text())
        assert len(summary["results"]) == len(selection["samples"][phase])
        failures = [r for r in summary["results"] if r["status"] != "passed"]
        if phase == "regression":
            assert not failures
        else:
            assert len(failures) == 1 and failures[0]["error"].startswith("unsplittable_table_row:")
        embedding = Tokenizer.from_file(str(directory / "embedding-tokenizer.json"))
        scoring = Tokenizer.from_file(str(directory / "scoring-tokenizer.json"))
        sources = selection["samples"][phase]
        assert {r["company"] for r in sources} == {"META", "CRM", "V", "DIS", "WHR", "T"}
        assert {r["document_type"] for r in sources} == {"10-K", "10-Q", "earnings_release", "earnings_call_transcript"}
        for index, record in enumerate(sources):
            assert record["published_at"] < "2024-08-28"
            source = _normalize_document(_parse_final_record(record, corpus, companies, FINAL_CORPUS_VERSION))
            if summary["results"][index]["status"] == "failed":
                assert not (directory / f"{index:02d}-{record['company']}.json").exists()
                continue  # An explicit failure is preserved, not certified as successful chunking.
            artifact = json.loads((directory / f"{index:02d}-{record['company']}.json").read_text())
            assert artifact["record"] == record
            chunks = verify_artifact(
                artifact,
                source,
                ChunkingConfig(**config["chunking"]).version,
                lambda s: len(embedding.encode(s).ids),
                lambda s: len(scoring.encode(s).ids),
            )
            assert all(c.provenance is not None for c in chunks)
