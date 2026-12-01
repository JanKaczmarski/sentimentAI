"""Exercise the actual SDK translation, request ceilings and failure artifacts offline."""

import json

import httpx
import pytest
from openai import OpenAI

from sentiment_system.adapters.outbound.llm.local_llama import LLMProviderError, LocalLlamaLLMScorer
from sentiment_system.application.use_cases.llm_requests import RequestBudget
from sentiment_system.domain.documents import DocumentChunk


def provider(handler, *, window=8192):
    client = OpenAI(
        api_key="test-only-credential",
        base_url="https://provider.example/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    budget = RequestBudget(
        "fixture-chat-tokenizer", "fixture-model", window, lambda system, user: len(system) + len(user) + 32
    )
    return LocalLlamaLLMScorer(
        model_name="fixture-model",
        base_url="https://provider.example/v1",
        api_key="test-only-credential",
        client=client,
        budget=lambda: budget,
    )


def completion(raw, *, reason="stop", prompt_tokens=200):
    return httpx.Response(
        200,
        json={
            "id": "fixture",
            "object": "chat.completion",
            "created": 0,
            "model": "fixture-model",
            "choices": [{"index": 0, "finish_reason": reason, "message": {"role": "assistant", "content": raw}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 9, "total_tokens": prompt_tokens + 9},
        },
    )


def test_context_and_scoring_share_transport_but_have_separate_schemas_and_caps():
    calls = []

    def handle(request):
        body = json.loads(request.content)
        calls.append(body)
        return completion(
            '{"description":"Quarterly results context."}'
            if body["max_tokens"] == 500
            else '{"score":0.7,"confidence":0.8,"importance_score":0.9}'
        )

    adapter = provider(handle)
    raw, metadata = adapter.generate("describe", "source", max_tokens=500)
    result = adapter.score_chunk(
        DocumentChunk("chunk", "doc", 0, "Revenue grew."), context=json.loads(raw)["description"]
    )
    assert [call["max_tokens"] for call in calls] == [500, 300]
    assert all(call["temperature"] == 0 for call in calls)
    assert "Quarterly results context." in calls[1]["messages"][1]["content"]
    assert metadata["tokenizer"] == "fixture-chat-tokenizer"
    assert result.parsed_output["request_provenance"]["max_tokens"] == 300
    assert "test-only-credential" not in str(metadata) + str(result.parsed_output)


@pytest.mark.parametrize(
    "raw, reason, usage",
    [
        ("not json", "stop", 200),
        ('{"score":0.7}', "stop", 200),
        ('{"score":0.7}', "length", 200),
        ('{"score":0.7}', "stop", 16000),
    ],
)
def test_bad_scoring_preserves_raw_output_and_request_provenance(raw, reason, usage):
    adapter = provider(lambda request: completion(raw, reason=reason, prompt_tokens=usage))
    with pytest.raises(LLMProviderError) as caught:
        adapter.score_chunk(DocumentChunk("chunk", "doc", 0, "Revenue grew."))
    assert caught.value.raw_response == raw
    assert json.loads(caught.value.request_json)["max_tokens"] == 300


def test_full_request_budget_includes_system_context_and_chat_framing():
    calls = []
    adapter = provider(lambda request: calls.append(request), window=501)
    with pytest.raises(ValueError, match="budget"):
        adapter.generate("long system instructions" * 50, "source", max_tokens=500)
    assert not calls
