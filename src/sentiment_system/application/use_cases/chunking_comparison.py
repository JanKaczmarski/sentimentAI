"""Pure, source-span-preserving operations for the development chunking lab.

These are research candidates, not a replacement for production ingestion.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

COMPANIES = ("META", "CRM", "V", "DIS", "WHR", "T")
KINDS = ("10-K", "10-Q", "earnings_release", "earnings_call_transcript")


@dataclass(frozen=True)
class Span:
    """Half-open character offsets in the unchanged cleaned source."""

    start: int
    end: int
    kind: str = "text"
    heading: str = ""
    issues: tuple[str, ...] = ()


def sample_records(records: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Select 6 exploration and 2 confirmation sources per company without outcomes."""
    result: dict[str, list[dict[str, Any]]] = {"exploration": [], "confirmation": []}
    for ci, company in enumerate(COMPANIES):
        for ki, kind in enumerate(KINDS):
            group = sorted(
                (
                    row
                    for row in records
                    if row["company"] == company
                    and row["document_type"] == kind
                    and row["published_at"] < "2024-08-28"
                    and row.get("canonical_for_scoring", True)
                ),
                key=lambda row: sha256(str(row["record_id"]).encode()).hexdigest(),
            )
            exploration = 2 if (ci + ki) % 4 < 2 else 1
            confirmation = 1 if (ci + ki) % 4 >= 2 else 0
            if len(group) < exploration + confirmation:
                raise ValueError(f"insufficient development sources: {company}/{kind}")
            result["exploration"].extend(group[:exploration])
            result["confirmation"].extend(group[exploration : exploration + confirmation])
    return result


def _heading(line: str) -> bool:
    text = line.strip()
    return bool(
        text
        and len(text) <= 140
        and (
            (text.isupper() and len(text.split()) <= 18 and sum(c.isalpha() for c in text) >= 4)
            or re.match(r"^(?:Item\s+\d+[A-Z]?\.|(?:Question.and.Answer|MANAGEMENT DISCUSSION) SECTION)", text, re.I)
        )
    )


def structural_blocks(text: str, *, protect_tables: bool = True, transcript: bool = False) -> tuple[Span, ...]:
    """Keep headings and row-like lines separate, preserving all source characters."""
    blocks: list[Span] = []
    position = 0
    heading = ""
    start = 0
    current_kind = ""
    current_heading = ""
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        stripped = line.strip()
        next_line = lines[index + 1] if index + 1 < len(lines) else ""
        speaker = transcript and (
            bool(re.match(r"^[A-Z][A-Za-z .'-]{2,65}:", stripped))
            or (
                bool(re.fullmatch(r"[A-Z][A-Za-z .'-]{3,65}", stripped))
                and bool(re.search(r"Chief|Officer|Analyst|President|Director|Executive", next_line))
            )
        )
        kind = "heading" if _heading(line) or speaker else "text"
        digits = sum(c.isdigit() for c in line)
        numeric_fields = re.findall(r"\d[\d,.]*", line)
        if (
            protect_tables
            and not transcript
            and (
                "\t" in line
                or (
                    len(numeric_fields) >= 2
                    and len(line) <= 220
                    and len(line.split()) <= 25
                    and digits / max(len(line), 1) >= 0.1
                )
            )
        ):
            kind = "table"
        if stripped and position > start and (kind != current_kind or kind == "heading"):
            blocks.append(Span(start, position, current_kind, current_heading))
            start = position
        if stripped:
            if kind == "heading":
                heading = stripped
            current_kind = kind
            current_heading = heading
        position += len(line)
    if position > start:
        blocks.append(Span(start, position, current_kind or "text", current_heading))
    # Attach a heading to the content it describes, not to an isolated embedding.
    merged: list[Span] = []
    for block in blocks:
        if merged and merged[-1].kind == "heading":
            previous = merged.pop()
            merged.append(Span(previous.start, block.end, block.kind, block.heading))
        else:
            merged.append(block)
    return tuple(merged)


def _units(text: str, block: Span) -> list[Span]:
    content = text[block.start : block.end]
    pattern = r"(?<=\n)" if block.kind == "table" else r"(?<=[.!?])\s+(?=[A-Z\d\"“])"
    starts = [
        block.start,
        *(
            block.start + match.end()
            for match in re.finditer(pattern, content)
            if block.kind == "table"
            or not re.search(r"\b[A-Z]\.$|\b(?:Inc|Mr|Ms|Dr|U\.S)\.$", content[: match.start()])
        ),
        block.end,
    ]
    return [Span(a, b, block.kind, block.heading) for a, b in zip(starts, starts[1:]) if b > a]


def build_chunks(
    text: str,
    blocks: Sequence[Span],
    *,
    count: Callable[[str], int],
    maximum: int,
    boundary: Callable[[str, str], bool] | None = None,
) -> tuple[Span, ...]:
    """Pack contiguous units; semantic boundaries never override structural breaks."""
    chunks: list[Span] = []
    for block in blocks:
        start = block.start
        end = start
        previous = ""
        for unit in _units(text, block):
            value = text[unit.start : unit.end]
            semantic_break = bool(
                boundary
                and block.kind == "text"
                and previous
                and count(text[start:end]) >= min(96, maximum // 2)
                and boundary(previous, value)
            )
            if end > start and (count(text[start : unit.end]) > maximum or semantic_break):
                chunks.append(Span(start, end, block.kind, block.heading))
                start = unit.start
            if count(value) > maximum:
                if unit.start > start:
                    chunks.append(Span(start, unit.start, block.kind, block.heading))
                if block.kind == "table":
                    chunks.append(Span(unit.start, unit.end, block.kind, block.heading, ("oversize_table_row",)))
                else:
                    # Preserve exact offsets even when an unpunctuated paragraph exceeds the budget.
                    left = unit.start
                    for match in re.finditer(r"\S+\s*", value):
                        right = unit.start + match.end()
                        if right > left and count(text[left:right]) > maximum:
                            split = unit.start + match.start()
                            if split == left:
                                raise ValueError("a single source token exceeds the budget")
                            chunks.append(Span(left, split, block.kind, block.heading))
                            left = split
                    if left < unit.end:
                        chunks.append(Span(left, unit.end, block.kind, block.heading))
                start = unit.end
            end = unit.end
            previous = value
        if end > start:
            chunks.append(Span(start, end, block.kind, block.heading))
    return tuple(chunks)


def coverage(text: str, chunks: Sequence[Span]) -> Mapping[str, object]:
    """Do not confuse semantic quality with exact ordered content preservation."""
    expected = 0
    for chunk in chunks:
        if chunk.start != expected or not chunk.start < chunk.end <= len(text):
            return {"complete": False, "first_mismatch": expected}
        expected = chunk.end
    return {"complete": expected == len(text), "covered_characters": expected, "source_characters": len(text)}


def overlay_source_tables(blocks: Sequence[Span], tables: Sequence[Span]) -> tuple[Span, ...]:
    """Authoritative mapped HTML table extents override numeric-line heuristics."""
    output: list[Span] = []
    cursor = 0
    for table in sorted(tables, key=lambda span: span.start):
        if table.start < cursor:
            raise ValueError("overlapping source tables")
        for block in blocks:
            left, right = max(cursor, block.start), min(table.start, block.end)
            if left < right:
                output.append(Span(left, right, block.kind, block.heading, block.issues))
        output.append(table)
        cursor = table.end
    for block in blocks:
        left = max(cursor, block.start)
        if left < block.end:
            output.append(Span(left, block.end, block.kind, block.heading, block.issues))
    return tuple(output)
