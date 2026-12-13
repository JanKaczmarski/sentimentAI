"""Environment settings for bounded, optional financial evidence ranking."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class EvidenceRankingConfig:
    enabled: bool = True
    candidate_limit: int = 64
    display_limit: int = 10
    model_path: Path | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "EvidenceRankingConfig":
        values = os.environ if environ is None else environ
        enabled = values.get("EVIDENCE_RANKING", "enabled").strip().lower()
        if enabled not in {"enabled", "disabled"}:
            raise ValueError("EVIDENCE_RANKING must be enabled or disabled")
        try:
            candidates = int(values.get("EVIDENCE_CANDIDATE_LIMIT", "64"))
            display = int(values.get("EVIDENCE_DISPLAY_LIMIT", "10"))
        except ValueError as error:
            raise ValueError("evidence ranking limits must be integers") from error
        if not 1 <= display <= candidates <= 256:
            raise ValueError("evidence ranking requires 1 <= display <= candidates <= 256")
        path = values.get("EVIDENCE_RERANKER_PATH", "").strip()
        return cls(enabled == "enabled", candidates, display, Path(path) if path else None)
