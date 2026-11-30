"""Opt-in verification of the actual FEAT-040 experiment, without provider calls."""

import json
import os
from hashlib import sha256
from pathlib import Path

import pytest
from tokenizers import Tokenizer  # type: ignore[import-untyped]

from scripts.curate_earnings_calls import contained_file
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


@pytest.mark.integration
def test_real_chunking_artifacts_preserve_sources_and_frozen_confirmation(monkeypatch):
    location = os.getenv("CHUNKING_LAB_BUNDLE")
    if not location:
        pytest.skip("CHUNKING_LAB_BUNDLE is not configured")
    import httpx

    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("artifact verification must remain offline"))
    bundle = Path(location)
    selection_bytes = (bundle / "selection.json").read_bytes()
    selection = json.loads(selection_bytes)
    root = Path(selection["data_root"])
    corpus = root / "data/corpora" / FINAL_CORPUS_VERSION
    assert sha256((root / selection["corpus_manifest"]).read_bytes()).hexdigest() == selection["corpus_manifest_sha256"]
    frozen_bytes = (bundle / "rounds/round3/config.json").read_bytes()
    assert (bundle / "rounds/confirmation/config.json").read_bytes() == frozen_bytes
    frozen = json.loads(frozen_bytes)
    for label, checksum in frozen["implementation_sha256"].items():
        assert sha256((bundle / f"rounds/round3/implementation-{label}.py").read_bytes()).hexdigest() == checksum
        assert sha256((bundle / f"rounds/confirmation/implementation-{label}.py").read_bytes()).hexdigest() == checksum
    confirmation = json.loads((bundle / "rounds/confirmation/run.json").read_text())
    assert confirmation["frozen_config_sha256"] == sha256(frozen_bytes).hexdigest()
    assert frozen["selection_sha256"] == sha256(selection_bytes).hexdigest()
    assert frozen["embedding"]["digest"] == "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"
    tokenizer = Tokenizer.from_file(str(bundle / "tokenizer.json"))
    assert sha256((bundle / "tokenizer.json").read_bytes()).hexdigest() == frozen["embedding"]["tokenizer_sha256"]
    identifiers = []
    for phase, name, expected in (("exploration", "round3", 36), ("confirmation", "confirmation", 12)):
        samples = selection["samples"][phase]
        assert len(samples) == expected
        assert {r["company"] for r in samples} == {"META", "CRM", "V", "DIS", "WHR", "T"}
        assert {r["document_type"] for r in samples} == {"10-K", "10-Q", "earnings_release", "earnings_call_transcript"}
        records = sorted((bundle / "rounds" / name).glob("[0-9][0-9]-*.json"))
        assert len(records) == expected
        for sample, path in zip(samples, records, strict=True):
            assert sample["published_at"] < "2024-08-28"
            identifiers.append(sample["record_id"])
            text = contained_file(corpus, sample["cleaned_path"]).read_bytes()
            assert sha256(text).hexdigest() == sample["cleaned_sha256"]
            assert sha256(contained_file(corpus, sample["raw_path"]).read_bytes()).hexdigest() == sample["raw_sha256"]
            artifact = json.loads(path.read_text())
            assert artifact["record"] == sample
            for strategy, result in artifact["strategies"].items():
                assert result["coverage"]["complete"]
                assert "".join(c["text"] for c in result["chunks"]) == text.decode()
                for chunk in result["chunks"]:
                    assert chunk["text"] == text.decode()[chunk["start"] : chunk["end"]]
                    assert chunk["tokens"] == len(tokenizer.encode(chunk["text"]).ids)
                    if strategy != "baseline":
                        assert chunk["tokens"] <= frozen["maximum_tokens"]
            assert artifact["source_table_mapping"]["unmapped"] == 0
    assert len(set(identifiers)) == 48
