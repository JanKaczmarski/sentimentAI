"""Immutable generated-context artifacts, kept separate from source quotations."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime

from sentiment_system.domain.chunking import fingerprint
from sentiment_system.domain.predictions import _freeze_secret_free_mapping


@dataclass(frozen=True, slots=True)
class ContextArtifact:
    cache_key: str
    source_chunk_id: str
    document_id: str
    status: str
    description: str
    request_json: str
    raw_response: str
    response_metadata_json: str
    error_type: str
    created_at: str

    def __post_init__(self) -> None:
        if self.status not in {"completed", "failed"} or not all(
            (self.cache_key, self.source_chunk_id, self.document_id)
        ):
            raise ValueError("invalid context artifact identity/status")
        if self.status == "completed" and (not self.description.strip() or self.error_type):
            raise ValueError("completed context requires a description and no error")
        if self.status == "failed" and not self.error_type:
            raise ValueError("failed context requires an error type")
        if datetime.fromisoformat(self.created_at).tzinfo is None:
            raise ValueError("context timestamp requires timezone")
        _freeze_secret_free_mapping(asdict(self))
        if not isinstance(json.loads(self.request_json), dict) or not isinstance(
            json.loads(self.response_metadata_json), dict
        ):
            raise ValueError("context request/metadata must be objects")

    @property
    def artifact_id(self) -> str:
        return fingerprint(asdict(self))
