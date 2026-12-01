"""FEAT-041 source-linked regression and fresh development confirmation artifacts."""

import argparse
import json
import platform
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from typing import Any

import httpx

from scripts.chunking_lab import read_json, write_json
from scripts.review_sec_extraction import _new_output
from sentiment_system.adapters.outbound.embeddings.tokenization import ollama_tokenizer
from sentiment_system.adapters.outbound.persistence.in_memory import InMemoryChunkDerivationRepository
from sentiment_system.adapters.outbound.sources.cached import _parse_final_companies, _parse_final_record
from sentiment_system.adapters.outbound.sources.structure import source_structure
from sentiment_system.application.use_cases.ingest_documents import _normalize_document
from sentiment_system.application.use_cases.reviewed_chunking import ChunkingConfig, StructureAwareChunker
from sentiment_system.domain.chunking import fingerprint, provenance_from_dict
from sentiment_system.domain.documents import DocumentChunk, SourceDocument
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


def prepare(root: Path, previous: Path, output: Path) -> None:
    manifest = root / "data/corpora" / FINAL_CORPUS_VERSION / "manifest.json"
    payload = read_json(manifest)
    old = read_json(previous / "selection.json")
    regression = [record for samples in old["samples"].values() for record in samples]
    used = {r["record_id"] for r in regression}
    confirmation = []
    kinds = ("10-K", "10-Q", "earnings_release", "earnings_call_transcript")
    options = []
    availability = {}
    for ci, company in enumerate(("META", "CRM", "V", "DIS", "WHR", "T")):
        eligible_by_kind = {}
        for kind in kinds:
            eligible = sorted(
                (
                    r
                    for r in payload["records"]
                    if r["company"] == company
                    and r["document_type"] == kind
                    and r["published_at"] < "2024-08-28"
                    and r["record_id"] not in used
                    and r.get("canonical_for_scoring", True)
                ),
                key=lambda r: sha256(("feat041:" + r["record_id"]).encode()).hexdigest(),
            )
            eligible_by_kind[kind] = eligible
        availability[company] = {kind: len(values) for kind, values in eligible_by_kind.items()}
        order = [kinds[(ci + offset) % 4] for offset in (0, 2, 1, 3)]
        options.append(
            [
                (eligible_by_kind[a][0], eligible_by_kind[b][0])
                for a, b in combinations(order, 2)
                if eligible_by_kind[a] and eligible_by_kind[b]
            ]
        )
    print(f"Unseen development-source availability: {availability}", flush=True)
    for candidate in product(*options):
        records = [record for pair in candidate for record in pair]
        if {record["document_type"] for record in records} == set(kinds):
            confirmation = records
            break
    if not confirmation:
        raise ValueError("insufficient independent sources for two per company and all four source types")
    output = _new_output(root, output)
    write_json(
        output / "selection.json",
        {
            "source_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
            "previous_selection_sha256": sha256((previous / "selection.json").read_bytes()).hexdigest(),
            "previous_bundle": str(previous.resolve()),
            "samples": {"regression": regression, "confirmation": confirmation},
            "rule": "All previous review sources are regression-only. Choose the first rotating type-pair combination covering all four types, with two unseen sources per company ordered by sha256(feat041:record_id), development-only.",
            "availability": availability,
        },
    )


class _ReviewEmbeddings:
    dimension = 768

    def __init__(self, previous: Path, identity: str) -> None:
        self.previous = previous
        self.old = read_json(previous / "rounds/round3/config.json")["embedding"]
        if self.old["digest"] not in identity:
            raise ValueError("review requires the pinned FEAT-040 real embedding model")
        self.calls = 0
        self.reused = 0
        self.client = httpx.Client(base_url="http://localhost:11434", timeout=180)

    def embed(self, text: str) -> tuple[float, ...]:
        key = sha256(json.dumps([self.old, text], sort_keys=True).encode()).hexdigest()
        existing = self.previous / "embedding_cache" / f"{key}.json"
        if existing.is_file() and not existing.is_symlink():
            cached = read_json(existing)
            if cached["identity"] != self.old or cached["input_sha256"] != sha256(text.encode()).hexdigest():
                raise ValueError("incompatible historical boundary vector")
            self.reused += 1
            return tuple(float(v) for v in cached["embedding"])
        response = (
            self.client.post("/api/embed", json={"model": self.old["model"], "input": text, "truncate": False})
            .raise_for_status()
            .json()
        )
        self.calls += 1
        return tuple(float(v) for v in response["embeddings"][0])


