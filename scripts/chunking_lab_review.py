"""Export bounded source/output inspection packets; this does not mark them reviewed."""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from bs4 import BeautifulSoup
from pypdf import PdfReader

from scripts.chunking_lab import read_json, sha, write_json
from scripts.curate_earnings_calls import contained_file
from sentiment_system.application.use_cases.sec_content import select_sec_content
from sentiment_system.domain.research import FINAL_CORPUS_VERSION


def export_review(bundle: Path, round_name: str) -> None:
    selection = read_json(bundle / "selection.json")
    corpus = Path(selection["data_root"]) / "data/corpora" / FINAL_CORPUS_VERSION
    output = bundle / "rounds" / round_name
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    sizes: dict[str, list[int]] = defaultdict(list)
    packet = [f"# Inspection packet: {round_name}\n", "Generated examples, not an automatic review verdict.\n"]
    for path in sorted(output.glob("[0-9][0-9]-*.json")):
        value = read_json(path)
        record = value["record"]
        text = contained_file(corpus, record["cleaned_path"]).read_text()
        raw_path = contained_file(corpus, record["raw_path"])
        if record["source"] == "sec":
            source = select_sec_content(raw_path.read_text(), form=record["form"]).content
            soup = BeautifulSoup(source, "html.parser")
            tables = [t for t in soup.find_all("table") if not t.find("table") and len(t.find_all("tr")) >= 3]
            table = next(
                (
                    t
                    for t in tables
                    if any(w in t.get_text().casefold() for w in ("revenue", "income", "cash", "sales"))
                ),
                None,
            )
            raw_excerpt = table.get_text(" | ", strip=True)[:1100] if table else soup.get_text(" ", strip=True)[:700]
            raw_location = "first leaf financial table (or source opening if absent)"
        else:
            reader = PdfReader(raw_path)
            page = min(3, len(reader.pages) - 1)
            raw_excerpt = (reader.pages[page].extract_text() or "")[:1100]
            raw_location = f"PDF page {page + 1}; text extraction, not visual layout certification"
        packet.extend(
            [
                f"\n## {path.stem}: {record['company']} {record['document_type']} {record['published_at']}\n",
                f"Source: `{record['raw_path']}` / SHA `{record['raw_sha256']}`\n",
                f"Original {raw_location}:\n\n```text\n{raw_excerpt}\n```\n",
            ]
        )
        target = next((word for word in ("Revenue", "revenue", "sales", "cash", "margin") if word in text), "")
        point = text.find(target) if target else len(text) // 2
        packet.append(
            f"Cleaned source chars {max(0, point-100)}:{point+500}:\n```text\n{text[max(0,point-100):point+500]}\n```\n"
        )
        for strategy, result in value["strategies"].items():
            chunks = result["chunks"]
            counts = totals[strategy]
            counts["documents"] += 1
            counts["chunks"] += len(chunks)
            counts["coverage_failures"] += not result["coverage"]["complete"]
            counts["http_calls"] += result["embedding_http_calls"]
            counts["cache_hits"] += result["embedding_cache_hits"]
            counts["milliseconds"] += round(result["seconds"] * 1000)
            for chunk in chunks:
                sizes[strategy].append(chunk["tokens"])
                counts["under_32_tokens"] += chunk["tokens"] < 32
                counts["over_512_tokens"] += chunk["tokens"] > 512
                counts.update(chunk["issues"])
            around = next((i for i, c in enumerate(chunks) if c["start"] <= point < c["end"]), 0)
            indices = sorted(
                {around, min(around + 1, len(chunks) - 1), max(range(len(chunks)), key=lambda i: chunks[i]["tokens"])}
            )
            packet.append(
                f"### {strategy}: {len(chunks)} chunks; {sum(c['tokens']<32 for c in chunks)} under 32 tokens\n"
            )
            for index in indices:
                chunk = chunks[index]
                packet.append(
                    f"Chunk {index}, chars {chunk['start']}:{chunk['end']}, {chunk['tokens']} tokens, {chunk['kind']}, issues={chunk['issues']}:\n```text\n{chunk['text'][:900]}\n```\n"
                )
    summary: dict[str, Any] = {
        key: {
            **counts,
            "median_tokens": float(np.median(sizes[key])),
            "p95_tokens": float(np.percentile(sizes[key], 95)),
            "max_tokens": max(sizes[key]),
        }
        for key, counts in totals.items()
    }
    write_json(output / "summary.json", summary)
    with (output / "inspection.md").open("x") as handle:
        handle.write("\n".join(packet))
    print(summary)
    print(output / "inspection.md")


