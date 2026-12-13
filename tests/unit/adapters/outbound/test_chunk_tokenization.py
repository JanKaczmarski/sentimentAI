"""Token accounting must measure the whole input, not a tokenizer's truncated view."""

import pytest
from tokenizers import Tokenizer, models, pre_tokenizers  # type: ignore[import-untyped]

from sentiment_system.adapters.outbound.embeddings.tokenization import tokenizer_from_file, tokenizer_from_gguf


def test_saved_tokenizer_truncation_and_padding_do_not_hide_input_overflow(tmp_path):
    raw = Tokenizer(models.WordLevel({"[UNK]": 0, "Revenue": 1}, unk_token="[UNK]"))
    raw.pre_tokenizer = pre_tokenizers.Whitespace()
    raw.enable_truncation(max_length=4)
    raw.enable_padding(length=4, pad_id=0, pad_token="[UNK]")
    path = tmp_path / "tokenizer.json"
    raw.save(str(path))
    measured = tokenizer_from_file(path, model_identity="pinned-model", input_limit=4)
    assert measured.count("Revenue " * 20) == 20
    assert measured.count("Revenue") == 1
    assert measured.identity.startswith("tokenizer-sha256:")


def test_unknown_gguf_model_never_falls_back_to_whitespace():
    with pytest.raises(ValueError, match="unsupported GGUF tokenizer"):
        tokenizer_from_gguf({"tokenizer.ggml.model": "unsupported", "tokenizer.ggml.tokens": []})
