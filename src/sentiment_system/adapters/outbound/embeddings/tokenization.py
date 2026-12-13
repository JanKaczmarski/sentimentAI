"""Actual model tokenizers; no whitespace fallback for real model inputs."""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx
from tokenizers import (  # type: ignore[import-untyped]
    AddedToken,
    Regex,
    Tokenizer,
    models,
    normalizers,
    pre_tokenizers,
    processors,
)


@dataclass(frozen=True)
class ModelTokenizer:
    tokenizer: Any
    model_identity: str
    input_limit: int

    @property
    def identity(self) -> str:
        return f"tokenizer-sha256:{sha256(self.tokenizer.to_str().encode()).hexdigest()}"

    def count(self, text: str) -> int:
        return len(self.tokenizer.encode(text).ids)


def tokenizer_from_file(path: Path, *, model_identity: str, input_limit: int) -> ModelTokenizer:
    tokenizer = Tokenizer.from_file(str(path))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return ModelTokenizer(tokenizer, model_identity, input_limit)


def ollama_tokenizer(base_url: str, model_name: str) -> ModelTokenizer:
    """Restore supported GGUF tokenizers, pinning actual model and vocabulary identities."""
    root = base_url.rstrip("/").removesuffix("/v1")
    with httpx.Client(base_url=root + "/", timeout=60) as client:
        tags = client.get("api/tags").raise_for_status().json()["models"]
        name = model_name if ":" in model_name else model_name + ":latest"
        model = next((row for row in tags if row["name"] == name), None)
        if model is None:
            raise ValueError("configured Ollama model is not installed")
        metadata = (
            client.post("api/show", json={"model": name, "verbose": True}).raise_for_status().json()["model_info"]
        )
    tokenizer = tokenizer_from_gguf(metadata)
    architecture = metadata.get("general.architecture", "")
    limit = metadata.get(f"{architecture}.context_length")
    if not isinstance(limit, int) or limit <= 0:
        raise ValueError("model does not declare a tokenizer input limit")
    return ModelTokenizer(tokenizer, f"ollama:{name}@sha256:{model['digest']}", limit)


def tokenizer_from_gguf(metadata: dict[str, Any]) -> Any:
    vocabulary = metadata["tokenizer.ggml.tokens"]
    if metadata["tokenizer.ggml.model"] == "bert":
        vocab = {
            (token[1:] if token.startswith("▁") else token if re.fullmatch(r"\[.+\]", token) else "##" + token): index
            for index, token in enumerate(vocabulary)
        }
        tokenizer = Tokenizer(models.WordPiece(vocab, unk_token="[UNK]"))
        tokenizer.normalizer = normalizers.BertNormalizer(lowercase=True)
        tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
        tokenizer.post_processor = processors.TemplateProcessing(
            single="[CLS] $A [SEP]", special_tokens=[("[CLS]", vocab["[CLS]"]), ("[SEP]", vocab["[SEP]"])]
        )
        return tokenizer
    if metadata["tokenizer.ggml.model"] == "gpt2" and metadata.get("tokenizer.ggml.pre") == "llama-bpe":
        tokenizer = Tokenizer(
            models.BPE(
                {token: index for index, token in enumerate(vocabulary)},
                [tuple(pair.split(" ", 1)) for pair in metadata["tokenizer.ggml.merges"]],
            )
        )
        pattern = r"(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+"
        tokenizer.pre_tokenizer = pre_tokenizers.Sequence(
            [
                pre_tokenizers.Split(Regex(pattern), behavior="isolated"),
                pre_tokenizers.ByteLevel(add_prefix_space=False, use_regex=False),
            ]
        )
        tokenizer.add_special_tokens(
            [
                AddedToken(token, special=True)
                for token, kind in zip(vocabulary, metadata["tokenizer.ggml.token_type"], strict=True)
                if kind == 3
            ]
        )
        bos = metadata["tokenizer.ggml.bos_token_id"]
        tokenizer.post_processor = processors.TemplateProcessing(
            single=f"{vocabulary[bos]} $A", special_tokens=[(vocabulary[bos], bos)]
        )
        return tokenizer
    raise ValueError("unsupported GGUF tokenizer; supply an explicit matching tokenizer.json")
