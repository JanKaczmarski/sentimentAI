"""OpenAI-compatible adapter for a local or self-hosted Llama model."""

import json
from collections.abc import Callable, Mapping
from hashlib import sha256
from typing import Any, cast

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

from sentiment_system.application.ports.llm import ChunkScoringResult, TokenUsage
from sentiment_system.application.use_cases.llm_requests import (
    RequestBudget,
    StructuredOutputError,
    scoring_user_content,
    strict_json_object,
)
from sentiment_system.domain.documents import DocumentChunk
from sentiment_system.domain.sentiment import SentimentScore


class LLMProviderError(RuntimeError):
    """Raised when a configured provider cannot return valid structured output."""

    def __init__(self, message: str, *, raw_response: str = "", request_json: str = "{}") -> None:
        super().__init__(message)
        self.raw_response = raw_response
        self.request_json = request_json


class LocalLlamaLLMScorer:
    """Score chunks through an OpenAI-compatible Ollama endpoint without fallback."""

    prompt = (
        "Score the source text independently of any investor thesis. Return only a JSON object with exactly these "
        "numeric fields: score, confidence, importance_score. Each value must be between 0 and 1. "
        "score is polarity where 0 is negative, 0.5 is neutral, and 1 is positive. "
        "importance_score is general evidence value."
    )

    def __init__(
        self,
        *,
        model_name: str,
        base_url: str,
        api_key: str,
        client: Any | None = None,
        budget: Callable[[], RequestBudget] | None = None,
        provider: str = "openai-compatible",
    ) -> None:
        if not model_name.strip():
            raise ValueError("model_name is required")
        if not base_url.strip():
            raise ValueError("base_url is required")
        if not api_key.strip():
            raise ValueError("api_key is required")
        self._model_name = model_name
        self._client = client or OpenAI(api_key=api_key, base_url=base_url)
        self._budget = budget
        self._provider = provider
        self._endpoint_identity = sha256(base_url.encode()).hexdigest()

    @property
    def configuration(self) -> Mapping[str, object]:
        return {"provider": self._provider, "model": self._model_name, "endpoint_sha256": self._endpoint_identity}

    def score_chunk(self, chunk: DocumentChunk, *, context: str = "") -> ChunkScoringResult:
        """Call the provider and reject transport, parsing, or schema failures explicitly."""
        user_content = scoring_user_content(chunk.model_input, context)
        raw_response, metadata = self.generate(self.prompt, user_content, max_tokens=300)
        try:
            parsed_output = _parse_output(raw_response)
        except LLMProviderError as error:
            raise LLMProviderError(
                str(error), raw_response=raw_response, request_json=json.dumps(dict(metadata))
            ) from error
        return ChunkScoringResult(
            sentiment=SentimentScore(
                score=_number(parsed_output, "score"), confidence=_number(parsed_output, "confidence")
            ),
            importance_score=_number(parsed_output, "importance_score"),
            raw_response=raw_response,
            parsed_output={**parsed_output, **({"request_provenance": dict(metadata)} if self._budget else {})},
            token_usage=(
                TokenUsage(cast(int, metadata["prompt_tokens"]), cast(int, metadata["completion_tokens"]))
                if "prompt_tokens" in metadata
                else None
            ),
        )

    def generate(self, system: str, user: str, *, max_tokens: int) -> tuple[str, Mapping[str, object]]:
        """Shared generation/transport for descriptions and scoring; never serialize credentials."""
        budget = self._budget() if self._budget else None
        metadata: dict[str, object] = {
            "system": system,
            "user": user,
            **dict(self.configuration),
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if budget:
            try:
                metadata.update(budget.measure(system, user, completion=max_tokens))
            except ValueError as error:
                metadata.update(
                    tokenizer=budget.tokenizer,
                    input_limit=budget.limit(max_tokens),
                    input_tokens=budget.count_chat(system, user),
                )
                raise StructuredOutputError(
                    "complete LLM request exceeds budget", request_json=json.dumps(metadata)
                ) from error
        try:
            response = self._client.chat.completions.create(
                model=self._model_name,
                messages=(
                    cast(list[ChatCompletionMessageParam], budget.messages(system, user))
                    if budget
                    else [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ]
                ),
                temperature=0,
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
            )
            raw_response = response.choices[0].message.content
        except Exception as error:
            raise LLMProviderError("LLM provider request failed", request_json=json.dumps(metadata)) from error

        if not isinstance(raw_response, str) or not raw_response.strip():
            raise LLMProviderError(
                "LLM provider returned an empty response",
                raw_response=raw_response if isinstance(raw_response, str) else "",
                request_json=json.dumps(metadata),
            )
        try:
            usage = _token_usage(response)
            if usage:
                metadata.update(prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)
                if usage.completion_tokens > max_tokens or (budget and usage.prompt_tokens > budget.limit(max_tokens)):
                    raise ValueError("provider token usage exceeds request budget")
            reason = getattr(response.choices[0], "finish_reason", None)
            metadata["finish_reason"] = reason
            metadata["response_model"] = getattr(response, "model", None)
            if reason not in {None, "stop"}:
                raise ValueError("provider response did not complete")
        except (ValueError, LLMProviderError) as error:
            raise LLMProviderError(
                "LLM provider returned an incomplete or invalid response",
                raw_response=raw_response,
                request_json=json.dumps(metadata),
            ) from error
        return raw_response, metadata


def _parse_output(raw_response: str) -> dict[str, object]:
    try:
        payload = strict_json_object(raw_response)
    except ValueError as error:
        raise LLMProviderError("LLM provider returned invalid JSON") from error
    if not isinstance(payload, dict) or set(payload) != {"score", "confidence", "importance_score"}:
        raise LLMProviderError("LLM provider returned an unexpected scoring schema")
    for key in payload:
        _number(payload, key)
    return payload


def _number(payload: Mapping[str, object], key: str) -> float:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise LLMProviderError(f"LLM provider field {key} must be between 0 and 1")
    return float(value)


def _token_usage(response: Any) -> TokenUsage | None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    prompt_tokens = getattr(usage, "prompt_tokens", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    if (
        isinstance(prompt_tokens, bool)
        or not isinstance(prompt_tokens, int)
        or prompt_tokens < 0
        or isinstance(completion_tokens, bool)
        or not isinstance(completion_tokens, int)
        or completion_tokens < 0
    ):
        raise LLMProviderError("LLM provider returned invalid token usage")
    return TokenUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
