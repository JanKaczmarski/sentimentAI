"""Export source-linked descriptions for explicit factuality review."""

import json
from hashlib import sha256

from sentiment_system.domain.context import ContextArtifact
from sentiment_system.domain.documents import SourceDocument


def review_packet(
    artifact: ContextArtifact,
    document: SourceDocument,
    *,
    reviewer: str = "",
    unsupported_claims: tuple[str, ...] = (),
    findings: str = "",
) -> dict[str, object]:
    if document.document_id != artifact.document_id:
        raise ValueError("review source does not match context artifact")
    request = json.loads(artifact.request_json)
    if request.get("source_sha256") != sha256(document.cleaned_content.encode()).hexdigest():
        raise ValueError("review source hash does not match generation input")
    return {
        "artifact_id": artifact.artifact_id,
        "document_id": document.document_id,
        "source_chunk_id": artifact.source_chunk_id,
        "publication_date": document.published_at.isoformat(),
        "original_excerpt": request["source_chunk"]["content"],
        "selected_spans": request["selected_spans"],
        "omitted_spans": request.get("omitted_spans", []),
        "exact_generation_input": request["user"],
        "generated_description": artifact.description,
        "raw_response": artifact.raw_response,
        "response_metadata": json.loads(artifact.response_metadata_json),
        "reviewer": reviewer,
        "unsupported_claims": list(unsupported_claims),
        "findings": findings,
        "review_status": "reviewed" if reviewer and findings else "pending",
        "note": "Generated context is not source evidence. Review claims against the cited source spans.",
    }
