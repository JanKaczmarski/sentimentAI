"""Shared, provider-neutral request budgets and strict structured output handling."""

import json
from collections.abc import Callable
from dataclasses import dataclass


class StructuredOutputError(ValueError):
    """An available response failed validation; retain the raw artifact safely."""

    def __init__(self, message: str, *, raw_response: str = "", request_json: str = "{}") -> None:
        super().__init__(message)
        self.raw_response = raw_response
        self.request_json = request_json


@dataclass(frozen=True)
class RequestBudget:
    """Count the actual complete chat template, reserving provider completion space."""

    tokenizer: str
    model: str
    context_window: int
    count_chat: Callable[[str, str], int]
    input_ceiling: int = 15000
    count_text: Callable[[str], int] | None = None
    combine_system: bool = False

    def __post_init__(self) -> None:
        if not self.tokenizer or not self.model or self.context_window <= 500 or not 0 < self.input_ceiling <= 15000:
            raise ValueError("invalid request budget")

    def limit(self, completion: int) -> int:
        return min(self.input_ceiling, self.context_window - completion)

    def messages(self, system: str, user: str) -> list[dict[str, str]]:
        if self.combine_system:
            return [{"role": "user", "content": system + "\n\n" + user}]
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def measure(self, system: str, user: str, *, completion: int) -> dict[str, object]:
        count = self.count_chat(system, user)
        if count > self.limit(completion):
            raise ValueError("complete LLM request exceeds tokenizer input budget")
        return {
            "input_tokens": count,
            "input_limit": self.limit(completion),
            "tokenizer": self.tokenizer,
            "model": self.model,
            "max_tokens": completion,
            "temperature": 0,
            "chat_layout": "combined-user" if self.combine_system else "system-user",
        }


def description_output(raw: str) -> str:
    """Descriptions have a separate schema from the three numeric scoring fields."""
    try:
        value = strict_json_object(raw)
    except (ValueError, TypeError) as error:
        raise StructuredOutputError("context response is not JSON", raw_response=raw) from error
    if (
        not isinstance(value, dict)
        or set(value) != {"description"}
        or not isinstance(value["description"], str)
        or not value["description"].strip()
        or len(value["description"]) > 8000
    ):
        raise StructuredOutputError("unexpected context response schema", raw_response=raw)
    return value["description"].strip()


def strict_json_object(raw: str) -> dict[str, object]:
    """Reject duplicate fields and non-finite JSON constants rather than guessing intent."""

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result

    def invalid_constant(value: str) -> object:
        raise ValueError("non-finite JSON constant")

    payload = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    return payload


def scoring_user_content(chunk_input: str, context: str = "") -> str:
    source = f"Source chunk:\n{chunk_input}"
    if context:
        return f"Generated background (not a source quotation; target passage is authoritative):\n{context}\n\n{source}"
    return source


def contextual_embedding_input(chunk_input: str, context: str) -> str:
    return f"Generated background:\n{context}\n\n{chunk_input}"
