"""Opt-in real local provider smoke; synthetic text is never research evidence."""

import json
import os
from datetime import date

import pytest

from sentiment_system.adapters.outbound.embeddings.ollama import OllamaEmbeddingProvider
from sentiment_system.adapters.outbound.embeddings.tokenization import ollama_tokenizer
from sentiment_system.adapters.outbound.llm.local_llama import LocalLlamaLLMScorer
from sentiment_system.adapters.outbound.persistence.in_memory import InMemoryContextRepository
from sentiment_system.application.use_cases.contextualize_chunks import ContextualizeChunks
from sentiment_system.application.use_cases.llm_requests import contextual_embedding_input
from sentiment_system.bootstrap.context import generation_budget
from sentiment_system.domain.chunking import ChunkProvenance
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


def test_real_local_description_embedding_and_scoring_share_one_artifact():
    if os.getenv("RUN_LOCAL_CONTEXT_SMOKE") != "1":
        pytest.skip("RUN_LOCAL_CONTEXT_SMOKE=1 enables explicit local model calls")
    url, model = "http://localhost:11434/v1", "llama3.1:8b"
    budget = generation_budget("ollama", model, url, "", 2048)
    embedding_tokens = ollama_tokenizer(url, "nomic-embed-text")
    scorer = LocalLlamaLLMScorer(model_name=model, base_url=url, api_key="ollama", budget=lambda: budget)
    repository = InMemoryContextRepository()
    workflow = ContextualizeChunks(
        scorer,
        repository,
        budget,
        embedding_count=embedding_tokens.count,
        embedding_tokenizer=embedding_tokens.identity,
        embedding_limit=512,
    )
    text = (
        "Synthetic software-test fixture, not actual company financial data. "
        "Example Company first-quarter 2023 results: revenue was $100 million, up 12% year over year. "
        "Operating costs declined 3% year over year. No outlook is provided."
    )
    start = text.index("Example Company")
    end = text.index(" Operating costs")
    document = SourceDocument(
        "local-smoke", "synthetic-test", "AAPL", "fixture", date(2023, 5, 1), "release", text, text
    )
    chunk = DocumentChunk(
        "local-smoke-chunk",
        document.document_id,
        0,
        text[start:end],
        "test-only",
        ChunkProvenance(start, end, "narrative"),
    )
    contextual = workflow.execute(document, (chunk,), as_of=date(2023, 5, 2))[0]
    artifact = repository.get(contextual.context_id)
    assert workflow.execute(document, (chunk,), as_of=date(2023, 5, 2)) == (contextual,)
    embedding = OllamaEmbeddingProvider(model_name="nomic-embed-text", base_url=url, api_key="ollama").embed(
        contextual_embedding_input(contextual.model_input, contextual.generated_context)
    )
    assert len(embedding) > 0
    score = scorer.score_chunk(contextual, context=contextual.generated_context)
    assert score.parsed_output["request_provenance"]["max_tokens"] == 300
    assert json.loads(artifact.response_metadata_json)["description_tokens"] <= 500
    print(
        json.dumps(
            {
                "description": artifact.description,
                "generation": json.loads(artifact.response_metadata_json),
                "embedding_dimension": len(embedding),
                "note": "Synthetic smoke fixture, not thesis results.",
            }
        )
    )
