"""Pinned, offline local cross-encoder for financial evidence presentation."""

from collections.abc import Callable, Mapping, Sequence
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from threading import Lock
from typing import Any

from sentiment_system.application.ports.evidence_reranker import RerankerInputTooLong, RerankerResult

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L6-v2"
MODEL_REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
MODEL_FILES = {
    "model.safetensors": "821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae",
    "tokenizer_config.json": "a5c2e5a7b1a29a0702cd28c08a399b5ecc110c263009d17f7e3b415f25905fd8",
    "special_tokens_map.json": "3c3507f36dff57bce437223db3b3081d1e2b52ec3e56ee55438193ecb2c94dd6",
    "config.json": "380e02c93f431831be65d99a4e7e5f67c133985bf2e77d9d4eba46847190bacc",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


def verify_model_files(directory: Path) -> None:
    """Verify actual model/tokenizer bytes, not a mutable directory or model alias."""
    for name, expected in MODEL_FILES.items():
        path = directory / name
        if not path.is_file():
            raise ValueError("pinned reranker model file is missing")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("pinned reranker model file checksum mismatch")


class LocalEvidenceReranker:
    """Lazy CPU inference; explicit provisioned files only, no request-time downloads."""

    def __init__(self, directory: Path | None = None, *, model_factory: Callable[[Path], Any] | None = None) -> None:
        self._directory = directory
        self._model_factory = model_factory or _load_model
        self._model: Any = None
        self._lock = Lock()

    @property
    def configuration(self) -> Mapping[str, object]:
        return {
            "model": MODEL_NAME,
            "revision": MODEL_REVISION,
            "files_sha256": dict(MODEL_FILES),
            "tokenizer": MODEL_FILES["tokenizer.json"],
            "pair_limit": 512,
            "batch_size": 8,
            "device": "cpu",
            "score_kind": "raw_logit",
            "input": "original-structured-passage-v1",
            "libraries": {name: version(name) for name in ("sentence-transformers", "transformers", "torch")},
        }

    def rerank(self, objective: str, passages: Sequence[str]) -> RerankerResult:
        if not objective.strip() or any(not p.strip() for p in passages):
            raise ValueError("reranking requires an objective and nonempty passages")
        if not passages:
            return RerankerResult((), ())
        with self._lock:
            if self._model is None:
                directory = self._directory
                if directory is None:
                    from huggingface_hub import snapshot_download

                    directory = Path(snapshot_download(MODEL_NAME, revision=MODEL_REVISION, local_files_only=True))
                verify_model_files(directory)
                self._model = self._model_factory(directory)
            pairs = [(objective, passage) for passage in passages]
            counts = tuple(len(self._model.tokenizer(q, p, truncation=False)["input_ids"]) for q, p in pairs)
            if any(count > 512 for count in counts):
                raise RerankerInputTooLong(counts)
            values = self._model.predict(pairs, batch_size=8, show_progress_bar=False, convert_to_numpy=True)
            return RerankerResult(tuple(float(value) for value in values), counts)


def _load_model(directory: Path) -> Any:
    import torch
    from sentence_transformers import CrossEncoder

    return CrossEncoder(
        str(directory),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        max_length=512,
        activation_fn=torch.nn.Identity(),
        model_kwargs={"use_safetensors": True},
    )
