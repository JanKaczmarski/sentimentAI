"""Versioned production chunking; provider and parser types stay at the boundaries."""

import json
import math
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from hashlib import sha256

from sentiment_system.application.ports.embeddings import Embedding, EmbeddingProvider
from sentiment_system.application.ports.repositories import ChunkDerivationRepository
from sentiment_system.domain.chunking import (
    ChunkDerivation,
    ChunkProvenance,
    ProcessingSpan,
    SourceReference,
    fingerprint,
    render_chunk,
)
from sentiment_system.domain.documents import DocumentChunk, SourceDocument


@dataclass(frozen=True, slots=True)
class StructuralBlock:
    start: int
    end: int
    role: str = "narrative"
    references: tuple[SourceReference, ...] = ()
    heading: str = ""
    speaker: str = ""
    turn_id: str = ""
    qa_id: str = ""
    table_id: str = ""
    rows: tuple[tuple[int, int], ...] = ()
    omission: str = ""
    row_groups: tuple[SourceReference, ...] = ()


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    variant: str
    boundary_model: str
    embedding_tokenizer: str
    scoring_tokenizer: str
    embedding_limit: int = 512
    scoring_limit: int = 2000
    threshold: float = 0.55
    minimum_semantic_tokens: int = 96
    policy_version: str = "structure-native-v2"
    scoring_model: str = "declared-scoring-tokenizer"

    def __post_init__(self) -> None:
        if self.variant not in {"native", "structure"}:
            raise ValueError("unsupported reviewed chunking variant")
        if not all((self.boundary_model, self.embedding_tokenizer, self.scoring_tokenizer, self.policy_version)):
            raise ValueError("model, tokenizer and policy identities are required")
        if self.embedding_limit < 16 or not 1 <= self.scoring_limit <= 2000:
            raise ValueError("invalid chunk token limits")
        if not 0 < self.threshold < 1 or self.minimum_semantic_tokens < 1:
            raise ValueError("invalid semantic boundary configuration")

    @property
    def version(self) -> str:
        return f"{self.policy_version}:{self.variant}:{fingerprint(asdict(self))}"


class ChunkingError(ValueError):
    """Safe structured processing diagnostics, independent of provider messages."""

    def __init__(self, reason: str, document_id: str, start: int, end: int) -> None:
        super().__init__(f"{reason}:{document_id}:{start}:{end}")
        self.details: dict[str, object] = {"reason": reason, "document_id": document_id, "start": start, "end": end}


