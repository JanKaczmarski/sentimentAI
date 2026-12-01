"""Lazy runtime wiring for source-grounded context and actual chat token accounting."""

import json
import os
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from functools import cached_property, lru_cache
from pathlib import Path

from sentiment_system.adapters.outbound.embeddings.tokenization import ModelTokenizer, ollama_tokenizer
from sentiment_system.application.ports.llm import ContextGenerator, LLMScorer
from sentiment_system.application.ports.repositories import ContextRepository
from sentiment_system.application.use_cases.contextualize_chunks import ContextualizeChunks
from sentiment_system.application.use_cases.llm_requests import RequestBudget
from sentiment_system.bootstrap.chunking import _TestTokenAccounting
from sentiment_system.bootstrap.config import EmbeddingConfig, LLMConfig, RuntimeConfigurationError
from sentiment_system.domain.chunking import fingerprint
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


class _DevelopmentContextGenerator:
    """Explicit fake outputs for fake-model development; never selected in research."""

    configuration: Mapping[str, object] = {"provider": "deterministic", "model": "test-only-context-v1"}

    def generate(self, system: str, user: str, *, max_tokens: int) -> tuple[str, Mapping[str, object]]:
        data = json.loads(user)
        text = f"Test-only context for {data['metadata']['company']}: {data['target_chunk'][:160]}"
        return json.dumps({"description": text}), {"test_only": True}


class DeferredContextualizer(ContextualizeChunks):
    def __init__(self, factory: Callable[[], ContextualizeChunks]) -> None:
        self._factory = factory

    @cached_property
    def resolved(self) -> ContextualizeChunks:
        return self._factory()

    @property
    def configuration(self) -> dict[str, object]:
        return self.resolved.configuration

    def execute(
        self, document: SourceDocument, chunks: Sequence[DocumentChunk], *, as_of: date | None = None
    ) -> tuple[DocumentChunk, ...]:
        return self.resolved.execute(document, chunks, as_of=as_of)


@lru_cache(maxsize=8)
def generation_budget(backend: str, model: str, base_url: str, tokenizer_path: str, window: int) -> RequestBudget:
    if backend == "deterministic":
        return RequestBudget(
            "test-only-whitespace-chat-v1",
            "test-only-context-v1",
            window,
            lambda system, user: len((system + user).split()),
        )
    if tokenizer_path:
        from transformers import AutoTokenizer

        path = Path(tokenizer_path)
        if not path.is_dir():
            raise RuntimeConfigurationError(
                "CONTEXT_LLM_TOKENIZER must be a local tokenizer directory with chat template"
            )
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
        tokenizer.backend_tokenizer.no_truncation()
        tokenizer.backend_tokenizer.no_padding()
        template = tokenizer.chat_template
        if not template:
            raise RuntimeConfigurationError("contextual generation requires the model's actual chat template")
        from jinja2.exceptions import TemplateError

        combine_system = False
        try:
            tokenizer.apply_chat_template(
                [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
                tokenize=True,
                add_generation_prompt=True,
            )
        except TemplateError:
            # Gemma-style templates accept user/assistant only. Send exactly what we count.
            tokenizer.apply_chat_template(
                [{"role": "user", "content": "s\n\nu"}], tokenize=True, add_generation_prompt=True
            )
            combine_system = True
        identity = fingerprint([json.loads(tokenizer.backend_tokenizer.to_str()), template])

        def count_chat(system: str, user: str) -> int:
            return len(
                tokenizer.apply_chat_template(
                    (
                        [{"role": "user", "content": system + "\n\n" + user}]
                        if combine_system
                        else [{"role": "system", "content": system}, {"role": "user", "content": user}]
                    ),
                    tokenize=True,
                    add_generation_prompt=True,
                )
            )

        return RequestBudget(
            "hf-chat-sha256:" + identity,
            model,
            min(window, tokenizer.model_max_length),
            count_chat,
            count_text=lambda text: len(tokenizer.encode(text, add_special_tokens=False)),
            combine_system=combine_system,
        )
    if backend == "ollama":
        restored = ollama_tokenizer(base_url, model)
        # GGUF restoration currently supports Llama-3 for generation (BERT is embeddings only).
        vocabulary = restored.tokenizer.get_vocab()
        required = {"<|begin_of_text|>", "<|start_header_id|>", "<|end_header_id|>", "<|eot_id|>"}
        if not required.issubset(vocabulary):
            raise RuntimeConfigurationError("supply CONTEXT_LLM_TOKENIZER for this model's actual chat template")

        def count_llama(system: str, user: str) -> int:
            rendered = (
                "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n"
                + system
                + "<|eot_id|><|start_header_id|>user<|end_header_id|>\n\n"
                + user
                + "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"
            )
            return len(restored.tokenizer.encode(rendered, add_special_tokens=False).ids)

        return RequestBudget(
            restored.identity + ":llama3-chat-v1",
            restored.model_identity,
            min(window, restored.input_limit),
            count_llama,
            count_text=lambda text: len(restored.tokenizer.encode(text, add_special_tokens=False).ids),
        )
    raise RuntimeConfigurationError("CONTEXT_LLM_TOKENIZER is required for hosted contextual generation")


def budget_factory(config: LLMConfig) -> Callable[[], RequestBudget]:
    path = os.getenv("CONTEXT_LLM_TOKENIZER", "")
    window = int(os.getenv("LLM_CONTEXT_WINDOW") or ("2048" if config.backend == "ollama" else "8192"))
    return lambda: generation_budget(config.backend, config.model_name, config.base_url, path, window)


def build_contextualizer(
    embedding: EmbeddingConfig, llm: LLMConfig, generator: LLMScorer, repository: ContextRepository
) -> ContextualizeChunks | None:
    variant = os.getenv("RAG_VARIANT", "standard").strip().casefold()
    if variant not in {"standard", "contextual"}:
        raise RuntimeConfigurationError("RAG_VARIANT must be standard or contextual")
    if variant == "standard":
        return None

    def resolve() -> ContextualizeChunks:
        tokens: ModelTokenizer | _TestTokenAccounting
        if embedding.backend == "mock":
            tokens = _TestTokenAccounting()
        elif embedding.backend == "ollama":
            tokens = ollama_tokenizer(embedding.base_url, embedding.model_name)
        else:
            from transformers import AutoTokenizer

            loaded = AutoTokenizer.from_pretrained(embedding.model_name, trust_remote_code=False)
            loaded.backend_tokenizer.no_truncation()
            loaded.backend_tokenizer.no_padding()
            tokens = ModelTokenizer(
                loaded.backend_tokenizer,
                f"huggingface:{embedding.model_name}:{loaded.init_kwargs.get('_commit_hash')}",
                min(512, loaded.model_max_length),
            )
        provider: ContextGenerator
        if llm.backend == "deterministic":
            provider = _DevelopmentContextGenerator()
        elif isinstance(generator, ContextGenerator):
            provider = generator
        else:
            raise RuntimeConfigurationError("configured LLM adapter does not support context generation")
        return ContextualizeChunks(
            provider,
            repository,
            budget_factory(llm)(),
            embedding_count=tokens.count,
            embedding_tokenizer=tokens.identity,
            embedding_model=tokens.model_identity,
            embedding_limit=min(tokens.input_limit, int(os.getenv("CONTEXT_EMBEDDING_LIMIT", "512"))),
        )

    return DeferredContextualizer(resolve)
