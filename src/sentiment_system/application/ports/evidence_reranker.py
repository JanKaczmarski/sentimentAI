"""Replaceable local query/passage relevance boundary; scores are not sentiment."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Protocol


class RerankerInputTooLong(ValueError):
    """Complete input pairs cannot fit without discarding source text."""

    def __init__(self, pair_tokens: tuple[int, ...]) -> None:
        super().__init__("complete reranker input exceeds its tokenizer budget")
        self.pair_tokens = pair_tokens


@dataclass(frozen=True, slots=True)
class RerankerResult:
    """Position-aligned raw relevance scores and measured complete-pair sizes."""

    scores: tuple[float, ...]
    pair_tokens: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.scores) != len(self.pair_tokens) or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in self.scores
        ):
            raise ValueError("invalid relevance scores")
        if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in self.pair_tokens):
            raise ValueError("invalid measured pair sizes")


class EvidenceReranker(Protocol):
    """Read an objective and original passages without provider-specific values."""

    @property
    def configuration(self) -> Mapping[str, object]: ...

    def rerank(self, objective: str, passages: Sequence[str]) -> RerankerResult: ...