def compact_review(bundle: Path, round_name: str) -> None:
    """Produce comparable bounded witnesses for every source, retaining exact offsets."""
    output = bundle / "rounds" / round_name
    original = (output / "inspection.md").read_text()
    sections = re.split(r"\n## ", original)[1:]
    packet = [f"# Bounded all-document inspection: {round_name}\n"]
    for path, section in zip(sorted(output.glob("[0-9][0-9]-*.json")), sections, strict=True):
        value = read_json(path)
        record = value["record"]
        chunks = value["strategies"]["native"]["chunks"]
        financial = next(
            (
                c
                for c in chunks
                if c["heading"].startswith("SOURCE TABLE") and re.search(r"revenue|income|cash|sales", c["text"], re.I)
            ),
            None,
        )
        if financial is None:
            financial = next(
                (c for c in chunks if re.search(r"(?:revenue|cash flow|margin).{0,80}\d", c["text"], re.I)),
                chunks[len(chunks) // 2],
            )
        point = financial["start"]
        raw_excerpt = section.split("```text\n", 1)[1].split("```", 1)[0][:360]
        packet.extend(
            [
                f"\n## {path.stem}: {record['document_type']} {record['published_at']}\n",
                f"Original {record['raw_path']}: {raw_excerpt}\n",
                f"Table mapping: {value.get('source_table_mapping', {})}\n",
            ]
        )
        for strategy in ("baseline", "structure", "native", "chonkie"):
            candidates = value["strategies"][strategy]["chunks"]
            index = next((i for i, c in enumerate(candidates) if c["start"] <= point < c["end"]), 0)
            current = candidates[index]
            following = candidates[min(index + 1, len(candidates) - 1)]
            packet.append(
                f"{strategy} #{index} chars {current['start']}:{current['end']}, {current['tokens']} tokens; "
                f"metadata={current['heading'][:160]!r}; excerpt={current['text'][:320]!r}; "
                f"next={following['text'][:140]!r}\n"
            )
    with (output / "bounded-inspection.md").open("x") as handle:
        handle.write("\n".join(packet))
    print(output / "bounded-inspection.md")


def seal_bundle(bundle: Path) -> None:
    """Hash the complete local evidence closure, including actual cached vectors."""
    if (bundle / "artifacts.json").exists():
        raise FileExistsError("this evidence bundle is already sealed")
    files: list[dict[str, Any]] = []
    for path in sorted(bundle.rglob("*")):
        if path.is_symlink():
            raise ValueError("review artifacts must not be symlinks")
        if path.is_file():
            content = path.read_bytes()
            files.append({"path": path.relative_to(bundle).as_posix(), "sha256": sha(content), "bytes": len(content)})
    write_json(bundle / "artifacts.json", {"schema_version": 1, "files": files})
    print(
        {
            "files": len(files),
            "bytes": sum(row["bytes"] for row in files),
            "artifacts_sha256": sha((bundle / "artifacts.json").read_bytes()),
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--round", required=True)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    if args.seal:
        seal_bundle(args.bundle)
    elif args.compact:
        compact_review(args.bundle, args.round)
    else:
        export_review(args.bundle, args.round)