class _ReviewRepository(InMemoryChunkDerivationRepository):
    """Versioned review cache, separate from immutable previous experiment artifacts."""

    def __init__(self, bundle: Path) -> None:
        super().__init__()
        self.folder = bundle / "boundary_cache"
        self.folder.mkdir(exist_ok=True)
        previous = Path(read_json(bundle / "selection.json")["previous_bundle"])
        self.previous_cache = previous / "boundary_cache"

    def get_embedding(self, cache_key: str) -> tuple[float, ...] | None:
        existing = self.folder / f"{cache_key}.json"
        if not existing.exists():
            existing = self.previous_cache / f"{cache_key}.json"
        if not existing.exists():
            return None
        payload = read_json(existing)
        if fingerprint(payload["embedding"]) != payload["sha256"]:
            raise ValueError("corrupt review boundary cache")
        return tuple(payload["embedding"])

    def save_embedding(self, cache_key: str, embedding: tuple[float, ...]) -> None:
        write_json(self.folder / f"{cache_key}.json", {"embedding": embedding, "sha256": fingerprint(embedding)})


def execute(
    root: Path, bundle: Path, phase: str, name: str, frozen: Path | None, limit: int | None, resume: bool = False
) -> None:
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in name):
        raise ValueError("invalid run name")
    manifest = root / "data/corpora" / FINAL_CORPUS_VERSION / "manifest.json"
    selection = read_json(bundle / "selection.json")
    if sha256(manifest.read_bytes()).hexdigest() != selection["source_manifest_sha256"]:
        raise ValueError("source manifest changed")
    embedding = ollama_tokenizer("http://localhost:11434/v1", "nomic-embed-text")
    scoring = ollama_tokenizer("http://localhost:11434/v1", "llama3.1:8b")
    config = ChunkingConfig(
        "native", embedding.model_identity, embedding.identity, scoring.identity, scoring_model=scoring.model_identity
    )
    code = Path(__file__).resolve().parents[1]
    modules = (
        "src/sentiment_system/application/use_cases/reviewed_chunking.py",
        "src/sentiment_system/adapters/outbound/sources/structure.py",
        "src/sentiment_system/adapters/outbound/embeddings/tokenization.py",
        "src/sentiment_system/domain/chunking.py",
        "src/sentiment_system/domain/documents.py",
    )
    configuration = {
        "chunking": asdict(config),
        "python": platform.python_version(),
        "implementation_sha256": {p: sha256((code / p).read_bytes()).hexdigest() for p in modules},
        "selection_sha256": sha256((bundle / "selection.json").read_bytes()).hexdigest(),
    }
    if phase == "confirmation" and (frozen is None or read_json(frozen) != configuration or limit is not None):
        raise ValueError("confirmation requires unchanged frozen implementation/configuration and all sources")
    output = bundle / name
    if resume:
        if read_json(output / "config.json") != configuration or (output / "summary.json").exists():
            raise ValueError("only an unfinished export with identical configuration can resume")
    else:
        output.mkdir(exist_ok=False)
        write_json(output / "config.json", configuration)
        for filename, tokenizer in (("embedding-tokenizer.json", embedding), ("scoring-tokenizer.json", scoring)):
            (output / filename).write_text(tokenizer.tokenizer.to_str())
    repository = _ReviewRepository(bundle)
    original = Path(selection["previous_bundle"])
    while not (original / "rounds/round3/config.json").exists():
        original = Path(read_json(original / "selection.json")["previous_bundle"])
    provider = _ReviewEmbeddings(original, embedding.model_identity)
    service = StructureAwareChunker(
        config,
        embedding_count=embedding.count,
        scoring_count=scoring.count,
        structure=source_structure,
        embeddings=provider,
        repository=repository,
    )
    payload = read_json(manifest)
    companies = _parse_final_companies(payload["companies"])
    samples = selection["samples"][phase]
    if limit is not None:
        samples = samples[:limit]
    summaries: list[dict[str, Any]] = []
    try:
        for index, record in enumerate(samples):
            source = _normalize_document(_parse_final_record(record, manifest.parent, companies, FINAL_CORPUS_VERSION))
            try:
                path = output / f"{index:02d}-{record['company']}.json"
                if resume and path.exists():
                    exported = read_json(path)
                    if exported["record"] != record:
                        raise ValueError("resumed record identity mismatch")
                    chunks = verify_artifact(exported, source, config.version, embedding.count, scoring.count)
                    omitted = sum(bool(s["reason"]) for s in exported["ledger"]["spans"])
                else:
                    chunks = service.chunk(source)
                    artifact = repository.get(source.document_id, config.version)
                    assert artifact is not None
                    exported = {
                        "record": record,
                        "ledger": artifact.to_dict(),
                        "chunks": [{**asdict(c), "model_input": c.model_input} for c in chunks],
                    }
                    verify_artifact(exported, source, config.version, embedding.count, scoring.count)
                    write_json(path, exported)
                    omitted = sum(bool(s.reason) for s in artifact.spans)
                summaries.append(
                    {
                        "record_id": record["record_id"],
                        "company": record["company"],
                        "kind": record["document_type"],
                        "chunks": len(chunks),
                        "omitted_spans": omitted,
                        "speakers": sorted(
                            {c.provenance.speaker for c in chunks if c.provenance and c.provenance.speaker}
                        ),
                        "status": "passed",
                    }
                )
            except ValueError as error:
                summaries.append({"record_id": record["record_id"], "status": "failed", "error": str(error)})
            print(
                f"{phase} {index+1}/{len(samples)} {record['company']} {record['document_type']}: {summaries[-1]}",
                flush=True,
            )
    finally:
        provider.client.close()
        write_json(
            output / "summary.json",
            {
                "phase": phase,
                "results": summaries,
                "embedding_calls": provider.calls,
                "historical_vector_reuses": provider.reused,
            },
        )
    if any(row["status"] != "passed" for row in summaries):
        raise ValueError("material source processing failures; inspect summary.json")


