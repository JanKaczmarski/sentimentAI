"""Local reranker contracts: complete-pair budgets, pinned files, and no truncation."""

from hashlib import sha256
from pathlib import Path

import pytest

from sentiment_system.adapters.outbound.reranking import (
    MODEL_FILES,
    LocalEvidenceReranker,
    verify_model_files,
)
from sentiment_system.application.ports.evidence_reranker import RerankerInputTooLong


class Model:
    def __init__(self):
        self.calls = []

    def tokenizer(self, query, passage, *, truncation):
        assert truncation is False
        return {"input_ids": list(range(len(query.split()) + len(passage.split()) + 3))}

    def predict(self, pairs, **kwargs):
        self.calls.append((pairs, kwargs))
        return [-2.5 for pair in pairs]


@pytest.fixture
def local(tmp_path, monkeypatch):
    # Test the real file-verification boundary with a small controlled artifact.
    import sentiment_system.adapters.outbound.reranking as module

    hashes = {}
    for name in MODEL_FILES:
        payload = name.encode()
        (tmp_path / name).write_bytes(payload)
        hashes[name] = sha256(payload).hexdigest()
    monkeypatch.setattr(module, "MODEL_FILES", hashes)
    model = Model()
    return LocalEvidenceReranker(tmp_path, model_factory=lambda path: model), model, tmp_path


def test_local_reranker_counts_complete_pairs_and_returns_raw_relevance_in_input_order(local):
    adapter, model, _ = local
    result = adapter.rerank("financial risks", ("Revenue grew.", "Margins declined."))
    assert result.scores == (-2.5, -2.5)
    assert result.pair_tokens == (7, 7)
    assert model.calls[0][0] == [("financial risks", "Revenue grew."), ("financial risks", "Margins declined.")]
    assert model.calls[0][1]["batch_size"] == 8
    assert adapter.configuration["pair_limit"] == 512
    assert adapter.configuration["revision"]


def test_local_reranker_refuses_overflow_without_ever_running_truncated_inference(local):
    adapter, model, _ = local
    with pytest.raises(RerankerInputTooLong) as failure:
        adapter.rerank("financial risks", ("word " * 510,))
    assert failure.value.pair_tokens == (515,)
    assert model.calls == []


def test_missing_or_changed_local_weights_are_explicit_and_never_loaded(local):
    _, model, directory = local
    (directory / "model.safetensors").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        LocalEvidenceReranker(directory, model_factory=lambda path: model).rerank("query", ("passage",))
    assert not model.calls
    with pytest.raises(ValueError, match="missing"):
        verify_model_files(directory / "missing")


def test_constructing_local_reranker_is_lazy_and_does_not_download():
    adapter = LocalEvidenceReranker(Path("/missing/not-provisioned"))
    assert adapter.configuration["model"] == "cross-encoder/ms-marco-MiniLM-L6-v2"


def test_real_pinned_model_measures_pairs_and_scores_financial_passages_offline():
    import os

    directory = os.getenv("RERANKER_TEST_MODEL_PATH")
    if not directory:
        pytest.skip("RERANKER_TEST_MODEL_PATH is not configured")
    adapter = LocalEvidenceReranker(Path(directory))
    result = adapter.rerank(
        "Company revenue growth and financial outlook",
        (
            "Revenue increased 20 percent and management raised its earnings guidance.",
            "The shareholder meeting will be held on Tuesday.",
        ),
    )
    assert result.scores[0] > result.scores[1]
    assert all(3 < count <= 512 for count in result.pair_tokens)
