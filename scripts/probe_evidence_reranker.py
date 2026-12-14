"""Export the fixed development-only FEAT-033 readiness probe, never a quality benchmark."""

import argparse
import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from sentiment_system.adapters.outbound.reranking import LocalEvidenceReranker
from sentiment_system.adapters.outbound.sources.cached import CachedCorpusDocumentSource
from sentiment_system.application.use_cases.rank_prediction_evidence import financial_objective
from sentiment_system.domain.research import RESEARCH_TICKERS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--model-path", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path, help="New directory beneath an existing parent")
    args = parser.parse_args()
    if args.output_dir.exists() or not args.output_dir.parent.is_dir():
        parser.error("output must be a new directory beneath an existing parent")
    source = CachedCorpusDocumentSource(args.data_root, scope="frozen")
    documents = source.fetch_documents(published_before=date(2024, 8, 28))
    model = LocalEvidenceReranker(args.model_path)
    rows = []
    for ticker in RESEARCH_TICKERS:
        document = next((doc for doc in documents if doc.company == ticker), None)
        if document is None:
            parser.error(f"missing development source for {ticker}; no substitution")
        text = document.cleaned_content
        offsets = list(
            dict.fromkeys(
                max(0, match.start() - 70)
                for match in re.finditer(r"\b(?:revenue|cash flow|operating income|risk|profit)\b", text, re.IGNORECASE)
            )
        )[:6]
        starts = [0, *offsets]
        passages = tuple(text[start : start + 650] for start in starts)
        objective = financial_objective(ticker)
        began = perf_counter()
        result = model.rerank(objective, passages)
        rows.append(
            {
                "company": ticker,
                "source_id": document.source_id,
                "document_type": document.document_type,
                "published_at": document.published_at.isoformat(),
                "cleaned_sha256": sha256(text.encode()).hexdigest(),
                "original_byte_sha256": document.original_byte_sha256,
                "objective": objective,
                "seconds_including_first_load": perf_counter() - began,
                "passages": [
                    {
                        "start": start,
                        "end": start + len(passage),
                        "text": passage,
                        "pair_tokens": count,
                        "raw_relevance": score,
                    }
                    for start, passage, count, score in zip(
                        starts, passages, result.pair_tokens, result.scores, strict=True
                    )
                ],
                "order": sorted(range(len(passages)), key=lambda index: (-result.scores[index], index)),
            }
        )
    script = Path(__file__).read_bytes()
    report = {
        "schema_version": 1,
        "purpose": "Bounded readiness probe, not independent retrieval-quality evidence",
        "model": dict(model.configuration),
        "corpus_manifest_sha256": source.manifest_sha256,
        "selection": "earliest frozen publication per company before 2024-08-28; fixed source windows, decision 0024",
        "probe_source_sha256": sha256(script).hexdigest(),
        "rows": rows,
        "review": "See decisions/0024-financial-evidence-ranking.md; export alone is not a semantic review",
    }
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    args.output_dir.mkdir()
    (args.output_dir / "probe.py").write_bytes(script)
    with (args.output_dir / "readiness.json").open("xb") as stream:
        stream.write(encoded)
    print(f"Readiness report SHA-256 {sha256(encoded).hexdigest()}: {args.output_dir / 'readiness.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
