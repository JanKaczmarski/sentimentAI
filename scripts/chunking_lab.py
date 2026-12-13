"""FEAT-040 offline source-span chunking comparison with real local embeddings.

Prepare once, run exploration rounds, then pass a frozen exploration config to
confirmation. Outputs are new immutable review directories, never corpus edits.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import numpy as np
from bs4 import BeautifulSoup
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, processors  # type: ignore[import-untyped]

from scripts.curate_earnings_calls import contained_file
from scripts.review_sec_extraction import _new_output
from sentiment_system.application.use_cases.chunking_comparison import (
    Span,
    build_chunks,
    coverage,
    overlay_source_tables,
    sample_records,
    structural_blocks,
)
from sentiment_system.application.use_cases.ingest_documents import _chunk_document
from sentiment_system.application.use_cases.sec_content import sec_html_to_text, select_sec_content
from sentiment_system.domain.documents import SourceDocument
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2, sort_keys=True) + "\n")


def prepare(root: Path, output: Path) -> Path:
    """Freeze metadata only; confirmation source contents are not opened here."""
    manifest_path = root / "data/corpora" / FINAL_CORPUS_VERSION / "manifest.json"
    raw = manifest_path.read_bytes()
    payload = json.loads(raw)
    selection = sample_records(payload["records"])
    output = _new_output(root, output)
    write_json(
        output / "selection.json",
        {
            "schema_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "data_root": str(root),
            "corpus_manifest": str(manifest_path.relative_to(root)),
            "corpus_manifest_sha256": sha(raw),
            "selection_rule": "sha256(record_id) within company/type; rotating 6 exploration + 2 confirmation per company",
            "samples": selection,
        },
    )
    (output / "rounds").mkdir()
    (output / "embedding_cache").mkdir()
    return output


class LocalEmbeddings:
    """Research-only adapter: cached Ollama vectors and its actual WordPiece vocabulary."""

    def __init__(self, bundle: Path, base_url: str = "http://localhost:11434") -> None:
        if urlparse(base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("chunking lab requires a local embedding server")
        self.client = httpx.Client(base_url=base_url, timeout=180)
        tags = self.client.get("/api/tags").raise_for_status().json()["models"]
        model = next(row for row in tags if row["name"] == "nomic-embed-text:latest")
        self.identity = {"model": model["name"], "digest": model["digest"]}
        info = self.client.post("/api/show", json={"model": model["name"], "verbose": True}).raise_for_status().json()
        metadata = info["model_info"]
        if metadata["tokenizer.ggml.model"] != "bert":
            raise ValueError("the lab currently supports the installed BERT WordPiece tokenizer only")
        # GGUF serializes initial WordPiece tokens with a SentencePiece-style
        # marker and continuation tokens without ##. Restore HF WordPiece spelling.
        vocabulary = {
            (token[1:] if token.startswith("▁") else token if re.fullmatch(r"\[.+\]", token) else "##" + token): index
            for index, token in enumerate(metadata["tokenizer.ggml.tokens"])
        }
        self.tokenizer = Tokenizer(models.WordPiece(vocabulary, unk_token="[UNK]"))
        self.tokenizer.normalizer = normalizers.BertNormalizer(lowercase=True)
        self.tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
        self.tokenizer.post_processor = processors.TemplateProcessing(
            single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 101), ("[SEP]", 102)]
        )
        serialized = self.tokenizer.to_str()
        self.identity["tokenizer_sha256"] = sha(serialized.encode())
        self.identity["tokenizer"] = "GGUF WordPiece vocabulary; BertNormalizer(lowercase=True); CLS/SEP"
        self.cache = bundle / "embedding_cache"
        tokenizer_path = bundle / "tokenizer.json"
        if not tokenizer_path.exists():
            tokenizer_path.write_text(serialized, encoding="utf-8")
        elif tokenizer_path.read_text() != serialized:
            raise ValueError("tokenizer changed since this bundle was prepared")
        self.calls = 0
        self.hits = 0
        self.memory: dict[str, np.ndarray[Any, Any]] = {}
        # Compare actual local-server token counts, not whitespace estimates.
        probes = [
            "Revenue fell 3.2% to $20 million.",
            "GAAP and non-GAAP (loss): −12.5%; FY2023.",
            "Sales\t2022\t2021\nNet loss\t(100)\t90",
        ]
        validation = []
        for probe in probes:
            response = (
                self.client.post("/api/embed", json={"model": model["name"], "input": probe, "truncate": False})
                .raise_for_status()
                .json()
            )
            measured = response["prompt_eval_count"]
            expected = self.count(probe)
            validation.append({"text": probe, "local_count": expected, "server_count": measured})
            if expected != measured:
                raise ValueError(f"tokenizer probe mismatch: local={expected}, server={measured}")
        self.validation = validation

    def count(self, text: str) -> int:
        return len(self.tokenizer.encode(text).ids)

    def embed_batch(self, texts: list[str]) -> list[np.ndarray[Any, Any]]:
        keys = [sha(json.dumps([self.identity, text], sort_keys=True).encode()) for text in texts]
        missing: dict[str, str] = {}
        for key, text in zip(keys, texts, strict=True):
            if key in self.memory:
                self.hits += 1
            elif (self.cache / f"{key}.json").exists():
                value = read_json(self.cache / f"{key}.json")
                if value["input_sha256"] != sha(text.encode()) or value["identity"] != self.identity:
                    raise ValueError("embedding cache identity mismatch")
                self.memory[key] = np.asarray(value["embedding"])
                self.hits += 1
            else:
                missing[key] = text
        pending = list(missing.items())
        for offset in range(0, len(pending), 16):
            batch = pending[offset : offset + 16]
            response = (
                self.client.post(
                    "/api/embed",
                    json={"model": self.identity["model"], "input": [text for _, text in batch], "truncate": False},
                )
                .raise_for_status()
                .json()
            )
            self.calls += 1
            for (key, text), vector in zip(batch, response["embeddings"], strict=True):
                array = np.asarray(vector, dtype=np.float64)
                if array.shape != (768,) or not np.isfinite(array).all() or np.linalg.norm(array) == 0:
                    raise ValueError("invalid real embedding vector")
                self.memory[key] = array
                write_json(
                    self.cache / f"{key}.json",
                    {"identity": self.identity, "input_sha256": sha(text.encode()), "embedding": vector},
                )
        return [self.memory[key] for key in keys]

    def embed(self, text: str) -> np.ndarray[Any, Any]:
        return self.embed_batch([text])[0]


def chonkie_chunker(embeddings: LocalEmbeddings, maximum: int, threshold: float) -> Any:
    """Keep the optional research library and its types outside application code."""
    import importlib

    library = importlib.import_module("chonkie")
    base = importlib.import_module("chonkie.embeddings").BaseEmbeddings

    class Bridge(base):  # type: ignore[misc, valid-type]
        def embed(self, text: str) -> Any:
            return embeddings.embed(text)

        def embed_batch(self, texts: list[str]) -> Any:
            return embeddings.embed_batch(texts)

        @property
        def dimension(self) -> int:
            return 768

        def get_tokenizer(self) -> Any:
            return embeddings.tokenizer

    return library.SemanticChunker(
        embedding_model=Bridge(),
        chunk_size=maximum,
        threshold=threshold,
        skip_window=0,
        min_characters_per_sentence=1,
        similarity_window=3,
    )


def library_chunks(
    text: str, blocks: tuple[Span, ...], library: Any, count: Callable[[str], int], maximum: int
) -> tuple[Span, ...]:
    result: list[Span] = []
    for block in blocks:
        if block.kind != "text" or count(text[block.start : block.end]) <= 64:
            result.extend(build_chunks(text, (block,), count=count, maximum=maximum))
            continue
        value = text[block.start : block.end]
        proposed = library.chunk(value)
        reconstructed = "".join(piece.text for piece in proposed)
        if reconstructed != value:
            # Explicitly retain this failure, never pretend a library's changed text is a source span.
            result.extend(
                Span(s.start, s.end, s.kind, s.heading, (*s.issues, "chonkie_text_changed_fallback"))
                for s in build_chunks(text, (block,), count=count, maximum=maximum)
            )
            continue
        for piece in proposed:
            span = Span(block.start + piece.start_index, block.start + piece.end_index, block.kind, block.heading)
            result.extend(build_chunks(text, (span,), count=count, maximum=maximum))
    return tuple(result)


def baseline_chunks(text: str) -> tuple[Span, ...]:
    document = SourceDocument("lab", "lab", "META", "lab", datetime.now().date(), "lab", text, text)
    produced = _chunk_document(
        document, processing_config_version="processing-v2", token_counter=lambda s: len(s.split())
    )
    spans = []
    position = 0
    # Production normalizes whitespace; retain mapping through the ordered non-whitespace stream.
    tokens = list(re.finditer(r"\S+", text))
    for piece in produced:
        words = piece.content.split()
        end_index = position + len(words)
        if [m.group() for m in tokens[position:end_index]] != words:
            raise ValueError("production baseline cannot be aligned to original source")
        start = tokens[position].start() if position else 0
        end = tokens[end_index].start() if end_index < len(tokens) else len(text)
        spans.append(Span(start, end))
        position = end_index
    return tuple(spans)


def mapped_tables(text: str, raw: str, form: str) -> tuple[tuple[Span, ...], dict[str, int]]:
    """Locate selected HTML financial tables in unchanged reviewed text, recording misses."""
    normalized: list[str] = []
    offsets: list[int] = []
    for index, character in enumerate(text):
        for char in unicodedata.normalize("NFKC", character):
            if char.isspace():
                if normalized and normalized[-1] != " ":
                    normalized.append(" ")
                    offsets.append(index)
            else:
                normalized.append(char)
                offsets.append(index)
    flat = "".join(normalized)
    soup = BeautifulSoup(select_sec_content(raw, form=form).content, "html.parser")
    tables = []
    considered = 0
    cursor = 0
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if table.find("table") or len(rows) < 3:
            continue
        numeric = sum(len(re.findall(r"\d[\d,.]*", row.get_text(" ", strip=True))) >= 2 for row in rows)
        if numeric < len(rows) / 2:
            continue
        value = " ".join(unicodedata.normalize("NFKC", sec_html_to_text(str(table))).split())
        if not value:
            continue
        considered += 1
        start = flat.find(value, cursor)
        if start < 0:
            continue
        end = start + len(value)
        source_start, source_end = offsets[start], offsets[end - 1] + 1
        context = text[source_start:source_end].strip().splitlines()[:8]
        tables.append(Span(source_start, source_end, "table", "SOURCE TABLE: " + " | ".join(context)[:320]))
        cursor = end
    return tuple(tables), {"considered": considered, "mapped": len(tables), "unmapped": considered - len(tables)}


def compare(
    text: str,
    embeddings: LocalEmbeddings,
    config: dict[str, Any],
    document_type: str = "",
    raw: str = "",
    form: str = "",
) -> dict[str, Any]:
    blocks = structural_blocks(
        text, protect_tables=config["protect_tables"], transcript=document_type == "earnings_call_transcript"
    )
    tables: tuple[Span, ...] = ()
    table_mapping = {"considered": 0, "mapped": 0, "unmapped": 0}
    if raw:
        tables, table_mapping = mapped_tables(text, raw, form)
        blocks = overlay_source_tables(blocks, tables)
    maximum = config["maximum_tokens"]
    count = embeddings.count
    library = chonkie_chunker(embeddings, maximum, config["similarity_threshold"])
    native_calls: dict[tuple[str, str], bool] = {}

    def boundary(left: str, right: str) -> bool:
        if count(left) > maximum or count(right) > maximum:
            return False  # The exact token-budget splitter handles oversized atomic sentences.
        key = (left, right)
        if key not in native_calls:
            a, b = embeddings.embed_batch([left, right])
            similarity = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
            native_calls[key] = similarity < config["similarity_threshold"]
        return native_calls[key]

    strategies: dict[str, Callable[[], tuple[Span, ...]]] = {
        "baseline": lambda: baseline_chunks(text),
        "structure": lambda: build_chunks(text, blocks, count=count, maximum=maximum),
        "native": lambda: build_chunks(text, blocks, count=count, maximum=maximum, boundary=boundary),
        "chonkie": lambda: library_chunks(text, blocks, library, count, maximum),
    }
    results = {}
    for name, action in strategies.items():
        started = time.monotonic()
        calls, hits = embeddings.calls, embeddings.hits
        chunks = action()
        results[name] = {
            "coverage": coverage(text, chunks),
            "seconds": time.monotonic() - started,
            "embedding_http_calls": embeddings.calls - calls,
            "embedding_cache_hits": embeddings.hits - hits,
            "chunks": [
                {**asdict(chunk), "tokens": count(text[chunk.start : chunk.end]), "text": text[chunk.start : chunk.end]}
                for chunk in chunks
            ],
        }
    return {"blocks": [asdict(block) for block in blocks], "source_table_mapping": table_mapping, "strategies": results}


def execute(
    bundle: Path, phase: str, name: str, maximum: int, threshold: float, protect_tables: bool, frozen: Path | None
) -> None:
    selection_bytes = (bundle / "selection.json").read_bytes()
    selection = json.loads(selection_bytes)
    root = Path(selection["data_root"])
    corpus = root / "data/corpora" / FINAL_CORPUS_VERSION
    if sha((root / selection["corpus_manifest"]).read_bytes()) != selection["corpus_manifest_sha256"]:
        raise ValueError("source manifest changed")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("invalid round name")
    output = bundle / "rounds" / name
    output.mkdir(exist_ok=False)
    embeddings = LocalEmbeddings(bundle)
    config = {
        "maximum_tokens": maximum,
        "similarity_threshold": threshold,
        "protect_tables": protect_tables,
        "embedding": embeddings.identity,
        "tokenizer_probes": embeddings.validation,
        "python": platform.python_version(),
        "packages": {
            p: importlib.metadata.version(p) for p in ("chonkie", "chonkie-core", "tokenizers", "numpy", "httpx")
        },
        "selection_sha256": sha(selection_bytes),
        "implementation_sha256": {
            "lab": sha(Path(__file__).read_bytes()),
            "core": sha(
                (
                    Path(__file__).parents[1] / "src/sentiment_system/application/use_cases/chunking_comparison.py"
                ).read_bytes()
            ),
        },
    }
    if phase == "confirmation":
        if frozen is None or frozen.resolve().parent.parent != (bundle / "rounds").resolve():
            raise ValueError("confirmation requires a frozen exploration config from this bundle")
        frozen_config = read_json(frozen)
        if frozen_config != config:
            raise ValueError("confirmation configuration differs from frozen exploration configuration")
    write_json(output / "config.json", config)
    for label, source in (
        ("lab", Path(__file__)),
        ("core", Path(__file__).parents[1] / "src/sentiment_system/application/use_cases/chunking_comparison.py"),
    ):
        (output / f"implementation-{label}.py").write_bytes(source.read_bytes())
    write_json(
        output / "run.json",
        {"phase": phase, "frozen_config_sha256": sha(frozen.read_bytes()) if frozen else None, "reviewed": False},
    )
    for index, record in enumerate(selection["samples"][phase]):
        cleaned_path = contained_file(corpus, record["cleaned_path"])
        raw_path = contained_file(corpus, record["raw_path"])
        cleaned, raw = cleaned_path.read_bytes(), raw_path.read_bytes()
        if sha(cleaned) != record["cleaned_sha256"] or sha(raw) != record["raw_sha256"]:
            raise ValueError("source hash mismatch")
        result = compare(
            cleaned.decode(),
            embeddings,
            config,
            record["document_type"],
            raw.decode("utf-8", errors="replace") if record["source"] == "sec" else "",
            record["form"] or "",
        )
        write_json(output / f"{index:02d}-{record['company']}.json", {"record": record, **result})
        counts = {key: len(value["chunks"]) for key, value in result["strategies"].items()}
        print(
            f"{phase} {index + 1}/{len(selection['samples'][phase])}: {record['company']} {record['document_type']} {counts}",
            flush=True,
        )
    print(f"Review bundle: {output}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    preparation = sub.add_parser("prepare")
    preparation.add_argument("--data-root", type=Path, default=os.getenv("SENTIMENT_DATA_ROOT"))
    preparation.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("run")
    run.add_argument("--bundle", type=Path, required=True)
    run.add_argument("--phase", choices=("exploration", "confirmation"), required=True)
    run.add_argument("--name", required=True)
    run.add_argument("--maximum-tokens", type=int, default=512)
    run.add_argument("--threshold", type=float, default=0.72)
    run.add_argument("--no-protect-tables", action="store_true")
    run.add_argument("--frozen", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.data_root is None:
            parser.error("--data-root or SENTIMENT_DATA_ROOT is required")
        print(prepare(Path(args.data_root).resolve(), args.output))
    else:
        if args.maximum_tokens < 16 or not 0 < args.threshold < 1:
            parser.error("invalid token limit or similarity threshold")
        execute(
            args.bundle,
            args.phase,
            args.name,
            args.maximum_tokens,
            args.threshold,
            not args.no_protect_tables,
            args.frozen,
        )


if __name__ == "__main__":
    main()
