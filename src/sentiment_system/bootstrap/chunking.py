"""Compose explicitly selected production chunking with actual model tokenizers."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from sentiment_system.adapters.outbound.embeddings.tokenization import (
    ModelTokenizer,
    ollama_tokenizer,
    tokenizer_from_file,
)
from sentiment_system.adapters.outbound.sources.structure import source_structure
from sentiment_system.application.ports.embeddings import EmbeddingProvider
from sentiment_system.application.ports.repositories import ChunkDerivationRepository
from sentiment_system.application.use_cases.reviewed_chunking import ChunkingConfig, StructureAwareChunker
from sentiment_system.bootstrap.config import EmbeddingConfig, LLMConfig, RuntimeConfigurationError
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


@dataclass(frozen=True)
class _TestTokenAccounting:
    """Explicit fake accounting only when the corresponding model is itself fake."""

    identity: str = "test-only-whitespace-v1"
    model_identity: str = "test-only-deterministic-sha256-v1"
    input_limit: int = 512
    count: Callable[[str], int] = lambda text: len(text.split())


class _DeferredChunker(StructureAwareChunker):
    """Model metadata is loaded on an explicit ingestion attempt, never on ASGI import."""

    def __init__(self, factory: Callable[[], StructureAwareChunker]) -> None:
        self._factory = factory

    @cached_property
    def resolved(self) -> StructureAwareChunker:
        return self._factory()

    @property
    def config(self) -> ChunkingConfig:
        return self.resolved.config

    def chunk(self, document: SourceDocument) -> tuple[DocumentChunk, ...]:
        return self.resolved.chunk(document)


def build_chunker(
    embedding_config: EmbeddingConfig,
    llm_config: LLMConfig,
    embeddings: EmbeddingProvider,
    repository: ChunkDerivationRepository,
) -> StructureAwareChunker | None:
    # Candidate B failed independent semantic confirmation; default promotion is gated.
    variant = os.getenv("CHUNKING_VARIANT", "baseline").strip().casefold()
    if variant == "baseline":
        return None
    if variant not in {"native", "structure"}:
        raise RuntimeConfigurationError("CHUNKING_VARIANT must be baseline, structure, or native")
    return _DeferredChunker(lambda: _resolve_chunker(variant, embedding_config, llm_config, embeddings, repository))


def _resolve_chunker(
    variant: str,
    embedding_config: EmbeddingConfig,
    llm_config: LLMConfig,
    embeddings: EmbeddingProvider,
    repository: ChunkDerivationRepository,
) -> StructureAwareChunker:
    embedding: ModelTokenizer | _TestTokenAccounting
    scoring: ModelTokenizer | _TestTokenAccounting
    if embedding_config.backend == "mock":
        embedding = _TestTokenAccounting()
    elif embedding_config.backend == "ollama":
        embedding = ollama_tokenizer(embedding_config.base_url, embedding_config.model_name)
    else:
        from tokenizers import Tokenizer  # type: ignore[import-untyped]
        from transformers import AutoTokenizer

        loaded = AutoTokenizer.from_pretrained(embedding_config.model_name, trust_remote_code=False)
        tokenizer = Tokenizer.from_str(loaded.backend_tokenizer.to_str())
        tokenizer.no_truncation()
        tokenizer.no_padding()
        embedding = ModelTokenizer(
            tokenizer,
            f"huggingface:{embedding_config.model_name}:{loaded.init_kwargs.get('_commit_hash', 'declared-model')}",
            min(512, loaded.model_max_length),
        )
    if llm_config.backend == "deterministic":
        scoring = _TestTokenAccounting()
    elif os.getenv("CHUNKING_SCORING_TOKENIZER"):
        scoring = tokenizer_from_file(
            Path(os.environ["CHUNKING_SCORING_TOKENIZER"]), model_identity=llm_config.model_name, input_limit=2000
        )
    elif llm_config.backend == "ollama":
        scoring = ollama_tokenizer(llm_config.base_url, llm_config.model_name)
    else:
        raise RuntimeConfigurationError(
            "CHUNKING_SCORING_TOKENIZER must identify the configured Cyfronet model's tokenizer.json"
        )
    return StructureAwareChunker(
        ChunkingConfig(
            variant,
            embedding.model_identity,
            embedding.identity,
            scoring.identity,
            min(int(os.getenv("CHUNKING_EMBEDDING_LIMIT", "512")), embedding.input_limit),
            min(2000, scoring.input_limit),
            scoring_model=scoring.model_identity,
        ),
        embedding_count=embedding.count,
        scoring_count=scoring.count,
        structure=source_structure,
        embeddings=embeddings,
        repository=repository,
    )
