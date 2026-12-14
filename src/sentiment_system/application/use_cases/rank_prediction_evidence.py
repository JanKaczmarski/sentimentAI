"""Best-effort display ranking over authoritative completed-run evidence only."""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from math import isfinite

from sentiment_system.application.ports.embeddings import EmbeddingProvider
from sentiment_system.application.ports.evidence_reranker import EvidenceReranker, RerankerInputTooLong
from sentiment_system.application.ports.repositories import ChunkRepository, ChunkScoreRepository, DocumentRepository
from sentiment_system.application.ports.vector_store import VectorMatch, VectorQuery, VectorStore
from sentiment_system.domain.documents import DocumentChunk
from sentiment_system.domain.predictions import ExperimentRun, Prediction, PredictionEvidence

OBJECTIVE_VERSION = "financial-evidence-v1"


def financial_objective(company: str) -> str:
    return (
        "Evidence about changes in financial performance, revenue, profitability, cash flow, "
        f"guidance, material business risks and opportunities for {company}."
    )


def _plain(value: object) -> object:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    return value


def _digest(value: object) -> str:
    return sha256(
        json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class RankPredictionEvidence:
    """Order displayed quotes; never select scoring inputs or recalculate sentiment."""

    def __init__(
        self,
        documents: DocumentRepository,
        chunks: ChunkRepository,
        scores: ChunkScoreRepository,
        embeddings: EmbeddingProvider,
        vectors: VectorStore,
        reranker: EvidenceReranker,
        *,
        embedding_configuration: Mapping[str, object],
        fingerprint: Callable[[DocumentChunk], str | None],
        candidate_limit: int = 64,
        display_limit: int = 10,
    ) -> None:
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (candidate_limit, display_limit)):
            raise ValueError("ranking limits must be integers")
        if not 1 <= display_limit <= candidate_limit <= 256:
            raise ValueError("ranking requires 1 <= display_limit <= candidate_limit <= 256")
        self._documents, self._chunks, self._scores = documents, chunks, scores
        self._embeddings, self._vectors, self._reranker = embeddings, vectors, reranker
        self._embedding_configuration = dict(embedding_configuration)
        self._fingerprint = fingerprint
        self._candidate_limit, self._display_limit = candidate_limit, display_limit

    def execute(self, prediction: Prediction, *, run: ExperimentRun) -> Prediction:
        objective = financial_objective(prediction.company)
        # A short-term thesis combines 30/90-day snapshots; a long-term one 90/365.
        max_window = 90 if int(prediction.lookback_days) == 30 else 365
        lower = prediction.as_of - timedelta(days=max_window)
        audit: dict[str, object] = {
            "version": "evidence-ranking-v1",
            "objective_version": OBJECTIVE_VERSION,
            "objective": objective,
            "run_id": run.run_id,
            "company": prediction.company,
            "as_of": prediction.as_of.isoformat(),
            "published_from": lower.isoformat(),
            "snapshot_windows": [30, 90] if int(prediction.lookback_days) == 30 else [90, 365],
            "similarity": "cosine",
            "source_scope": run.configuration.get("source_scope"),
            "source_manifest_sha256": run.configuration.get("source_manifest_sha256"),
            "processing_config_version": run.configuration.get("processing_config_version"),
            "embedding": self._embedding_configuration,
            "reranker": dict(self._reranker.configuration),
            "candidate_limit": self._candidate_limit,
            "display_limit": self._display_limit,
            "duplicate_policy": "whitespace-identical-structured-passage-same-date-v1",
            "tie_break": "reranker_desc,vector_desc,chunk_id_asc",
            "original_ids": [e.chunk_id for e in prediction.evidence],
            "original_evidence_sha256": _digest(
                [
                    [
                        e.chunk_id,
                        e.excerpt,
                        e.context_id,
                        e.generated_context,
                        e.published_at.isoformat(),
                        e.sentiment.score,
                        e.sentiment.confidence,
                        e.importance_score,
                    ]
                    for e in prediction.evidence
                ]
            ),
            "eligible": [],
            "candidates": [],
            "rejected": [],
            "suppressed": [],
            "fallback_reason": None,
        }

        def finish(reason: str | None, selected: tuple[PredictionEvidence, ...] | None = None) -> Prediction:
            evidence = prediction.evidence if selected is None else selected
            audit.update(fallback_reason=reason, selected_ids=[e.chunk_id for e in evidence])
            audit["artifact_id"] = _digest(audit)
            return replace(
                prediction,
                evidence=evidence,
                prediction_id="",
                run_metadata={**prediction.run_metadata, "evidence_ranking": audit},
            )

        config = run.configuration
        lineage = config.get("source_lineage")
        if (
            run.status != "completed"
            or run.run_id != prediction.run_id
            or config.get("company") not in {None, prediction.company}
            or config.get("as_of") != prediction.as_of.isoformat()
            or config.get("source_scope") not in {"frozen", "operational"}
            or _plain(config.get("embedding")) != self._embedding_configuration
            or not isinstance(config.get("processing_config_version"), str)
            or not isinstance(lineage, (list, tuple))
            or (config.get("source_scope") == "frozen" and not config.get("source_manifest_sha256"))
        ):
            return finish("unverifiable_run")

        membership: dict[str, tuple[object, object]] = {}
        for item in lineage:
            if not isinstance(item, Mapping) or not isinstance(item.get("chunk_ids"), (list, tuple)):
                return finish("unverifiable_run")
            for chunk_id in item["chunk_ids"]:
                if not isinstance(chunk_id, str) or chunk_id in membership:
                    return finish("unverifiable_run")
                membership[chunk_id] = (item.get("document_id"), item.get("source_id"))
        eligible: dict[str, tuple[PredictionEvidence, DocumentChunk]] = {}
        for evidence in prediction.evidence:
            chunk = self._chunks.get(evidence.chunk_id)
            document = self._documents.get(chunk.document_id) if chunk else None
            score = next((s for s in self._scores.list_for_chunk(evidence.chunk_id) if s.run_id == run.run_id), None)
            if (
                chunk is None
                or document is None
                or score is None
                or score.excluded
                or score.importance_score < 0.05
                or score.sentiment.confidence <= 0
                or membership.get(chunk.chunk_id) != (document.document_id, document.source_id)
                or document.company != prediction.company
                or not lower <= document.published_at < prediction.as_of
                or evidence.published_at != document.published_at
                or evidence.excerpt != chunk.content
                or evidence.context_id != chunk.context_id
                or evidence.generated_context != chunk.generated_context
                or evidence.sentiment != score.sentiment
                or evidence.importance_score != score.importance_score
                or chunk.processing_config_version != config["processing_config_version"]
            ):
                continue
            eligible[chunk.chunk_id] = (evidence, chunk)
        audit["eligible"] = [
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "passage_sha256": sha256(c.model_input.encode()).hexdigest(),
                "context_id": c.context_id,
            }
            for _, c in eligible.values()
        ]
        if not eligible:
            return finish("no_eligible_evidence")
        try:
            embedding = self._embeddings.embed(objective)
            audit["query_embedding_sha256"] = _digest(embedding)
        except Exception:
            return finish("embedding_failure")
        try:
            query = VectorQuery(
                embedding,
                company=prediction.company,
                include_excluded=True,
                limit=self._candidate_limit,
                processing_config_version=str(config["processing_config_version"]),
                chunk_ids=tuple(sorted(eligible)),
                published_before=prediction.as_of,
                published_from=lower,
            )
            matches = self._vectors.search(query)
            indexed = self._vectors.get_indexed(
                tuple(m.chunk.chunk_id for m in matches if m.chunk.chunk_id in eligible)
            )
            accepted: dict[str, VectorMatch] = {}
            rejected: list[dict[str, object]] = []
            for match in matches:
                entry = eligible.get(match.chunk.chunk_id)
                point = indexed.get(match.chunk.chunk_id)
                expected = self._fingerprint(entry[1]) if entry else None
                if (
                    entry is None
                    or point is None
                    or not expected
                    or point.embedding_fingerprint != expected
                    or point.dimension != len(embedding)
                    or point.chunk != entry[1]
                    or point.company != prediction.company
                    or point.published_at != entry[0].published_at
                    or match.chunk != entry[1]
                    or match.company != prediction.company
                    or match.published_at != entry[0].published_at
                    or not isfinite(match.score)
                ):
                    rejected.append({"chunk_id": match.chunk.chunk_id, "reason": "ineligible_or_incompatible_point"})
                    continue
                previous = accepted.get(match.chunk.chunk_id)
                if previous is None or match.score > previous.score:
                    accepted[match.chunk.chunk_id] = match
            audit["rejected"] = rejected
            candidates = sorted(accepted.values(), key=lambda m: (-m.score, m.chunk.chunk_id))[: self._candidate_limit]
        except Exception:
            return finish("vector_failure")
        if not candidates:
            return finish("no_compatible_candidates")
        records = [
            {
                "chunk_id": m.chunk.chunk_id,
                "vector_score": m.score,
                "embedding_fingerprint": indexed[m.chunk.chunk_id].embedding_fingerprint,
            }
            for m in candidates
        ]
        audit["candidates"] = records
        if rejected:
            return finish("incompatible_points")
        try:
            result = self._reranker.rerank(objective, tuple(m.chunk.model_input for m in candidates))
            if len(result.scores) != len(candidates) or len(result.pair_tokens) != len(candidates):
                raise ValueError("reranker must return one score and measurement per passage")
            if any(count > 512 for count in result.pair_tokens):
                raise RerankerInputTooLong(result.pair_tokens)
            for item, relevance, count in zip(records, result.scores, result.pair_tokens, strict=True):
                item.update(reranker_score=relevance, pair_tokens=count)
            ordered = sorted(
                range(len(candidates)),
                key=lambda i: (-result.scores[i], -candidates[i].score, candidates[i].chunk.chunk_id),
            )
        except RerankerInputTooLong as error:
            audit["overflow_pair_tokens"] = list(error.pair_tokens)
            return finish("reranker_input_overflow")
        except Exception:
            return finish("reranker_failure")
        selected: list[PredictionEvidence] = []
        candidate_ids = {match.chunk.chunk_id for match in candidates}
        suppressed: list[dict[str, object]] = [
            {"chunk_id": item.chunk_id, "reason": "not_retrieved"}
            for item in prediction.evidence
            if item.chunk_id not in candidate_ids
        ]
        seen: dict[tuple[str, str], str] = {}
        for i in ordered:
            evidence = eligible[candidates[i].chunk.chunk_id][0]
            # Identical row quotations can still have different source headers/units.
            original_passage = eligible[evidence.chunk_id][1].model_input
            key = (evidence.published_at.isoformat(), " ".join(original_passage.split()))
            if key in seen:
                suppressed.append(
                    {
                        "chunk_id": evidence.chunk_id,
                        "reason": "identical_quotation_same_date",
                        "retained_chunk_id": seen[key],
                    }
                )
            elif len(selected) >= self._display_limit:
                suppressed.append({"chunk_id": evidence.chunk_id, "reason": "display_limit"})
            else:
                seen[key] = evidence.chunk_id
                selected.append(evidence)
        audit["suppressed"] = suppressed
        return finish(None, tuple(selected))