def verify_artifact(
    payload: dict[str, Any], source: SourceDocument, version: str, embedding_count: Any, scoring_count: Any
) -> tuple[DocumentChunk, ...]:
    """Verify a completed file offline before resuming; never trust its existence alone."""
    text = source.cleaned_content
    ledger = payload["ledger"]
    if ledger["source_sha256"] != sha256(text.encode()).hexdigest() or ledger["processing_config_version"] != version:
        raise ValueError("source/configuration mismatch in chunk export")
    chunks: list[DocumentChunk] = []
    for value in payload["chunks"]:
        chunk = DocumentChunk(
            **{key: item for key, item in value.items() if key not in {"provenance", "model_input"}},
            provenance=provenance_from_dict(value["provenance"]),
        )
        details = chunk.provenance
        if (
            details is None
            or chunk.content != text[details.start : details.end]
            or chunk.model_input != value["model_input"]
        ):
            raise ValueError("source span/rendered input mismatch")
        if any(text[r.start : r.end] != r.text for r in details.references):
            raise ValueError("fabricated structural reference")
        if (
            embedding_count(chunk.model_input) != details.embedding_tokens
            or scoring_count(chunk.model_input) != details.scoring_tokens
        ):
            raise ValueError("token count mismatch")
        if details.embedding_tokens > 512 or details.scoring_tokens > 2000:
            raise ValueError("token limit exceeded")
        identity = fingerprint([source.document_id, version, asdict(details), chunk.content])
        if chunk.chunk_id != f"{source.document_id}:reviewed:{identity}" or chunk.ordinal != len(chunks):
            raise ValueError("chunk identity/order mismatch")
        chunks.append(chunk)
    expected = 0
    mapped = {c.chunk_id: c for c in chunks}
    seen = []
    for span in ledger["spans"]:
        if span["start"] != expected or span["end"] <= expected or span["end"] > len(text):
            raise ValueError("coverage gap/overlap")
        expected = span["end"]
        if span["chunk_id"]:
            chunk = mapped[span["chunk_id"]]
            if (
                chunk.provenance is None
                or (chunk.provenance.start, chunk.provenance.end) != (span["start"], span["end"])
                or span["reason"]
            ):
                raise ValueError("ledger chunk mapping mismatch")
            seen.append(chunk.chunk_id)
        elif not span["reason"]:
            raise ValueError("unaudited omission")
    if expected != len(text) or seen != [c.chunk_id for c in chunks]:
        raise ValueError("incomplete source/chunk coverage")
    return tuple(chunks)


