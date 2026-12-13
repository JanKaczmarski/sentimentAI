"""Immutable source locations and processing evidence, independent of provider types."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Any


@dataclass(frozen=True, slots=True)
class SourceReference:
    """Verbatim source-derived structural context, never a generated description."""

    start: int
    end: int
    role: str
    text: str

    def __post_init__(self) -> None:
        if self.start < 0 or self.end <= self.start or not self.role or not self.text.strip():
            raise ValueError("invalid source reference")


@dataclass(frozen=True, slots=True)
class ChunkProvenance:
    """Offsets refer to the unchanged cleaned derivation, not HTML byte offsets."""

    start: int
    end: int
    role: str
    references: tuple[SourceReference, ...] = ()
    heading: str = ""
    speaker: str = ""
    turn_id: str = ""
    qa_id: str = ""
    table_id: str = ""
    embedding_tokens: int = 0
    scoring_tokens: int = 0
    embedding_tokenizer: str = ""
    scoring_tokenizer: str = ""

    def __post_init__(self) -> None:
        if self.start < 0 or self.end <= self.start or not self.role:
            raise ValueError("invalid chunk source span")
        if self.embedding_tokens < 0 or self.scoring_tokens < 0:
            raise ValueError("invalid chunk token count")


def render_chunk(content: str, provenance: ChunkProvenance | None) -> str:
    """Keep structural background distinct from the authoritative original quotation."""
    if provenance is None or not provenance.references:
        return content
    context = "\n".join(f"{ref.role}: {ref.text.strip()}" for ref in provenance.references)
    return f"Source structure (verbatim):\n{context}\n\nSource excerpt:\n{content}"


def provenance_from_dict(payload: dict[str, Any] | None) -> ChunkProvenance | None:
    """Translate JSON at persistence/vector boundaries; missing means historical baseline."""
    if not payload:
        return None
    return ChunkProvenance(
        **{key: value for key, value in payload.items() if key != "references"},
        references=tuple(SourceReference(**ref) for ref in payload.get("references", ())),
    )


@dataclass(frozen=True, slots=True)
class ProcessingSpan:
    """A complete, ordered coverage ledger assigns every character once."""

    start: int
    end: int
    role: str
    chunk_id: str = ""
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ChunkDerivation:
    document_id: str
    processing_config_version: str
    source_sha256: str
    configuration_json: str
    spans: tuple[ProcessingSpan, ...]

    def __post_init__(self) -> None:
        position = 0
        for span in self.spans:
            if span.start != position or span.end <= span.start or bool(span.chunk_id) == bool(span.reason):
                raise ValueError("invalid processing coverage ledger")
            position = span.end

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fingerprint(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