class StructureAwareChunker:
    """Produce contiguous immutable quotations and an exhaustive omission/coverage ledger."""

    def __init__(
        self,
        config: ChunkingConfig,
        *,
        embedding_count: Callable[[str], int],
        scoring_count: Callable[[str], int],
        structure: Callable[[SourceDocument], tuple[StructuralBlock, ...]],
        embeddings: EmbeddingProvider,
        repository: ChunkDerivationRepository,
    ) -> None:
        self._config = config
        self._embedding_count = embedding_count
        self._scoring_count = scoring_count
        self._structure = structure
        self._embeddings = embeddings
        self._repository = repository

    @property
    def config(self) -> ChunkingConfig:
        return self._config

    @property
    def processing_config_version(self) -> str:
        return self.config.version

    @property
    def configuration(self) -> dict[str, object]:
        return asdict(self.config)

    def _vector(self, text: str) -> Embedding:
        key = fingerprint([self.config.boundary_model, self.config.embedding_tokenizer, text])
        vector = self._repository.get_embedding(key)
        if vector is None:
            vector = self._embeddings.embed(text)
            if not vector or any(not math.isfinite(v) for v in vector) or sum(v * v for v in vector) == 0:
                raise ValueError("invalid boundary embedding")
            self._repository.save_embedding(key, vector)
        if not vector or any(not math.isfinite(v) for v in vector) or sum(v * v for v in vector) == 0:
            raise ValueError("invalid boundary embedding")
        return vector

    def _boundary(self, left: str, right: str) -> bool:
        if re.match(
            r"(?:it\b|it['’]s\b|this\b|these\b|those\b|such\b|in this\b|that\b|they\b|their\b|therefore\b)",
            right.lstrip(),
            re.I,
        ):
            return False  # Do not detach an explicit continuation from its antecedent for semantic similarity alone.
        if max(self._embedding_count(left), self._embedding_count(right)) > self.config.embedding_limit:
            return False  # The hard-budget splitter owns oversized sentences.
        a, b = self._vector(left), self._vector(right)
        if len(a) != len(b):
            raise ValueError("incompatible boundary embedding dimensions")
        similarity = sum(x * y for x, y in zip(a, b, strict=True)) / math.sqrt(
            sum(x * x for x in a) * sum(y * y for y in b)
        )
        return similarity < self.config.threshold

    def chunk(self, document: SourceDocument) -> tuple[DocumentChunk, ...]:
        text = document.cleaned_content
        chunks: list[DocumentChunk] = []
        ledger: list[ProcessingSpan] = []
        position = 0
        for block in self._structure(document):
            if block.start != position or not block.start < block.end <= len(text):
                raise ValueError("structural blocks do not preserve ordered source coverage")
            position = block.end
            for ref in (*block.references, *block.row_groups):
                if text[ref.start : ref.end] != ref.text:
                    raise ValueError("structural reference is not a verbatim source span")
            if block.omission or not text[block.start : block.end].strip():
                ledger.append(ProcessingSpan(block.start, block.end, block.role, reason=block.omission or "whitespace"))
                continue
            provenance = ChunkProvenance(
                start=block.start,
                end=block.end,
                role=block.role,
                references=block.references,
                heading=block.heading,
                speaker=block.speaker,
                turn_id=block.turn_id,
                qa_id=block.qa_id,
                table_id=block.table_id,
                embedding_tokenizer=self.config.embedding_tokenizer,
                scoring_tokenizer=self.config.scoring_tokenizer,
            )

            def details_for(start: int, end: int) -> ChunkProvenance:
                group = next((ref for ref in reversed(block.row_groups) if ref.start <= start), None)
                return replace(
                    provenance, start=start, end=end, references=provenance.references + ((group,) if group else ())
                )

            def fits(start: int, end: int) -> bool:
                rendered = render_chunk(text[start:end], details_for(start, end))
                return (
                    self._embedding_count(rendered) <= self.config.embedding_limit
                    and self._scoring_count(rendered) <= self.config.scoring_limit
                )

            def emit(start: int, end: int) -> None:
                value = text[start:end]
                if not value.strip():
                    ledger.append(ProcessingSpan(start, end, block.role, reason="whitespace"))
                    return
                current_details = details_for(start, end)
                rendered = render_chunk(value, current_details)
                details = replace(
                    current_details,
                    embedding_tokens=self._embedding_count(rendered),
                    scoring_tokens=self._scoring_count(rendered),
                )
                identity = fingerprint([document.document_id, self.config.version, asdict(details), value])
                chunk = DocumentChunk(
                    f"{document.document_id}:reviewed:{identity}",
                    document.document_id,
                    len(chunks),
                    value,
                    self.config.version,
                    details,
                )
                chunks.append(chunk)
                ledger.append(ProcessingSpan(start, end, block.role, chunk.chunk_id))

            units = block.rows or _narrative_units(text, block.start, block.end)
            start, end = block.start, block.start
            previous = ""
            for left, right in units:
                value = text[left:right]
                semantic = (
                    self.config.variant == "native"
                    and block.role == "narrative"
                    and bool(previous.strip())
                    and self._embedding_count(text[start:end]) >= self.config.minimum_semantic_tokens
                    and self._boundary(previous, value)
                )
                if end > start and (not fits(start, right) or semantic):
                    emit(start, end)
                    start = left
                if not fits(left, right):
                    if block.role == "financial_table":
                        raise ChunkingError("unsplittable_table_row", document.document_id, left, right)
                    # Preserve every character. A single over-budget word is explicit failure.
                    piece = left
                    for match in re.finditer(r"\S+\s*", value):
                        candidate = left + match.end()
                        if not fits(piece, candidate):
                            split = left + match.start()
                            if split == piece or not text[piece:split].strip():
                                raise ChunkingError("unsplittable_source_unit", document.document_id, piece, candidate)
                            emit(piece, split)
                            piece = split
                            if not fits(piece, candidate):
                                raise ChunkingError("unsplittable_source_unit", document.document_id, piece, candidate)
                    if piece < right:
                        emit(piece, right)
                    start = right
                end = right
                previous = value
            if end > start:
                emit(start, end)
        if position != len(text):
            raise ValueError("structural blocks omit source characters")
        self._repository.save(
            ChunkDerivation(
                document.document_id,
                self.config.version,
                sha256(text.encode()).hexdigest(),
                json.dumps(self.configuration, sort_keys=True),
                tuple(ledger),
            )
        )
        return tuple(chunks)


def _narrative_units(text: str, start: int, end: int) -> tuple[tuple[int, int], ...]:
    """Sentence and paragraph boundaries, protecting initials and common financial abbreviations."""
    value = text[start:end]
    boundaries = [start]
    for match in re.finditer(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z\d\"“])", value):
        if re.search(r"\b[A-Z]\.$|\b(?:Inc|Mr|Ms|Dr|U\.S|vs)\.$", value[: match.start()]):
            continue
        boundaries.append(start + match.end())
    boundaries.append(end)
    return tuple((left, right) for left, right in zip(boundaries, boundaries[1:]) if left < right)