def witnesses(bundle: Path, name: str) -> None:
    if not name or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError("invalid run name")
    folder = bundle / name
    summary = read_json(folder / "summary.json")
    lines = [
        f"# Source-linked bounded review: {name}",
        "",
        "Generated witness selection; human/agent review is recorded separately.",
        "",
    ]
    for index, result in enumerate(summary["results"]):
        if result["status"] != "passed":
            lines.extend([f"## Failure {index}: {result}", ""])
            continue
        artifact = read_json(folder / f"{index:02d}-{result['company']}.json")
        record = artifact["record"]
        chunks = artifact["chunks"]
        candidates = [c for c in chunks if c["provenance"]["role"] == "financial_table"]
        if not candidates:
            candidates = [
                c
                for c in chunks
                if c["provenance"]["speaker"] not in {"", "Operator"}
                and any(word in c["content"].casefold() for word in ("revenue", "margin", "cash flow"))
                and any(ch.isdigit() for ch in c["content"])
            ]
        chosen = candidates[:1] or chunks[:1]
        continuations = [
            c
            for c in candidates
            if c["provenance"]["table_id"]
            and c["provenance"]["table_id"] == chosen[0]["provenance"]["table_id"]
            and c["ordinal"] != chosen[0]["ordinal"]
        ]
        if continuations:
            chosen.append(continuations[0])
        for phrase in (
            "A quick summary of Q4",
            "We are pleased with our strong financial results",
            "It's always hard to predict",
            "Galaxy:",
        ):
            special = next((c for c in chunks if phrase in c["content"]), None)
            if special and special not in chosen:
                chosen.append(special)
        lines.extend(
            [
                f"## {index:02d}-{record['company']} {record['document_type']} {record['published_at']}",
                f"Source `{record['raw_path']}` SHA-256 `{record['raw_sha256']}`",
                f"Cleaned `{record['cleaned_path']}` SHA-256 `{record['cleaned_sha256']}`",
                "",
            ]
        )
        for chunk in chosen:
            details = chunk["provenance"]
            lines.extend(
                [
                    f"### Chunk {chunk['ordinal']} chars {details['start']}:{details['end']}",
                    f"Role={details['role']}; heading={details['heading']!r}; speaker={details['speaker']!r}; QA={details['qa_id']!r}; tokens={details['embedding_tokens']}/{details['scoring_tokens']}",
                    "Source-derived structural references: " + json.dumps(details["references"], ensure_ascii=False),
                    "",
                    "```text",
                    chunk["content"],
                    "```",
                    "",
                ]
            )
    with (folder / "witnesses.md").open("x", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "regression", "confirmation", "witnesses"))
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--name", default="regression1")
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--resume", action="store_true", help="Verify and continue an interrupted immutable export")
    args = parser.parse_args()
    if args.command == "witnesses":
        witnesses(args.bundle, args.name)
    elif args.command == "prepare":
        if args.previous is None:
            parser.error("--previous is required")
        prepare(args.data_root, args.previous, args.bundle)
    else:
        execute(args.data_root, args.bundle, args.command, args.name, args.frozen, args.limit, args.resume)


if __name__ == "__main__":
    main()
