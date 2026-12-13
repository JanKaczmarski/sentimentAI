"""Artifact and third-party adapter regressions for the research harness."""

import json

import numpy as np
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers  # type: ignore[import-untyped]

from scripts.chunking_lab import baseline_chunks, chonkie_chunker, library_chunks, mapped_tables, write_json
from scripts.chunking_lab_review import seal_bundle
from sentiment_system.application.use_cases.chunking_comparison import (
    coverage,
    overlay_source_tables,
    structural_blocks,
)


def test_baseline_maps_production_whitespace_normalization_back_to_source():
    text = "RESULTS\n\nRevenue rose.  Costs fell.\n\nCash increased. Demand declined."
    assert coverage(text, baseline_chunks(text))["complete"]


def test_evidence_writer_never_overwrites_a_previous_artifact(tmp_path):
    path = tmp_path / "evidence.json"
    write_json(path, {"round": 1})
    with pytest.raises(FileExistsError):
        write_json(path, {"round": 2})
    assert json.loads(path.read_text()) == {"round": 1}


def test_actual_chonkie_bridge_uses_injected_embeddings_and_retains_source_spans():
    class TestEmbeddings:
        tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
        tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()

        def count(self, text):
            return len(self.tokenizer.encode(text).ids)

        def embed(self, text):
            return np.array([1.0, 0.0, 0.0])

        def embed_batch(self, texts):
            return [self.embed(text) for text in texts]

    embeddings = TestEmbeddings()
    chunker = chonkie_chunker(embeddings, 32, 0.72)
    text = ("Revenue increased significantly this quarter. Costs declined while cash increased. " * 8) + "\n"
    result = library_chunks(text, structural_blocks(text), chunker, embeddings.count, 32)
    assert coverage(text, result)["complete"]
    assert all(embeddings.count(text[s.start : s.end]) <= 32 for s in result)


def test_original_html_table_extent_overrides_individual_numeric_lines():
    raw = "<table><tr><th>Metric</th><th>2023</th><th>2022</th></tr><tr><td>Revenue</td><td>100</td><td>90</td></tr><tr><td>Cash</td><td>(20)</td><td>30</td></tr></table>"
    text = "RESULTS\n\nMetric 2023 2022\n\nRevenue 100 90\n\nCash (20) 30\n\nOUTLOOK\nDemand weakened."
    tables, metrics = mapped_tables(text, raw, "8-K")
    assert metrics == {"considered": 1, "mapped": 1, "unmapped": 0}
    blocks = overlay_source_tables(structural_blocks(text), tables)
    assert coverage(text, blocks)["complete"]
    source_table = next(b for b in blocks if b.heading.startswith("SOURCE TABLE"))
    assert "Metric 2023 2022" in source_table.heading
    assert "Cash (20) 30" in text[source_table.start : source_table.end]


def test_sealing_is_immutable_and_rejects_external_symlink_content(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "evidence.json").write_text('{"result": "original"}')
    seal_bundle(bundle)
    before = (bundle / "artifacts.json").read_bytes()
    with pytest.raises(FileExistsError, match="already sealed"):
        seal_bundle(bundle)
    assert (bundle / "artifacts.json").read_bytes() == before
    unsafe = tmp_path / "unsafe"
    unsafe.mkdir()
    (unsafe / "link").symlink_to(bundle / "evidence.json")
    with pytest.raises(ValueError, match="symlinks"):
        seal_bundle(unsafe)
